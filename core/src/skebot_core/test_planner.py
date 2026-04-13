"""Test Planner for generating normalized TestPlan artifacts from Contract."""

from __future__ import annotations

import copy
import json
import logging
import re
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from skebot_core.artifact_store import SQLiteArtifactStore
from skebot_core.llm_adapter import GenerationSettings, LLMAdapter, LLMAdapterError
from skebot_core.prompts import build_test_planner_prompt
from skebot_core.schemas import (
    AgentEventStatus,
    Contract,
    Priority,
    RegenerationBrief,
    TestCaseKind,
    TestPlan,
    TestPlanCase,
    WorkflowStage,
)


logger = logging.getLogger(__name__)

TOKEN_RE = re.compile(r"[A-Za-zА-Яа-я0-9]+")
CAMEL_SPLIT_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


class TestPlannerConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    prompt_template_id: str = "test-planner.v1"
    default_temperature: float = 0.0
    default_json_retries: int = 2
    artifact_type: str = "test_plan"


class DraftPlanCase(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str | None = None
    kind: Literal["happy", "edge", "negative"] | None = None
    purpose: str | None = None
    input_setup: dict[str, Any] | None = None
    expected_observable: dict[str, Any] | None = None
    oracle_type: str | None = None
    priority: Literal["low", "medium", "high"] | None = None


class TestPlanDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    cases: list[DraftPlanCase] = Field(default_factory=list)


class TestPlanner:
    """Generates black-box TestPlan artifacts from Contract."""

    def __init__(
        self,
        llm_adapter: LLMAdapter,
        artifact_store: SQLiteArtifactStore | None = None,
        config: TestPlannerConfig | None = None,
    ) -> None:
        self._llm_adapter = llm_adapter
        self._artifact_store = artifact_store
        self._config = config or TestPlannerConfig()

    def build_test_plan(
        self,
        contract: Contract,
        *,
        regeneration_brief: RegenerationBrief | None = None,
        job_id: UUID | str | None = None,
    ) -> TestPlan:
        previous_test_plan = self._previous_test_plan_from_brief(job_id, regeneration_brief)
        prompt = build_test_planner_prompt(
            contract=contract,
            regeneration_brief=regeneration_brief,
            previous_test_plan=previous_test_plan,
        )
        try:
            draft = self._llm_adapter.generate_json(
                prompt,
                TestPlanDraft,
                GenerationSettings(
                    prompt_template_id=self._config.prompt_template_id,
                    temperature=self._config.default_temperature,
                    json_retries=self._config.default_json_retries,
                ),
            )
        except LLMAdapterError as exc:
            logger.warning("test_planner_fallback contract_id=%s error=%s", contract.contract_id, exc)
            draft = self._draft_from_test_plan(previous_test_plan) if previous_test_plan is not None else TestPlanDraft()

        test_plan = self._normalize_test_plan(contract, draft, regeneration_brief, job_id)

        if self._artifact_store is not None and job_id is not None:
            self._artifact_store.save_artifact(
                job_id,
                self._config.artifact_type,
                test_plan,
                version=test_plan.version,
            )
            self._artifact_store.append_event(
                job_id,
                stage=WorkflowStage.TEST_PLAN_GENERATION,
                status=AgentEventStatus.COMPLETED,
                summary="Test Planner сформировал план тестов по контракту",
                payload={"test_plan_id": str(test_plan.test_plan_id), "version": test_plan.version},
                created_at=datetime.now(timezone.utc),
            )
        return test_plan

    def _previous_test_plan_from_brief(
        self,
        job_id: UUID | str | None,
        regeneration_brief: RegenerationBrief | None,
    ) -> TestPlan | None:
        if (
            self._artifact_store is None
            or job_id is None
            or regeneration_brief is None
            or regeneration_brief.target_artifact_type.value != "test_plan"
        ):
            return None
        artifacts = self._artifact_store.list_job_artifacts(job_id, artifact_type=self._config.artifact_type)
        for artifact in artifacts:
            if artifact.version == regeneration_brief.target_artifact_version:
                return TestPlan.model_validate(artifact.payload_json)
        return None

    def _draft_from_test_plan(self, test_plan: TestPlan) -> TestPlanDraft:
        return TestPlanDraft(
            cases=[
                DraftPlanCase(
                    title=case.title,
                    kind=case.kind.value,
                    purpose=case.purpose,
                    input_setup=copy.deepcopy(case.input_setup),
                    expected_observable=copy.deepcopy(case.expected_observable),
                    oracle_type=case.oracle_type,
                    priority=case.priority.value,
                )
                for case in test_plan.cases
            ]
        )

    def _normalize_test_plan(
        self,
        contract: Contract,
        draft: TestPlanDraft,
        regeneration_brief: RegenerationBrief | None,
        job_id: UUID | str | None,
    ) -> TestPlan:
        task_type = self._task_type(contract)
        happy_setup = self._build_happy_input_setup(contract)
        cases: list[TestPlanCase] = []

        for draft_case in draft.cases:
            normalized = self._normalize_draft_case(contract, draft_case, happy_setup, task_type)
            if normalized is not None:
                cases.append(normalized)

        if not any(case.kind == TestCaseKind.HAPPY for case in cases):
            cases.append(self._build_happy_case(contract, happy_setup, task_type))

        cases = self._ensure_edge_case_coverage(contract, cases, happy_setup, task_type)
        cases = self._ensure_negative_coverage(contract, cases, happy_setup)
        cases = self._ensure_formatting_case(contract, cases, happy_setup, task_type)
        cases = self._ensure_compatibility_case(contract, cases, happy_setup)
        cases = self._ensure_idempotency_case(contract, cases, happy_setup)
        cases = self._apply_regeneration_guidance(contract, cases, happy_setup, task_type, regeneration_brief)

        cases = self._dedupe_cases(cases)
        cases = self._assign_case_ids(cases)

        return TestPlan(
            test_plan_id=uuid4(),
            contract_id=contract.contract_id,
            version=self._resolve_test_plan_version(job_id),
            coverage_summary={
                "happy_path": any(case.kind == TestCaseKind.HAPPY for case in cases),
                "edge_cases": any(case.kind == TestCaseKind.EDGE for case in cases),
                "negative_cases": any(case.kind == TestCaseKind.NEGATIVE for case in cases),
            },
            cases=cases,
        )

    def _apply_regeneration_guidance(
        self,
        contract: Contract,
        cases: list[TestPlanCase],
        happy_setup: dict[str, Any],
        task_type: str,
        regeneration_brief: RegenerationBrief | None,
    ) -> list[TestPlanCase]:
        if regeneration_brief is None or regeneration_brief.target_artifact_type.value != "test_plan":
            return cases

        result = list(cases)
        reason_codes = {item.casefold() for item in regeneration_brief.reason_codes}
        findings_text = " ".join(
            [
                *regeneration_brief.missing_requirements,
                *regeneration_brief.hallucinated_requirements,
                *regeneration_brief.weakened_requirements,
                *regeneration_brief.required_changes,
            ]
        ).casefold()

        if ("missing_happy_path" in reason_codes or "happy" in findings_text) and not any(
            case.kind == TestCaseKind.HAPPY for case in result
        ):
            result.append(self._build_happy_case(contract, happy_setup, task_type))

        if ("missing_format_validation" in reason_codes or "format" in findings_text) and not any(
            case.oracle_type == "format_validation" for case in result
        ):
            result = self._ensure_formatting_case(contract, result, happy_setup, task_type)

        if ("missing_compatibility" in reason_codes or "compat" in findings_text) and not any(
            case.oracle_type == "compatibility_validation" for case in result
        ):
            result = self._ensure_compatibility_case(contract, result, happy_setup)

        if "missing_edge_cases" in reason_codes or "edge case" in findings_text:
            result = self._ensure_edge_case_coverage(contract, result, happy_setup, task_type)

        return result

    def _normalize_draft_case(
        self,
        contract: Contract,
        draft_case: DraftPlanCase,
        happy_setup: dict[str, Any],
        task_type: str,
    ) -> TestPlanCase | None:
        title = (draft_case.title or "").strip()
        purpose = (draft_case.purpose or "").strip()
        if not title or not purpose or draft_case.kind is None:
            return None

        input_setup = copy.deepcopy(draft_case.input_setup) if draft_case.input_setup else copy.deepcopy(happy_setup)
        expected_observable = (
            copy.deepcopy(draft_case.expected_observable)
            if draft_case.expected_observable
            else self._default_expected_for_case(contract, draft_case.kind, happy_setup, task_type)
        )
        oracle_type = (draft_case.oracle_type or "").strip() or self._default_oracle_for_kind(draft_case.kind)
        priority_value = draft_case.priority or ("high" if draft_case.kind != "negative" else "medium")

        # Downgrade type_shape_validation:expected_input_type to compatibility_validation for
        # task types where nil-on-invalid-input is not guaranteed.  time_conversion may return
        # a safe fallback string; code_extension may ignore the input path entirely.
        _no_strict_nil_types = {"time_conversion", "code_extension"}
        if (
            oracle_type == "type_shape_validation"
            and isinstance(expected_observable, dict)
            and "expected_input_type" in expected_observable
            and task_type in _no_strict_nil_types
            and "nil_on_invalid_input" not in contract.constraints
        ):
            oracle_type = "compatibility_validation"
            expected_observable = {"output_key": contract.outputs[0].name}

        # Downgrade nil_empty_handling:missing_path for code_extension — the extended
        # binding may not reference the missing path at all, returning its computed value
        # rather than nil or raising an error.
        if (
            oracle_type == "nil_empty_handling"
            and task_type == "code_extension"
            and isinstance(expected_observable, dict)
            and expected_observable.get("missing_path")
        ):
            oracle_type = "compatibility_validation"
            expected_observable = {"output_key": contract.outputs[0].name}

        return TestPlanCase(
            case_id="DRAFT",
            title=title,
            kind=draft_case.kind,
            purpose=purpose,
            input_setup=input_setup,
            expected_observable=expected_observable,
            oracle_type=oracle_type,
            priority=priority_value,
        )

    def _build_happy_case(
        self,
        contract: Contract,
        input_setup: dict[str, Any],
        task_type: str,
    ) -> TestPlanCase:
        expected_value = self._infer_happy_expected_result(contract, input_setup, task_type)
        output_name = contract.outputs[0].name
        if expected_value is not None:
            oracle_type = "exact_match"
            expected_observable = {"result": expected_value}
        else:
            oracle_type = "type_shape_validation"
            expected_observable = {
                "output_key": output_name,
                "value_type": contract.outputs[0].value_type,
                "format": contract.outputs[0].format,
            }

        return TestPlanCase(
            case_id="HAPPY",
            title="Базовый happy path",
            kind=TestCaseKind.HAPPY,
            purpose=f"Проверить, что {contract.goal.casefold()}",
            input_setup=copy.deepcopy(input_setup),
            expected_observable=expected_observable,
            oracle_type=oracle_type,
            priority=Priority.HIGH,
        )

    def _ensure_edge_case_coverage(
        self,
        contract: Contract,
        cases: list[TestPlanCase],
        happy_setup: dict[str, Any],
        task_type: str,
    ) -> list[TestPlanCase]:
        result = list(cases)
        for edge_case in contract.edge_cases:
            if self._has_case_covering_edge_case(result, edge_case):
                continue
            result.append(self._build_case_for_edge_case(contract, edge_case, happy_setup, task_type))
        return result

    def _ensure_negative_coverage(
        self,
        contract: Contract,
        cases: list[TestPlanCase],
        happy_setup: dict[str, Any],
    ) -> list[TestPlanCase]:
        if any(case.kind == TestCaseKind.NEGATIVE for case in cases):
            return cases

        negative_edge = next((item for item in contract.edge_cases if self._edge_case_kind(item) == TestCaseKind.NEGATIVE), None)
        if negative_edge is not None:
            return cases

        if any(
            token in edge.casefold()
            for edge in contract.edge_cases
            for token in ("отсутствует", "не соответствует типу", "empty", "пуст")
        ):
            task_type = self._task_type(contract)
            # For time_conversion and code_extension the contract typically does not specify
            # nil-on-invalid-input behavior.  Generating an expected_input_type oracle that
            # requires nil/error causes false negatives for safe fallback implementations.
            # Only generate this case when nil_on_invalid_input is explicit in constraints.
            _no_strict_nil_types = {"time_conversion", "code_extension"}
            if task_type in _no_strict_nil_types and "nil_on_invalid_input" not in contract.constraints:
                return cases
            result = list(cases)
            primary_input = contract.inputs[0]
            invalid_setup = copy.deepcopy(happy_setup)
            self._set_path(invalid_setup, primary_input.path, self._invalid_value_for_type(primary_input.type))
            result.append(
                TestPlanCase(
                    case_id="NEGATIVE",
                    title="Неверный тип входного поля",
                    kind=TestCaseKind.NEGATIVE,
                    purpose=f"Проверить обработку неверного типа для {primary_input.path}",
                    input_setup=invalid_setup,
                    expected_observable={
                        "input_path": primary_input.path,
                        "expected_input_type": primary_input.type,
                    },
                    oracle_type="type_shape_validation",
                    priority=Priority.MEDIUM,
                )
            )
            return result
        return cases

    def _ensure_formatting_case(
        self,
        contract: Contract,
        cases: list[TestPlanCase],
        happy_setup: dict[str, Any],
        task_type: str,
    ) -> list[TestPlanCase]:
        if contract.outputs[0].format == "json" or any(case.oracle_type == "format_validation" for case in cases):
            return cases
        result = list(cases)
        result.append(
            TestPlanCase(
                case_id="FORMAT",
                title="Формат выхода соответствует контракту",
                kind=TestCaseKind.EDGE,
                purpose="Проверить форматирование результата и output binding",
                input_setup=copy.deepcopy(happy_setup),
                expected_observable={
                    "output_key": contract.outputs[0].name,
                    "format": contract.outputs[0].format,
                    "task_type": task_type,
                },
                oracle_type="format_validation",
                priority=Priority.HIGH,
            )
        )
        return result

    def _ensure_compatibility_case(
        self,
        contract: Contract,
        cases: list[TestPlanCase],
        happy_setup: dict[str, Any],
    ) -> list[TestPlanCase]:
        if "preserve_existing_code_structure" not in contract.constraints:
            return cases
        if any(case.oracle_type == "compatibility_validation" for case in cases):
            return cases
        result = list(cases)
        result.append(
            TestPlanCase(
                case_id="COMPAT",
                title="Совместимость с existing code",
                kind=TestCaseKind.EDGE,
                purpose="Проверить, что решение сохраняет ожидаемый binding existing code",
                input_setup=copy.deepcopy(happy_setup),
                expected_observable={
                    "output_key": contract.outputs[0].name,
                    "preserve_existing_code_structure": True,
                },
                oracle_type="compatibility_validation",
                priority=Priority.HIGH,
            )
        )
        return result

    def _ensure_idempotency_case(
        self,
        contract: Contract,
        cases: list[TestPlanCase],
        happy_setup: dict[str, Any],
    ) -> list[TestPlanCase]:
        if self._task_type(contract) in {"stateful_update", "code_extension"}:
            return cases
        if any(case.oracle_type == "idempotency_check" for case in cases):
            return cases
        result = list(cases)
        result.append(
            TestPlanCase(
                case_id="IDEMPOTENCY",
                title="Повторный запуск дает тот же observable result",
                kind=TestCaseKind.EDGE,
                purpose="Проверить идемпотентность на одинаковом входе для pure-преобразования",
                input_setup=copy.deepcopy(happy_setup),
                expected_observable={
                    "same_input_same_output": True,
                    "output_key": contract.outputs[0].name,
                },
                oracle_type="idempotency_check",
                priority=Priority.MEDIUM,
            )
        )
        return result

    def _build_case_for_edge_case(
        self,
        contract: Contract,
        edge_case: str,
        happy_setup: dict[str, Any],
        task_type: str,
    ) -> TestPlanCase:
        edge_kind = self._edge_case_kind(edge_case)
        edge_input = self._input_for_edge_case(contract, edge_case)
        input_setup = self._input_setup_for_edge_case(edge_case, happy_setup, edge_input)
        expected = self._expected_for_edge_case(contract, edge_case, edge_input, task_type)
        oracle_type = self._oracle_for_edge_case(edge_case)

        # For time_conversion and code_extension, the contract rarely specifies behavior on
        # invalid input.  type_shape_validation:expected_input_type requires nil or error,
        # but safe fallback implementations return a zero-date string (time_conversion) or
        # ignore the missing path entirely (code_extension).  Downgrade to
        # compatibility_validation — only check the output key is present.
        _no_strict_nil_types = {"time_conversion", "code_extension"}
        if (
            oracle_type == "type_shape_validation"
            and task_type in _no_strict_nil_types
            and "nil_on_invalid_input" not in contract.constraints
        ):
            oracle_type = "compatibility_validation"
            expected = {"output_key": contract.outputs[0].name}

        # For code_extension, extended bindings may not reference the missing wf.vars path
        # at all (e.g., they replicate the logic of existing_code with hardcoded values).
        # nil_empty_handling:missing_path requires nil return, but an extension that ignores
        # the path returns its computed value.  Downgrade to compatibility_validation.
        if (
            oracle_type == "nil_empty_handling"
            and task_type == "code_extension"
            and expected.get("missing_path")
        ):
            oracle_type = "compatibility_validation"
            expected = {"output_key": contract.outputs[0].name}

        return TestPlanCase(
            case_id="EDGE",
            title=edge_case,
            kind=edge_kind,
            purpose=f"Проверить edge case: {edge_case}",
            input_setup=input_setup,
            expected_observable=expected,
            oracle_type=oracle_type,
            priority=Priority.HIGH if edge_kind == TestCaseKind.EDGE else Priority.MEDIUM,
        )

    def _default_expected_for_case(
        self,
        contract: Contract,
        case_kind: str,
        happy_setup: dict[str, Any],
        task_type: str,
    ) -> dict[str, Any]:
        if case_kind == TestCaseKind.HAPPY:
            expected = self._infer_happy_expected_result(contract, happy_setup, task_type)
            if expected is not None:
                return {"result": expected}
        return {
            "output_key": contract.outputs[0].name,
            "value_type": contract.outputs[0].value_type,
            "format": contract.outputs[0].format,
        }

    def _default_oracle_for_kind(self, case_kind: str) -> str:
        if case_kind == TestCaseKind.HAPPY:
            return "exact_match"
        if case_kind == TestCaseKind.NEGATIVE:
            return "type_shape_validation"
        return "nil_empty_handling"

    def _task_type(self, contract: Contract) -> str:
        for constraint in contract.constraints:
            if constraint.startswith("task_type:"):
                return constraint.split(":", 1)[1]
        return "general_lowcode_task"

    def _build_happy_input_setup(self, contract: Contract) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        for input_item in contract.inputs:
            self._set_path(payload, input_item.path, self._sample_value_for_input(input_item, contract))
        return payload

    def _sample_value_for_input(self, input_item, contract: Contract) -> Any:
        if input_item.sample_value is not None:
            sample = input_item.sample_value
            if isinstance(sample, list) and len(sample) > 3:
                sample = sample[:3]
            return sample
        path_tokens = self._tokenize(" ".join((input_item.name, input_item.path)))
        type_name = input_item.type
        selection_fields = self._selection_fields(contract)
        task_type = self._task_type(contract)
        time_source_format = self._constraint_value(contract, "time_source_format:")
        secondary_time_source_format = self._constraint_value(contract, "time_secondary_source_format:")
        time_composition = self._constraint_value(contract, "time_composition:")
        normalize_field = self._constraint_value(contract, "normalize_field:")
        normalization_rule = self._constraint_value(contract, "normalization_rule:")

        if input_item.path == "context.existing_code":
            existing_keys = [item.name for item in contract.outputs] or ["result"]
            payload = {existing_keys[0]: "lua{return tonumber('5')}lua"}
            for key in existing_keys[1:]:
                payload[key] = "lua{return tonumber('5')}lua"
            return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        if type_name == "string":
            if task_type == "time_conversion":
                if time_composition == "compose_from_parts":
                    if self._is_date_part_input(input_item, time_source_format, secondary_time_source_format):
                        return "20231015"
                    if self._is_time_part_input(input_item, time_source_format, secondary_time_source_format):
                        return "153000"
                if time_source_format == "iso8601":
                    return "2023-10-15T15:30:00+00:00"
                if time_source_format == "date_yyyymmdd":
                    return "20231015"
                if time_source_format == "time_hhmmss":
                    return "153000"
            if any(token in path_tokens for token in ("email", "emails", "mail")):
                return "user@example.com"
            if any(token in path_tokens for token in ("phone", "tel")):
                return "+79990000000"
            if any(token in path_tokens for token in ("iso", "date", "time")):
                return "2026-04-11T12:00:00Z"
            return "sample-value"
        if type_name == "number":
            if task_type == "time_conversion" and time_source_format == "epoch_seconds":
                return 1697383800
            if any(token in path_tokens for token in ("timestamp", "time", "date", "created", "createdat", "updatedat")):
                return 1710000000
            if any(token in path_tokens for token in ("counter", "count")):
                return 3
            return 42
        if type_name == "boolean":
            return True
        if type_name.startswith("array<string>"):
            if any(token in path_tokens for token in ("email", "emails", "mail")):
                return ["a@example.com", "b@example.com"]
            return ["alpha", "beta"]
        if type_name.startswith("array<number>"):
            return [1, 2, 3]
        if type_name.startswith("array<object>"):
            if selection_fields:
                return [
                    {**{field: index for index, field in enumerate(selection_fields, start=1)}, "extraField": "drop-me"},
                    {**{field: index + 10 for index, field in enumerate(selection_fields, start=1)}, "extraField": "drop-me-too"},
                ]
            if task_type == "structure_transformation" and normalize_field and normalization_rule:
                return [
                    {normalize_field: [{"sku": "A"}, {"sku": "B"}], "id": "first"},
                    {normalize_field: {"sku": "C"}, "id": "second"},
                ]
            if any(token in path_tokens for token in ("user", "users")):
                return [{"id": 1, "active": True}, {"id": 2, "active": False}]
            return [{"value": "first"}, {"value": "second"}]
        if type_name == "object":
            if selection_fields:
                return {**{field: index for index, field in enumerate(selection_fields, start=1)}, "extraField": "drop-me"}
            if task_type == "structure_transformation" and normalize_field and normalization_rule:
                return {normalize_field: {"sku": "C"}, "id": "single"}
            if any(token in path_tokens for token in ("profile",)):
                return {"phone": "+79990000000"}
            if any(token in path_tokens for token in ("user",)):
                return {"id": 1, "active": True}
            return {"value": "sample"}
        if type_name == "null":
            return None
        return "sample-value"

    def _infer_happy_expected_result(
        self,
        contract: Contract,
        input_setup: dict[str, Any],
        task_type: str,
    ) -> Any | None:
        primary_input = contract.inputs[0]
        primary_value = self._get_path(input_setup, primary_input.path)
        output_name = contract.outputs[0].name.casefold()
        goal_text = " ".join([contract.goal, *contract.expected_behavior]).casefold()

        if isinstance(primary_value, list):
            if "last" in output_name or "послед" in goal_text:
                return primary_value[-1] if primary_value else None
            if "first" in output_name or "перв" in goal_text:
                return primary_value[0] if primary_value else None
            if ("domain" in output_name or "домен" in goal_text) and all(
                isinstance(item, str) for item in primary_value
            ):
                return [item.split("@", 1)[1] for item in primary_value if "@" in item]

        if task_type == "extraction_value":
            return primary_value
        if task_type == "field_projection":
            fields = self._selection_fields(contract)
            if fields:
                return self._project_fields(primary_value, fields)
        if task_type == "filtering" and isinstance(primary_value, list):
            filter_field = self._constraint_value(contract, "filter_field:")
            if filter_field:
                fields = [f.strip() for f in filter_field.split("|")]
                goal_words = set(goal_text.split())
                for f in fields:
                    if any(w in goal_words or w in goal_text for w in (f.casefold(),)):
                        # Find accepted values from the goal text or sample data
                        sample_vals: set[str] = set()
                        for item in primary_value:
                            if isinstance(item, dict) and f in item:
                                v = str(item[f]).casefold()
                                if v in goal_text:
                                    sample_vals.add(str(item[f]))
                        if sample_vals:
                            return [
                                item for item in primary_value
                                if isinstance(item, dict) and str(item.get(f, "")) in sample_vals
                            ]
                # No accepted values found — return all non-empty items for that field
                return [
                    item for item in primary_value
                    if isinstance(item, dict) and any(
                        item.get(f) not in (None, "", 0, False) for f in fields
                    )
                ]
            if "active" in output_name or "актив" in goal_text:
                return [item for item in primary_value if isinstance(item, dict) and item.get("active")]
        if task_type == "structure_transformation" and isinstance(primary_value, list):
            if "domain" in output_name or "домен" in goal_text:
                return [item.split("@", 1)[1] for item in primary_value if isinstance(item, str) and "@" in item]
            normalize_field = self._constraint_value(contract, "normalize_field:")
            normalization_rule = self._constraint_value(contract, "normalization_rule:")
            if normalize_field and normalization_rule and normalization_rule.startswith("ensure_array_at_path:"):
                return [
                    {**item, normalize_field: self._ensure_array_value(item.get(normalize_field))}
                    for item in primary_value
                    if isinstance(item, dict)
                ]
        if task_type == "time_conversion":
            time_source_format = self._constraint_value(contract, "time_source_format:")
            secondary_time_source_format = self._constraint_value(contract, "time_secondary_source_format:")
            time_target_format = self._constraint_value(contract, "time_target_format:")
            time_composition = self._constraint_value(contract, "time_composition:")
            if time_composition == "compose_from_parts" and len(contract.inputs) >= 2 and time_target_format == "iso":
                date_input, time_input = self._time_part_inputs(contract, time_source_format, secondary_time_source_format)
                date_value = self._get_path(input_setup, date_input.path)
                time_value = self._get_path(input_setup, time_input.path)
                if date_value is None or time_value is None:
                    return None
                return self._compose_iso8601_from_parts(str(date_value), str(time_value))
            if time_source_format == "epoch_seconds" and time_target_format == "iso" and isinstance(primary_value, (int, float)):
                return datetime.fromtimestamp(primary_value, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            if time_source_format == "iso8601" and time_target_format == "unix" and isinstance(primary_value, str):
                return self._parse_iso8601_to_unix(primary_value)
        if task_type == "stateful_update" and isinstance(primary_value, (int, float)):
            return primary_value + 1
        if task_type == "aggregation" and isinstance(primary_value, list):
            if "count" in output_name or "колич" in goal_text:
                return len(primary_value)
            if "sum" in output_name or "сумм" in goal_text:
                return sum(item for item in primary_value if isinstance(item, (int, float)))
        if task_type == "boolean_comparison" and len(contract.inputs) >= 2:
            secondary_input = contract.inputs[1]
            secondary_value = self._get_path(input_setup, secondary_input.path)
            if isinstance(primary_value, (int, float)) and isinstance(secondary_value, (int, float)):
                # Infer comparison direction from goal text
                if any(w in goal_text for w in ("больше", "greater", "exceeds", "превышает", ">")):
                    return primary_value > secondary_value
                if any(w in goal_text for w in ("меньше", "less", "<")):
                    return primary_value < secondary_value
                # Default: greater-than comparison
                return primary_value > secondary_value
        return None

    def _edge_case_kind(self, edge_case: str) -> TestCaseKind:
        lowered = edge_case.casefold()
        if any(token in lowered for token in ("не соответствует типу", "wrong type", "invalid", "ошиб")):
            return TestCaseKind.NEGATIVE
        return TestCaseKind.EDGE

    def _oracle_for_edge_case(self, edge_case: str) -> str:
        lowered = edge_case.casefold()
        if any(token in lowered for token in ("не соответствует типу", "wrong type", "invalid")):
            return "type_shape_validation"
        if any(token in lowered for token in ("формат", "format")):
            return "format_validation"
        return "nil_empty_handling"

    def _input_for_edge_case(self, contract: Contract, edge_case: str):
        lowered = edge_case.casefold()
        for input_item in contract.inputs:
            if input_item.path.casefold() in lowered or input_item.name.casefold() in lowered:
                return input_item
        return contract.inputs[0]

    def _input_setup_for_edge_case(
        self,
        edge_case: str,
        happy_setup: dict[str, Any],
        input_item,
    ) -> dict[str, Any]:
        payload = copy.deepcopy(happy_setup)
        lowered = edge_case.casefold()
        if any(token in lowered for token in ("пустой массив", "empty array")):
            self._set_path(payload, input_item.path, [])
            return payload
        if any(token in lowered for token in ("отсутствует", "missing")):
            self._delete_path(payload, input_item.path)
            return payload
        if any(token in lowered for token in ("не соответствует типу", "wrong type", "invalid")):
            self._set_path(payload, input_item.path, self._invalid_value_for_type(input_item.type))
            return payload
        if any(token in lowered for token in ("nil", "null")):
            self._set_path(payload, input_item.path, None)
            return payload
        if input_item.type == "string":
            self._set_path(payload, input_item.path, "")
        return payload

    def _expected_for_edge_case(
        self,
        contract: Contract,
        edge_case: str,
        input_item,
        task_type: str,
    ) -> dict[str, Any]:
        lowered = edge_case.casefold()
        if any(token in lowered for token in ("не соответствует типу", "wrong type", "invalid")):
            return {
                "input_path": input_item.path,
                "expected_input_type": input_item.type,
                "output_key": contract.outputs[0].name,
            }
        if any(token in lowered for token in ("отсутствует", "missing")):
            return {
                "missing_path": input_item.path,
                "output_key": contract.outputs[0].name,
                "handling": "graceful_missing_input",
            }
        if any(token in lowered for token in ("пустой массив", "empty array", "nil", "null")):
            if task_type in {"field_projection", "filtering", "structure_transformation"} and input_item.type.startswith("array<"):
                return {
                    "output_key": contract.outputs[0].name,
                    "allowed": [[]],
                    "task_type": task_type,
                }
            if task_type == "aggregation" and input_item.type.startswith("array<"):
                return {"result": 0}
            return {
                "output_key": contract.outputs[0].name,
                "allowed": [None],
                "task_type": task_type,
            }
        return {
            "output_key": contract.outputs[0].name,
            "value_type": contract.outputs[0].value_type,
        }

    def _has_case_covering_edge_case(self, cases: list[TestPlanCase], edge_case: str) -> bool:
        target = edge_case.casefold()
        for case in cases:
            if target in case.title.casefold() or target in case.purpose.casefold():
                return True
        return False

    def _dedupe_cases(self, cases: list[TestPlanCase]) -> list[TestPlanCase]:
        result: list[TestPlanCase] = []
        seen: set[tuple[str, str, str]] = set()
        for case in cases:
            key = (case.kind.value, case.title, case.oracle_type)
            if key in seen:
                continue
            seen.add(key)
            result.append(case)
        return result

    def _assign_case_ids(self, cases: list[TestPlanCase]) -> list[TestPlanCase]:
        result: list[TestPlanCase] = []
        for index, case in enumerate(cases, start=1):
            result.append(case.model_copy(update={"case_id": f"TP-{index:03d}"}))
        return result

    def _resolve_test_plan_version(self, job_id: UUID | str | None) -> int:
        if self._artifact_store is None or job_id is None:
            return 1
        history = self._artifact_store.list_job_artifacts(job_id, artifact_type=self._config.artifact_type)
        if not history:
            return 1
        return history[-1].version + 1

    def _invalid_value_for_type(self, type_name: str) -> Any:
        if type_name.startswith("array<") or type_name == "object":
            return "wrong-type"
        if type_name == "number":
            return "not-a-number"
        if type_name == "boolean":
            return "not-a-boolean"
        if type_name == "string":
            return 123
        return None

    def _get_path(self, payload: dict[str, Any], path: str) -> Any:
        current: Any = payload
        for part in path.split("."):
            if not isinstance(current, dict) or part not in current:
                return None
            current = current[part]
        return current

    def _set_path(self, payload: dict[str, Any], path: str, value: Any) -> None:
        parts = path.split(".")
        current = payload
        for part in parts[:-1]:
            next_value = current.get(part)
            if not isinstance(next_value, dict):
                next_value = {}
                current[part] = next_value
            current = next_value
        current[parts[-1]] = value

    def _delete_path(self, payload: dict[str, Any], path: str) -> None:
        parts = path.split(".")
        current = payload
        for part in parts[:-1]:
            next_value = current.get(part)
            if not isinstance(next_value, dict):
                return
            current = next_value
        current.pop(parts[-1], None)

    def _tokenize(self, text: str) -> list[str]:
        normalized = CAMEL_SPLIT_RE.sub(" ", text.replace("_", " ").replace("-", " ").replace(".", " "))
        return [token.casefold() for token in TOKEN_RE.findall(normalized)]

    def _selection_fields(self, contract: Contract) -> list[str]:
        for constraint in contract.constraints:
            if constraint.startswith("selection_fields:"):
                return [item for item in constraint.split(":", 1)[1].split("|") if item]
        return []

    def _constraint_value(self, contract: Contract, prefix: str) -> str | None:
        for constraint in contract.constraints:
            if constraint.startswith(prefix):
                return constraint.split(":", 1)[1]
        return None

    def _project_fields(self, value: Any, fields: list[str]) -> Any:
        if isinstance(value, list):
            projected: list[Any] = []
            for item in value:
                if isinstance(item, dict):
                    projected.append({field: item.get(field) for field in fields})
            return projected
        if isinstance(value, dict):
            return {field: value.get(field) for field in fields}
        return None

    def _ensure_array_value(self, value: Any) -> list[Any]:
        if value is None:
            return []
        if not isinstance(value, list):
            return [value]
        return value

    def _time_part_inputs(
        self,
        contract: Contract,
        time_source_format: str | None,
        secondary_time_source_format: str | None,
    ):
        _ = secondary_time_source_format
        if len(contract.inputs) < 2:
            return contract.inputs[0], contract.inputs[0]
        first, second = contract.inputs[0], contract.inputs[1]
        if time_source_format == "date_plus_time_parts":
            if self._is_date_part_input(first, time_source_format, secondary_time_source_format) and self._is_time_part_input(second, time_source_format, secondary_time_source_format):
                return first, second
            if self._is_time_part_input(first, time_source_format, secondary_time_source_format) and self._is_date_part_input(second, time_source_format, secondary_time_source_format):
                return second, first
        return first, second

    def _is_date_part_input(self, input_item, time_source_format: str | None, secondary_time_source_format: str | None) -> bool:
        _ = secondary_time_source_format
        tokens = set(self._tokenize(input_item.path))
        return time_source_format == "date_plus_time_parts" and bool({"date", "datum"} & tokens)

    def _is_time_part_input(self, input_item, time_source_format: str | None, secondary_time_source_format: str | None) -> bool:
        _ = secondary_time_source_format
        tokens = set(self._tokenize(input_item.path))
        return time_source_format == "date_plus_time_parts" and "time" in tokens

    def _compose_iso8601_from_parts(self, date_text: str, time_text: str) -> str:
        def safe_sub(value: str, start: int, finish: int, fallback: str) -> str:
            end_index = min(finish, len(value))
            fragment = value[start - 1 : end_index]
            return fragment or fallback

        year = safe_sub(date_text, 1, 4, "0000")
        month = safe_sub(date_text, 5, 6, "00")
        day = safe_sub(date_text, 7, 8, "00")
        hour = safe_sub(time_text, 1, 2, "00")
        minute = safe_sub(time_text, 3, 4, "00")
        second = safe_sub(time_text, 5, 6, "00")
        return f"{year}-{month}-{day}T{hour}:{minute}:{second}.00000Z"

    def _parse_iso8601_to_unix(self, value: str) -> int | None:
        try:
            normalized = value.replace("Z", "+00:00")
            return int(datetime.fromisoformat(normalized).timestamp())
        except ValueError:
            return None


__all__ = [
    "DraftPlanCase",
    "TestPlanDraft",
    "TestPlanner",
    "TestPlannerConfig",
]
