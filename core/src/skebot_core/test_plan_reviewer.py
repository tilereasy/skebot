"""Reviewer role for validating TestPlan against Contract."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from skebot_core.artifact_store import SQLiteArtifactStore
from skebot_core.llm_adapter import GenerationSettings, LLMAdapter, LLMAdapterError
from skebot_core.prompts import build_test_plan_reviewer_prompt
from skebot_core.schemas import (
    AgentEventStatus,
    ClarificationRequest,
    Contract,
    ReviewArtifactType,
    ReviewDecision,
    ReviewDecisionType,
    TestCaseKind,
    TestPlan,
    WorkflowStage,
)


logger = logging.getLogger(__name__)

TOKEN_RE = re.compile(r"[A-Za-zА-Яа-я0-9]+")
CAMEL_SPLIT_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
GENERIC_TEST_TOKENS = {
    "test",
    "tests",
    "case",
    "cases",
    "happy",
    "edge",
    "negative",
    "basic",
    "path",
    "output",
    "result",
    "format",
    "validation",
    "check",
    "oracle",
    "input",
    "данные",
    "тест",
    "кейс",
    "проверить",
    "базовый",
    "основной",
    "формат",
    "результат",
    "идемпотентность",
    "идемпотентный",
    "повторный",
    "повторно",
    "same",
    "compatibility",
    "compatible",
    "совместимость",
    "existing",
    "code",
    "nil",
    "empty",
    "missing",
    "shape",
    "type",
    "machine",
    "checkable",
    }
HALLUCINATION_MARKERS = {
    "admin",
    "premium",
    "sorted",
    "sorting",
    "dedup",
    "deduplicate",
    "deduplication",
    "архив",
    "archive",
    "deleted",
    "delete",
    "удален",
    "удаленн",
}


class TestPlanReviewerConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    prompt_template_id: str = "test-plan-reviewer.v1"
    default_temperature: float = 0.0
    default_json_retries: int = 2
    review_artifact_type: str = "test_plan_review_decision"


class TestPlanReviewDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    decision: Literal["approve", "regenerate", "clarify_user"] | None = None
    reason_codes: list[str] = Field(default_factory=list)
    missing_requirements: list[str] = Field(default_factory=list)
    hallucinated_requirements: list[str] = Field(default_factory=list)
    weakened_requirements: list[str] = Field(default_factory=list)
    clarification_questions: list[str] = Field(default_factory=list)
    summary: str | None = None


class TestPlanReviewer:
    """Reviews test plans independently from contract review."""

    def __init__(
        self,
        llm_adapter: LLMAdapter,
        artifact_store: SQLiteArtifactStore | None = None,
        config: TestPlanReviewerConfig | None = None,
    ) -> None:
        self._llm_adapter = llm_adapter
        self._artifact_store = artifact_store
        self._config = config or TestPlanReviewerConfig()

    def review_test_plan(
        self,
        contract: Contract,
        test_plan: TestPlan,
        *,
        job_id: UUID | str | None = None,
    ) -> ReviewDecision:
        prompt = build_test_plan_reviewer_prompt(contract=contract, test_plan=test_plan)

        try:
            draft = self._llm_adapter.generate_json(
                prompt,
                TestPlanReviewDraft,
                GenerationSettings(
                    prompt_template_id=self._config.prompt_template_id,
                    temperature=self._config.default_temperature,
                    json_retries=self._config.default_json_retries,
                ),
            )
        except LLMAdapterError as exc:
            logger.warning("test_plan_reviewer_fallback test_plan_id=%s error=%s", test_plan.test_plan_id, exc)
            draft = TestPlanReviewDraft()

        signals = self._collect_review_signals(contract, test_plan)
        review = self._normalize_review(test_plan, draft, signals)

        if self._artifact_store is not None and job_id is not None:
            clarification_request: ClarificationRequest | None = None
            if review.decision == ReviewDecisionType.CLARIFY_USER:
                asked_at = datetime.now(timezone.utc)
                stored_request = self._artifact_store.create_clarification_request(
                    job_id,
                    task_id=contract.task_id,
                    contract_version=test_plan.version,
                    source_stage=WorkflowStage.TEST_REVIEW,
                    questions=review.clarification_questions,
                    asked_by="reviewer",
                    blocking=True,
                    created_at=asked_at,
                )
                clarification_request = ClarificationRequest(
                    clarification_id=stored_request.id,
                    task_id=contract.task_id,
                    contract_version=test_plan.version,
                    source_stage=WorkflowStage.TEST_REVIEW,
                    asked_by="reviewer",
                    asked_at=asked_at,
                    questions=review.clarification_questions,
                    blocking=True,
                )
                self._artifact_store.save_artifact(job_id, "clarification_request", clarification_request)

            self._artifact_store.save_artifact(
                job_id,
                self._config.review_artifact_type,
                review,
                version=test_plan.version,
            )

            if review.decision == ReviewDecisionType.APPROVE:
                next_stage = WorkflowStage.TEST_REVIEW
                status = AgentEventStatus.COMPLETED
            elif review.decision == ReviewDecisionType.CLARIFY_USER:
                next_stage = WorkflowStage.USER_CLARIFICATION
                status = AgentEventStatus.WAITING_USER_CLARIFICATION
            else:
                next_stage = WorkflowStage.TEST_PLAN_GENERATION
                status = AgentEventStatus.PENDING

            self._artifact_store.append_event(
                job_id,
                stage=WorkflowStage.TEST_REVIEW,
                status=status,
                summary=review.summary,
                payload={
                    "review_id": str(review.review_id),
                    "decision": review.decision.value,
                    "test_plan_version": test_plan.version,
                    "clarification_id": (
                        str(clarification_request.clarification_id)
                        if clarification_request is not None
                        else None
                    ),
                },
            )
            self._artifact_store.update_job(
                job_id,
                status=status,
                current_stage=next_stage,
            )

        return review

    def _normalize_review(
        self,
        test_plan: TestPlan,
        draft: TestPlanReviewDraft,
        signals: dict[str, list[str]],
    ) -> ReviewDecision:
        reason_codes = self._dedupe(
            [self._slugify_reason(item) for item in draft.reason_codes if item.strip()]
            + [self._slugify_reason(item) for item in signals["reason_codes"]]
        )
        missing_requirements = self._dedupe(
            self._normalize_text_list(draft.missing_requirements) + signals["missing_requirements"]
        )
        hallucinated_requirements = self._dedupe(
            self._normalize_text_list(draft.hallucinated_requirements) + signals["hallucinated_requirements"]
        )
        weakened_requirements = self._dedupe(
            self._normalize_text_list(draft.weakened_requirements) + signals["weakened_requirements"]
        )
        clarification_questions = self._dedupe(
            self._normalize_text_list(draft.clarification_questions) + signals["clarification_questions"]
        )

        decision = self._resolve_decision(
            raw_decision=draft.decision,
            reason_codes=reason_codes,
            missing_requirements=missing_requirements,
            hallucinated_requirements=hallucinated_requirements,
            weakened_requirements=weakened_requirements,
            clarification_questions=clarification_questions,
        )

        if decision == ReviewDecisionType.APPROVE:
            reason_codes = []
            missing_requirements = []
            hallucinated_requirements = []
            weakened_requirements = []
            clarification_questions = []

        summary = self._build_summary(
            raw_summary=draft.summary,
            decision=decision,
            missing_requirements=missing_requirements,
            hallucinated_requirements=hallucinated_requirements,
            weakened_requirements=weakened_requirements,
            clarification_questions=clarification_questions,
        )

        return ReviewDecision(
            review_id=uuid4(),
            artifact_type=ReviewArtifactType.TEST_PLAN,
            artifact_version=test_plan.version,
            decision=decision,
            reason_codes=reason_codes,
            missing_requirements=missing_requirements,
            hallucinated_requirements=hallucinated_requirements,
            weakened_requirements=weakened_requirements,
            needs_user_clarification=decision == ReviewDecisionType.CLARIFY_USER,
            clarification_questions=clarification_questions,
            summary=summary,
        )

    def _collect_review_signals(
        self,
        contract: Contract,
        test_plan: TestPlan,
    ) -> dict[str, list[str]]:
        signals = {
            "reason_codes": [],
            "missing_requirements": [],
            "hallucinated_requirements": [],
            "weakened_requirements": [],
            "clarification_questions": [],
        }
        contract_text = json.dumps(contract.model_dump(mode="json"), ensure_ascii=False).casefold()
        output_key = contract.outputs[0].name
        output_format = contract.outputs[0].format
        input_paths = {item.path for item in contract.inputs}
        if test_plan.contract_id != contract.contract_id:
            signals["hallucinated_requirements"].append("TestPlan привязан к другому contract_id.")
            signals["reason_codes"].append("contract_id_mismatch")

        happy_cases = [case for case in test_plan.cases if case.kind == TestCaseKind.HAPPY]
        if not happy_cases:
            signals["missing_requirements"].append("В TestPlan отсутствует happy path для основной задачи.")
            signals["reason_codes"].append("missing_happy_path")
        else:
            main_case = happy_cases[0]
            if main_case.oracle_type not in {"exact_match", "format_validation", "type_shape_validation"}:
                signals["weakened_requirements"].append(
                    "Happy path использует слишком слабый oracle_type для основной задачи."
                )
                signals["reason_codes"].append("weak_happy_oracle")
            if output_key not in json.dumps(main_case.expected_observable, ensure_ascii=False):
                if "result" not in main_case.expected_observable:
                    signals["weakened_requirements"].append(
                        f"Happy path не фиксирует expected observable для выходного ключа {output_key}."
                    )
                    signals["reason_codes"].append("missing_expected_output_key")

        for edge_case in contract.edge_cases:
            if not any(edge_case.casefold() in case.title.casefold() or edge_case.casefold() in case.purpose.casefold() for case in test_plan.cases):
                signals["missing_requirements"].append(
                    f"Edge case из контракта не покрыт тест-планом: {edge_case}"
                )
                signals["reason_codes"].append("missing_contract_edge_case")

        if any(
            token in edge.casefold()
            for edge in contract.edge_cases
            for token in ("отсутствует", "не соответствует типу", "nil", "пуст", "empty")
        ) and not any(case.kind == TestCaseKind.NEGATIVE for case in test_plan.cases):
            signals["weakened_requirements"].append(
                "Контракт подразумевает negative scenarios, но в TestPlan нет negative cases."
            )
            signals["reason_codes"].append("missing_negative_cases")

        if output_format != "json" and not any(case.oracle_type == "format_validation" for case in test_plan.cases):
            signals["weakened_requirements"].append(
                "TestPlan не проверяет output format из контракта."
            )
            signals["reason_codes"].append("missing_format_validation")

        if "preserve_existing_code_structure" in contract.constraints and not any(
            case.oracle_type == "compatibility_validation" for case in test_plan.cases
        ):
            signals["weakened_requirements"].append(
                "Контракт требует compatibility с existing code, но в плане нет такого теста."
            )
            signals["reason_codes"].append("missing_existing_code_compatibility")

        for case in test_plan.cases:
            if not isinstance(case.input_setup, dict) or not case.input_setup:
                signals["weakened_requirements"].append(
                    f"Case {case.case_id} не содержит исполнимый input_setup."
                )
                signals["reason_codes"].append("non_executable_input_setup")
            if not isinstance(case.expected_observable, dict) or not case.expected_observable:
                signals["weakened_requirements"].append(
                    f"Case {case.case_id} не содержит machine-checkable expected_observable."
                )
                signals["reason_codes"].append("non_machine_checkable_expected")
            if not case.oracle_type.strip():
                signals["weakened_requirements"].append(f"Case {case.case_id} не содержит oracle_type.")
                signals["reason_codes"].append("missing_oracle_type")
            case_json = json.dumps(case.expected_observable, ensure_ascii=False)
            if "output_key" in case.expected_observable and case.expected_observable["output_key"] != output_key:
                signals["hallucinated_requirements"].append(
                    f"Case {case.case_id} проверяет выдуманный output_key={case.expected_observable['output_key']} вместо {output_key}."
                )
                signals["reason_codes"].append("unexpected_output_key")
            if "format" in case.expected_observable and case.expected_observable["format"] != output_format:
                signals["hallucinated_requirements"].append(
                    f"Case {case.case_id} проверяет format={case.expected_observable['format']} вне контракта."
                )
                signals["reason_codes"].append("unexpected_output_format")

            if "input_path" in case.expected_observable and case.expected_observable["input_path"] not in input_paths:
                signals["hallucinated_requirements"].append(
                    f"Case {case.case_id} ссылается на выдуманный input_path={case.expected_observable['input_path']}."
                )
                signals["reason_codes"].append("unexpected_input_path")
            if "missing_path" in case.expected_observable and case.expected_observable["missing_path"] not in input_paths:
                signals["hallucinated_requirements"].append(
                    f"Case {case.case_id} ссылается на выдуманный missing_path={case.expected_observable['missing_path']}."
                )
                signals["reason_codes"].append("unexpected_missing_path")

            hallucinated_tokens = self._hallucinated_case_tokens(case.title, case.purpose, contract_text)
            if hallucinated_tokens:
                signals["hallucinated_requirements"].append(
                    f"Case {case.case_id} вводит неподтвержденные требования: {', '.join(hallucinated_tokens)}."
                )
                signals["reason_codes"].append("hallucinated_case_requirement")

            if case.kind == TestCaseKind.HAPPY and "same_input_same_output" in case_json:
                signals["weakened_requirements"].append(
                    f"Case {case.case_id} подменяет основную задачу проверкой идемпотентности."
                )
                signals["reason_codes"].append("happy_path_replaced_by_secondary_check")

        if contract.incomplete_task:
            signals["clarification_questions"].extend(contract.clarification_questions)
            if contract.clarification_questions:
                signals["reason_codes"].append("contract_still_incomplete")

        return {key: self._dedupe(value) for key, value in signals.items()}

    def _resolve_decision(
        self,
        *,
        raw_decision: str | None,
        reason_codes: list[str],
        missing_requirements: list[str],
        hallucinated_requirements: list[str],
        weakened_requirements: list[str],
        clarification_questions: list[str],
    ) -> ReviewDecisionType:
        if raw_decision == ReviewDecisionType.CLARIFY_USER.value and clarification_questions:
            return ReviewDecisionType.CLARIFY_USER
        if clarification_questions:
            return ReviewDecisionType.CLARIFY_USER
        if raw_decision == ReviewDecisionType.REGENERATE.value:
            return ReviewDecisionType.REGENERATE
        if missing_requirements or hallucinated_requirements or weakened_requirements or reason_codes:
            return ReviewDecisionType.REGENERATE
        return ReviewDecisionType.APPROVE

    def _hallucinated_case_tokens(
        self,
        title: str,
        purpose: str,
        contract_text: str,
    ) -> list[str]:
        tokens = set(self._tokenize(f"{title} {purpose}"))
        suspicious = []
        for token in tokens:
            if token in GENERIC_TEST_TOKENS or token in contract_text:
                continue
            if token in HALLUCINATION_MARKERS:
                suspicious.append(token)
        return sorted(suspicious)

    def _build_summary(
        self,
        *,
        raw_summary: str | None,
        decision: ReviewDecisionType,
        missing_requirements: list[str],
        hallucinated_requirements: list[str],
        weakened_requirements: list[str],
        clarification_questions: list[str],
    ) -> str:
        if raw_summary and raw_summary.strip():
            return raw_summary.strip()
        if decision == ReviewDecisionType.APPROVE:
            return "План тестов покрывает контракт и достаточен для генерации исполнимых тестов"
        if decision == ReviewDecisionType.CLARIFY_USER:
            return (
                "План тестов упирается в неполный контракт: "
                f"{clarification_questions[0]}"
            )
        issues = missing_requirements + hallucinated_requirements + weakened_requirements
        return "План тестов нужно перегенерировать: " + (issues[0] if issues else "найдены несоответствия контракту")

    def _tokenize(self, text: str) -> list[str]:
        normalized = CAMEL_SPLIT_RE.sub(" ", text.replace("_", " ").replace("-", " ").replace(".", " "))
        return [token.casefold() for token in TOKEN_RE.findall(normalized)]

    def _normalize_text_list(self, values: list[str]) -> list[str]:
        return [item.strip() for item in values if item and item.strip()]

    def _slugify_reason(self, value: str) -> str:
        return re.sub(r"[^a-z0-9_]+", "_", value.casefold().strip()).strip("_")

    def _dedupe(self, values: list[str]) -> list[str]:
        result: list[str] = []
        seen: set[str] = set()
        for item in values:
            if item in seen:
                continue
            seen.add(item)
            result.append(item)
        return result


__all__ = [
    "TestPlanReviewDraft",
    "TestPlanReviewer",
    "TestPlanReviewerConfig",
]
