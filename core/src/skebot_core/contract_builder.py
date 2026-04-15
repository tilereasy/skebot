"""Contract Builder for transforming TaskEnvelope into a normalized Contract."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from skebot_core.artifact_store import SQLiteArtifactStore
from skebot_core.llm_adapter import GenerationSettings, LLMAdapter, LLMAdapterError
from skebot_core.prompts import build_contract_builder_prompt
from skebot_core.schemas import (
    AgentEventStatus,
    Contract,
    ContractInput,
    ContractOutput,
    RegenerationBrief,
    TaskEnvelope,
    TaskMode,
    WorkflowStage,
)


logger = logging.getLogger(__name__)

TOKEN_RE = re.compile(r"[A-Za-zА-Яа-я0-9]+")
CAMEL_SPLIT_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
VAGUE_TERMS = {
    "data",
    "some",
    "something",
    "value",
    "values",
    "input",
    "payload",
    "context",
    "field",
    "fields",
    "item",
    "items",
    "result",
    "output",
    "данные",
    "значение",
    "значения",
    "поле",
    "поля",
    "контекст",
    "key",
    "keys",
    "variable",
    "variables",
    "переменная",
    "переменные",
    "переменных",
    "ключ",
    "ключи",
    "ключей",
}

BASE_ACCEPTANCE_CRITERIA = [
    "Ответ соответствует задаче пользователя",
    "Код синтаксически исполним в целевой среде",
    "Выход оформлен в нужном формате",
]

LOWCODE_BASE_CONSTRAINTS = [
    "use_direct_data_access",
    "no_jsonpath",
    "wrap_lua_in_jsonstring",
    "prefer_minimal_solution",
    "respect_lowcode_runtime",
]

FIELD_PROJECTION_MARKERS = (
    "очист",
    "оставь",
    "сохрани",
    "убери",
    "удали",
    "keep",
    "preserve",
    "remove",
    "only",
    "clean",
)
FIELD_SELECTION_MARKERS = (
    "переменная",
    "переменные",
    "переменных",
    "поле",
    "поля",
    "полей",
    "field",
    "fields",
    "key",
    "keys",
    "ключ",
    "ключи",
    "ключей",
)
FIELD_LIST_CONTEXT_RE = re.compile(
    r"\b(?:переменная|переменные|переменных|поле|поля|полей|field|fields|key|keys|ключ|ключи|ключей)\b(?:\s+|:)\s*([A-Za-zА-Яа-яЁё0-9_,\-\s]+)",
    re.IGNORECASE,
)
FIELD_SELECTION_RE = re.compile(
    r"\b(?:переменная|переменные|переменных|поле|поля|полей|field|fields|key|keys|ключ|ключи|ключей)\b",
    re.IGNORECASE,
)
IDENTIFIER_RE = re.compile(r"[A-Za-zА-Яа-яЁё_][A-Za-zА-Яа-яЁё0-9_]*")

TASK_TYPE_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    (
        "code_extension",
        ("дополни", "добавь", "исправь", "patch", "modify", "extend", "existing code", "код"),
    ),
    (
        "field_projection",
        ("очист", "оставь", "сохрани", "убери", "удали", "keep", "preserve", "remove"),
    ),
    (
        "stateful_update",
        ("state", "counter", "increment", "увелич", "обнови", "обновляй", "состояни"),
    ),
    (
        "time_conversion",
        (
            "timestamp",
            "unix",
            "utc",
            "iso",
            "date",
            "time",
            "createdat",
            "updatedat",
            "дата",
            "время",
            "таймстамп",
            "формат",
            "сконверт",
            "конверт",
        ),
    ),
    (
        "filtering",
        ("filter", "only", "active", "оставь", "отфильтр", "только", "где"),
    ),
    (
        "structure_transformation",
        ("transform", "convert", "map", "сформир", "преобраз", "собери", "разверни"),
    ),
    (
        "aggregation",
        ("count", "sum", "avg", "колич", "сумм", "подсчитай"),
    ),
    (
        "extraction_value",
        ("get", "take", "extract", "return", "возьми", "получи", "извлеки", "верни", "последн", "перв"),
    ),
]

# ── Score-based task type classification ──────────────────────────────────────
# Each rule: (task_type, keyword, score, negative_context_regex_or_None)
# Higher score wins. Negative context prevents match when surrounding text is wrong.
_CLASSIFICATION_RULES: list[tuple[str, str, int, re.Pattern[str] | None]] = [
    # ── strong signals (score >= 10) ──
    ("aggregation", "суммарн", 12, None),
    ("aggregation", "сумму ", 12, None),
    ("aggregation", "суммир", 12, None),
    ("aggregation", "посчитай", 11, None),
    ("aggregation", "подсчитай", 11, None),
    ("aggregation", "подсчёт", 11, None),
    ("aggregation", "количество", 10, None),
    ("aggregation", "сколько", 10, None),
    ("aggregation", "sum ", 10, None),
    ("aggregation", "count ", 10, None),
    ("aggregation", "avg ", 10, None),
    ("aggregation", "average", 10, None),
    ("aggregation", "среднее", 10, None),
    ("aggregation", "максимальн", 10, None),
    ("aggregation", "минимальн", 10, None),
    ("aggregation", "найди макс", 11, None),
    ("aggregation", "найди мин", 11, None),
    ("aggregation", "max ", 10, None),
    ("aggregation", "min ", 10, None),
    ("filtering", "отфильтр", 12, None),
    ("filtering", "фильтр", 11, None),
    ("filtering", "filter", 11, None),
    ("grouping", "сгруппируй", 15, None),
    ("grouping", "группир", 14, None),
    ("grouping", "group by", 14, None),
    ("grouping", "group ", 12, None),
    ("merge_dedup", "объедини", 13, None),
    ("merge_dedup", "merge", 13, None),
    ("merge_dedup", "дедупл", 14, None),
    ("merge_dedup", "удалив дубл", 14, None),
    ("merge_dedup", "удалить дубл", 14, None),
    ("merge_dedup", "dedup", 14, None),
    ("string_split", "раздели строку", 15, None),
    ("string_split", "раздели ", 12, re.compile(r"раздели\s+(?:массив|список|таблиц)", re.IGNORECASE)),
    ("string_split", "split", 11, None),
    ("string_split", "разбей ", 11, None),
    ("string_split", "разбить", 11, None),
    ("boolean_comparison", "больше ли", 14, None),
    ("boolean_comparison", "меньше ли", 14, None),
    ("boolean_comparison", "равно ли", 14, None),
    ("boolean_comparison", "проверь,", 10, None),
    ("boolean_comparison", "сравни", 12, None),
    ("boolean_comparison", "compare", 12, None),
    ("boolean_comparison", "верни true если", 13, None),
    ("boolean_comparison", "верни false если", 13, None),
    ("boolean_comparison", "return true", 11, None),
    # ── time conversion ──
    ("time_conversion", "преобразуй строку даты", 15, None),
    ("time_conversion", "конвертируй дату", 14, None),
    ("time_conversion", "конвертируй время", 14, None),
    ("time_conversion", "сконвертируй", 14, None),
    ("time_conversion", "из формата", 13, None),
    ("time_conversion", "в формат", 12, None),
    ("time_conversion", "timestamp", 10, None),
    ("time_conversion", "unix", 10, None),
    ("time_conversion", "iso 8601", 10, None),
    # ── field projection (strong: "извлеки только поля") ──
    ("field_projection", "извлеки только поля", 15, None),
    ("field_projection", "извлеки поля", 14, None),
    ("field_projection", "только поля", 13, None),
    ("field_projection", "сохрани только поля", 14, None),
    ("field_projection", "оставь только поля", 14, None),
    # ── weak signals (score 1-5) — only win if nothing stronger matched ──
    ("filtering", "оставив только", 6, None),
    ("filtering", "только те", 7, None),
    ("extraction_value", "получи последн", 8, None),
    ("extraction_value", "получи перв", 8, None),
    ("extraction_value", "извлеки", 5, None),
    ("extraction_value", "получи", 4, None),
    ("extraction_value", "верни", 2, None),
    ("extraction_value", "возьми", 4, None),
]


@dataclass(slots=True)
class RuntimePathDescriptor:
    path: str
    source: str
    type_name: str
    name: str
    tokens: set[str] = field(default_factory=set)
    required: bool = True


class ContractBuilderConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    prompt_template_id: str = "contract-builder.v1"
    default_temperature: float = 0.2
    default_json_retries: int = 2
    artifact_type: str = "contract"


class DraftInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = None
    path: str | None = None
    source: str | None = None
    type: str | None = None
    required: bool = True


class DraftOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = None
    format: str | None = None
    value_type: str | None = None


class LowcodeBindingSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    json_key: str | None = None
    lua_shape: Literal["return_expression", "statement_block"] | None = None
    helper_requirements: list[str] = Field(default_factory=list)


class ContractBuilderDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    task_type: str | None = None
    goal: str | None = None
    expected_behavior: list[str] = Field(default_factory=list)
    inputs: list[DraftInput] = Field(default_factory=list)
    outputs: list[DraftOutput] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    edge_cases: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    clarification_questions: list[str] = Field(default_factory=list)
    lowcode_binding: LowcodeBindingSpec | None = None


class ContractBuilder:
    """Builds a normalized Contract from TaskEnvelope."""

    def __init__(
        self,
        llm_adapter: LLMAdapter,
        artifact_store: SQLiteArtifactStore | None = None,
        config: ContractBuilderConfig | None = None,
    ) -> None:
        self._llm_adapter = llm_adapter
        self._artifact_store = artifact_store
        self._config = config or ContractBuilderConfig()

    def build_contract(
        self,
        task: TaskEnvelope,
        *,
        regeneration_brief: RegenerationBrief | None = None,
        job_id: UUID | str | None = None,
        temperature: float | None = None,
        retrieval_hints: list[str] | None = None,
    ) -> Contract:
        inventory = self._build_inventory(task)
        task_text = self._task_text(task)
        task_type_hint = self._classify_task_type(task_text, task.context.existing_code, inventory)
        previous_contract = self._previous_contract_from_brief(job_id, regeneration_brief)
        prompt = self._build_prompt(task, inventory, task_type_hint, regeneration_brief, previous_contract, retrieval_hints)

        try:
            draft = self._llm_adapter.generate_json(
                prompt,
                ContractBuilderDraft,
                GenerationSettings(
                    prompt_template_id=self._config.prompt_template_id,
                    temperature=temperature or self._config.default_temperature,
                    json_retries=self._config.default_json_retries,
                ),
            )
        except LLMAdapterError as exc:
            logger.warning("contract_builder_fallback task_id=%s error=%s", task.task_id, exc)
            if previous_contract is not None:
                draft = self._draft_from_contract(previous_contract)
            else:
                draft = self._heuristic_draft(task, inventory, task_text, task_type_hint)

        contract = self._normalize_contract(
            task,
            draft,
            inventory,
            task_text,
            task_type_hint,
            regeneration_brief,
            job_id,
        )

        if self._artifact_store is not None and job_id is not None:
            self._artifact_store.save_artifact(job_id, self._config.artifact_type, contract, version=contract.version)
            self._artifact_store.append_event(
                job_id,
                stage=WorkflowStage.CONTRACT_BUILD,
                status=(
                    AgentEventStatus.WAITING_USER_CLARIFICATION
                    if contract.incomplete_task
                    else AgentEventStatus.COMPLETED
                ),
                summary=(
                    "Contract Builder сформировал контракт, требуется уточнение пользователя"
                    if contract.incomplete_task
                    else "Contract Builder сформировал формальный контракт"
                ),
                payload={"contract_id": str(contract.contract_id), "version": contract.version},
            )
        return contract

    def _build_prompt(
        self,
        task: TaskEnvelope,
        inventory: list[RuntimePathDescriptor],
        task_type: str,
        regeneration_brief: RegenerationBrief | None,
        previous_contract: Contract | None,
        retrieval_hints: list[str] | None,
    ) -> str:
        return build_contract_builder_prompt(
            task=task,
            task_type=task_type,
            runtime_inventory_lines=[
                f"- {descriptor.path} :: {descriptor.type_name}"
                for descriptor in inventory
                if descriptor.path != "context.files"
            ],
            regeneration_brief=regeneration_brief,
            previous_contract=previous_contract,
            retrieval_hints=retrieval_hints,
        )

    def _normalize_contract(
        self,
        task: TaskEnvelope,
        draft: ContractBuilderDraft,
        inventory: list[RuntimePathDescriptor],
        task_text: str,
        task_type_hint: str,
        regeneration_brief: RegenerationBrief | None,
        job_id: UUID | str | None,
    ) -> Contract:
        version = self._resolve_contract_version(job_id)
        task_type = self._resolve_task_type(draft.task_type, task_type_hint, task.context.existing_code)
        inputs = self._normalize_inputs(task, draft, inventory, task_type, task_text)
        selection_fields = self._extract_selection_fields(task, task_text, inputs, inventory, task_type)
        lowcode_spec = self._resolve_lowcode_spec(task, draft, inputs, task_type, task_text)
        outputs = self._normalize_outputs(task, draft, inputs, lowcode_spec, task_type, task_text)

        missing_information = self._normalize_text_list(draft.missing_information)
        clarification_questions = self._normalize_text_list(draft.clarification_questions)
        self._append_missing_information_for_unresolved_context(
            task,
            inputs,
            inventory,
            task_text,
            task_type,
            missing_information,
            clarification_questions,
        )

        incomplete_task = bool(missing_information or clarification_questions)
        if incomplete_task and not clarification_questions:
            clarification_questions.append("Уточни недостающие данные, чтобы можно было построить точный контракт.")

        constraints = self._normalize_constraints(
            task,
            draft.constraints,
            task_type,
            inputs,
            lowcode_spec,
            outputs,
            selection_fields,
            task_text,
        )
        edge_cases = self._normalize_edge_cases(draft.edge_cases, inputs)
        acceptance_criteria = self._normalize_acceptance_criteria(draft.acceptance_criteria)
        expected_behavior = self._normalize_expected_behavior(
            draft.expected_behavior,
            inputs,
            outputs,
            task_type,
            selection_fields,
        )
        goal = self._normalize_goal(
            draft.goal,
            inputs,
            outputs,
            task_type,
            task_text,
            selection_fields,
        )

        contract = Contract(
            contract_id=uuid4(),
            task_id=task.task_id,
            version=version,
            goal=goal,
            expected_behavior=expected_behavior,
            inputs=inputs,
            outputs=outputs,
            constraints=constraints,
            edge_cases=edge_cases,
            acceptance_criteria=acceptance_criteria,
            missing_information=missing_information,
            clarification_questions=clarification_questions,
            incomplete_task=incomplete_task,
        )
        if regeneration_brief is not None and regeneration_brief.target_artifact_type.value == "contract":
            contract = self._apply_regeneration_guidance(contract, task_text, task_type, regeneration_brief)
        return contract

    def _previous_contract_from_brief(
        self,
        job_id: UUID | str | None,
        regeneration_brief: RegenerationBrief | None,
    ) -> Contract | None:
        if (
            self._artifact_store is None
            or job_id is None
            or regeneration_brief is None
            or regeneration_brief.target_artifact_type.value != "contract"
        ):
            return None
        history = self._artifact_store.list_job_artifacts(job_id, artifact_type=self._config.artifact_type)
        for artifact in history:
            if artifact.version == regeneration_brief.target_artifact_version:
                return Contract.model_validate(artifact.payload_json)
        return None

    def _draft_from_contract(self, contract: Contract) -> ContractBuilderDraft:
        lowcode_binding = None
        json_key = next(
            (item.split(":", 1)[1] for item in contract.constraints if item.startswith("json_output_key:")),
            None,
        )
        lua_shape = next(
            (item.split(":", 1)[1] for item in contract.constraints if item.startswith("lua_shape:")),
            None,
        )
        helper_items = next(
            (item.split(":", 1)[1] for item in contract.constraints if item.startswith("lua_helpers:")),
            None,
        )
        if json_key is not None or lua_shape is not None or helper_items is not None:
            helpers = [] if helper_items in {None, "none"} else [item for item in helper_items.split("|") if item]
            lowcode_binding = LowcodeBindingSpec(
                json_key=json_key,
                lua_shape=lua_shape if lua_shape in {"return_expression", "statement_block"} else None,
                helper_requirements=helpers,
            )

        return ContractBuilderDraft(
            task_type=self._task_type_from_constraints(contract.constraints),
            goal=contract.goal,
            expected_behavior=list(contract.expected_behavior),
            inputs=[
                DraftInput(
                    name=item.name,
                    path=item.path,
                    source=item.source,
                    type=item.type,
                    required=item.required,
                )
                for item in contract.inputs
            ],
            outputs=[
                DraftOutput(
                    name=item.name,
                    format=item.format,
                    value_type=item.value_type,
                )
                for item in contract.outputs
            ],
            constraints=list(contract.constraints),
            edge_cases=list(contract.edge_cases),
            acceptance_criteria=list(contract.acceptance_criteria),
            missing_information=list(contract.missing_information),
            clarification_questions=list(contract.clarification_questions),
            lowcode_binding=lowcode_binding,
        )

    def _resolve_task_type(
        self,
        draft_task_type: str | None,
        task_type_hint: str,
        existing_code: str | None,
    ) -> str:
        normalized = (draft_task_type or "").strip().casefold()
        if normalized:
            known = {task_type for task_type, _keywords in TASK_TYPE_KEYWORDS}
            known.add("general_lowcode_task")
            # Add score-based types that don't appear in TASK_TYPE_KEYWORDS
            known.update({"grouping", "merge_dedup", "string_split", "boolean_comparison"})
            if normalized in known:
                return normalized
        if existing_code and task_type_hint == "code_extension":
            return "code_extension"
        return task_type_hint

    def _normalize_inputs(
        self,
        task: TaskEnvelope,
        draft: ContractBuilderDraft,
        inventory: list[RuntimePathDescriptor],
        task_type: str,
        task_text: str,
    ) -> list[ContractInput]:
        inventory_by_path = {item.path: item for item in inventory}
        selected_descriptors = self._select_candidate_inputs(task_text, task_type, inventory)
        results: list[ContractInput] = []
        seen_paths: set[str] = set()

        runtime_payload = task.context.runtime_payload or {}

        for item in draft.inputs:
            descriptor = None
            if item.path and item.path in inventory_by_path and not self._is_vague(item.path):
                descriptor = inventory_by_path[item.path]
            elif item.name:
                descriptor = self._match_descriptor_by_name(item.name, inventory)
            if descriptor is None and selected_descriptors:
                descriptor = selected_descriptors[0]
            if descriptor is not None and descriptor.path not in seen_paths:
                results.append(
                    ContractInput(
                        name=self._normalize_name(item.name) or descriptor.name,
                        path=descriptor.path,
                        source=descriptor.source,
                        type=self._normalize_type_name(item.type) or descriptor.type_name,
                        required=item.required,
                        sample_value=self._extract_sample_value(descriptor.path, runtime_payload),
                    )
                )
                seen_paths.add(descriptor.path)
            elif descriptor is None and item.path and not self._is_vague(item.path) and item.path not in seen_paths:
                # No inventory match — no runtime context provided. Build input directly from draft.
                results.append(
                    ContractInput(
                        name=self._normalize_name(item.name) or item.path.split(".")[-1],
                        path=item.path,
                        source=item.source or "runtime",
                        type=self._normalize_type_name(item.type) or "unknown",
                        required=item.required,
                        sample_value=None,
                    )
                )
                seen_paths.add(item.path)

        for descriptor in selected_descriptors:
            if descriptor.path in seen_paths:
                continue
            results.append(
                ContractInput(
                    name=descriptor.name,
                    path=descriptor.path,
                    source=descriptor.source,
                    type=descriptor.type_name,
                    required=True,
                    sample_value=self._extract_sample_value(descriptor.path, runtime_payload),
                )
            )
            seen_paths.add(descriptor.path)

        if not results:
            # Completely context-free task (no runtime_payload, no matching descriptors).
            # Insert a minimal placeholder so Contract.inputs validation passes.
            results.append(
                ContractInput(
                    name="vars",
                    path="wf.vars",
                    source="runtime",
                    type="object",
                    required=False,
                    sample_value=None,
                )
            )

        return results

    def _normalize_outputs(
        self,
        task: TaskEnvelope,
        draft: ContractBuilderDraft,
        inputs: list[ContractInput],
        lowcode_spec: LowcodeBindingSpec,
        task_type: str,
        task_text: str,
    ) -> list[ContractOutput]:
        draft_output = draft.outputs[0] if draft.outputs else DraftOutput()
        output_format = "json_lua_binding" if task.mode == TaskMode.LOWCODE_BINDING else (draft_output.format or "json")

        if task_type == "code_extension" and task.context.existing_code:
            existing_keys = self._existing_code_output_keys(task)
            inferred_new_key = self._infer_extension_output_key(task_text, existing_keys)
            output_names = list(existing_keys)
            if inferred_new_key and inferred_new_key not in output_names:
                output_names.append(inferred_new_key)
            if not output_names:
                output_names = [
                    self._normalize_name(draft_output.name)
                    or lowcode_spec.json_key
                    or self._infer_output_key(task_text, inputs, task_type)
                ]
            return [
                ContractOutput(
                    name=name,
                    format=output_format,
                    value_type=self._infer_output_value_type_for_name(task_text, inputs, task_type, name),
                )
                for name in output_names
            ]

        output_name = self._normalize_name(draft_output.name) or lowcode_spec.json_key or self._infer_output_key(
            task_text,
            inputs,
            task_type,
        )
        value_type = self._normalize_type_name(draft_output.value_type) or self._infer_output_value_type_for_name(
            task_text,
            inputs,
            task_type,
            output_name,
        )
        return [ContractOutput(name=output_name, format=output_format, value_type=value_type)]

    def _resolve_lowcode_spec(
        self,
        task: TaskEnvelope,
        draft: ContractBuilderDraft,
        inputs: list[ContractInput],
        task_type: str,
        task_text: str,
    ) -> LowcodeBindingSpec:
        if task.mode != TaskMode.LOWCODE_BINDING:
            return LowcodeBindingSpec()

        spec = draft.lowcode_binding or LowcodeBindingSpec()
        json_key = self._normalize_name(spec.json_key) or self._infer_existing_code_output_key(task) or self._infer_output_key(
            task_text,
            inputs,
            task_type,
        )
        helper_requirements = self._infer_helper_requirements(spec.helper_requirements, inputs, task_type)
        lua_shape = spec.lua_shape or self._infer_lua_shape(task_type, helper_requirements, task.context.existing_code)
        return LowcodeBindingSpec(
            json_key=json_key,
            lua_shape=lua_shape,
            helper_requirements=helper_requirements,
        )

    def _normalize_constraints(
        self,
        task: TaskEnvelope,
        raw_constraints: list[str],
        task_type: str,
        inputs: list[ContractInput],
        lowcode_spec: LowcodeBindingSpec,
        outputs: list[ContractOutput],
        selection_fields: list[str],
        task_text: str,
    ) -> list[str]:
        constraints = [self._slugify_constraint(item) for item in raw_constraints if item.strip()]
        constraints.append(f"task_type:{task_type}")
        if selection_fields:
            constraints.append("selection_fields:" + "|".join(selection_fields))
            constraints.append("projection_mode:allowlist")
        if task_type == "time_conversion":
            target_format = self._detect_time_target_format(task_text)
            time_formats = self._infer_time_source_constraints(task, inputs)
            if target_format:
                constraints.append(f"time_target_format:{target_format}")
            if time_formats["source_format"]:
                constraints.append(f"time_source_format:{time_formats['source_format']}")
            if time_formats["secondary_source_format"]:
                constraints.append(f"time_secondary_source_format:{time_formats['secondary_source_format']}")
            if time_formats["composition"]:
                constraints.append(f"time_composition:{time_formats['composition']}")
        if task_type == "filtering":
            filter_fields = self._infer_filter_fields(task_text, task, inputs)
            if filter_fields:
                constraints.append("filter_field:" + "|".join(filter_fields))
        if task_type == "aggregation":
            # Try to infer the field being aggregated from task text + sample data
            for input_item in inputs:
                if input_item.sample_value is not None and isinstance(input_item.sample_value, list):
                    for item in input_item.sample_value:
                        if isinstance(item, dict):
                            for key in item:
                                if key.casefold() in task_text.casefold() and key.casefold() not in {"id", "name"}:
                                    constraints.append(f"aggregation_field:{key}")
                                    break
                            break
        if task_type == "grouping":
            group_field = self._infer_group_field(task_text, inputs)
            if group_field:
                constraints.append(f"group_field:{group_field}")
        if task_type == "merge_dedup":
            dedup_field = self._infer_dedup_field(task_text, inputs)
            if dedup_field:
                constraints.append(f"dedup_field:{dedup_field}")
            priority_source = self._infer_merge_priority(task_text, inputs)
            if priority_source:
                constraints.append(f"merge_priority:{priority_source}")
        if task_type == "string_split":
            constraints.append("split_operation:true")
        if task_type == "boolean_comparison":
            constraints.append("return_type:boolean")
        if task_type == "structure_transformation":
            normalize_field = self._infer_normalize_field(task_text, task, inputs)
            if normalize_field:
                constraints.append(f"normalize_field:{normalize_field}")
                constraints.append(f"normalization_rule:ensure_array_at_path:{normalize_field}")
            constraints.append("mutation_mode:return_transformed_copy")
            constraints.append(f"output_shape:{outputs[0].value_type}")
        if task_type == "code_extension":
            constraints.append("extension_source:existing_code")
            constraints.append("preserve_existing_interface:true")
            constraints.append(f"extension_mode:{self._infer_code_extension_mode(task_text, task)}")
            existing_keys = self._existing_code_output_keys(task)
            if existing_keys:
                constraints.append("existing_binding_keys:" + "|".join(existing_keys))
        if task.mode == TaskMode.LOWCODE_BINDING:
            constraints.extend(LOWCODE_BASE_CONSTRAINTS)
            constraints.append(f"json_output_key:{outputs[0].name}")
            constraints.append(f"lua_shape:{lowcode_spec.lua_shape}")
            if lowcode_spec.helper_requirements:
                constraints.append(
                    "lua_helpers:" + "|".join(lowcode_spec.helper_requirements)
                )
            else:
                constraints.append("lua_helpers:none")
            if task.context.existing_code:
                constraints.append("preserve_existing_code_structure")

        unique: list[str] = []
        seen: set[str] = set()
        for constraint in constraints:
            if not constraint or constraint in seen:
                continue
            seen.add(constraint)
            unique.append(constraint)
        return unique

    def _normalize_edge_cases(
        self,
        raw_edge_cases: list[str],
        inputs: list[ContractInput],
    ) -> list[str]:
        edge_cases = self._normalize_text_list(raw_edge_cases)
        for item in inputs:
            if item.type.startswith("array<"):
                edge_cases.append(f"Пустой массив по пути {item.path}")
            edge_cases.append(f"Поле {item.path} отсутствует")
            edge_cases.append(f"Значение по пути {item.path} не соответствует типу {item.type}")
        return self._dedupe(edge_cases)

    def _normalize_acceptance_criteria(self, raw_criteria: list[str]) -> list[str]:
        criteria = self._normalize_text_list(raw_criteria)
        return self._dedupe(criteria + BASE_ACCEPTANCE_CRITERIA)

    def _normalize_expected_behavior(
        self,
        raw_expected_behavior: list[str],
        inputs: list[ContractInput],
        outputs: list[ContractOutput],
        task_type: str,
        selection_fields: list[str],
    ) -> list[str]:
        behavior = self._normalize_text_list(raw_expected_behavior)
        synthesized = False
        if not behavior:
            synthesized = True
            for item in inputs:
                behavior.append(f"Считать {item.name} из {item.path}")
        if task_type == "field_projection" and selection_fields:
            specific_line = self._behavior_line_for_task_type(task_type, outputs[0].name, selection_fields)
            if not any(
                all(field.casefold() in line.casefold() for field in selection_fields)
                for line in behavior
            ):
                behavior.append(specific_line)
        elif task_type == "code_extension" and len(outputs) > 1:
            output_names = ", ".join(item.name for item in outputs)
            if not any(all(name.casefold() in line.casefold() for name in [item.name for item in outputs]) for line in behavior):
                behavior.append(
                    f"Сохранить существующие binding keys и вернуть расширенный binding map с ключами {output_names}"
                )
        elif synthesized:
            behavior.append(self._behavior_line_for_task_type(task_type, outputs[0].name, selection_fields))
        return self._dedupe(behavior)

    def _normalize_goal(
        self,
        raw_goal: str | None,
        inputs: list[ContractInput],
        outputs: list[ContractOutput],
        task_type: str,
        user_prompt: str,
        selection_fields: list[str],
    ) -> str:
        raw_goal_is_precise = raw_goal is not None and not self._is_vague(raw_goal)
        if task_type == "field_projection" and selection_fields:
            required_tokens = {field.casefold() for field in selection_fields}
            raw_goal_lc = (raw_goal or "").casefold()
            if raw_goal_is_precise and required_tokens.issubset(set(self._tokenize(raw_goal_lc))):
                return raw_goal.strip()
        elif raw_goal_is_precise:
            return raw_goal.strip()
        if task_type == "code_extension" and len(outputs) > 1:
            output_names = ", ".join(item.name for item in outputs)
            return f"Доработать existing_code, сохранив существующие bindings и добавив {output_names}"
        if inputs:
            return self._goal_for_task_type(task_type, outputs[0].name, inputs[0].path, selection_fields)
        return user_prompt.strip()

    def _append_missing_information_for_unresolved_context(
        self,
        task: TaskEnvelope,
        inputs: list[ContractInput],
        inventory: list[RuntimePathDescriptor],
        task_text: str,
        task_type: str,
        missing_information: list[str],
        clarification_questions: list[str],
    ) -> None:
        # Improvement: if inventory is mostly empty, don't nag about exact paths.
        is_mostly_empty_inventory = len([i for i in inventory if i.path != "context.files"]) == 0
        if not inputs and not is_mostly_empty_inventory:
            missing_information.append("Не удалось определить точный источник входных данных.")
            clarification_questions.append("Укажи точный путь к входным данным в runtime payload или коде.")
        if task_type == "code_extension" and not task.context.existing_code:
            missing_information.append("Отсутствует existing_code для задачи на дополнение кода.")
            clarification_questions.append("Пришли existing_code, который нужно дополнить или исправить.")
        # Only ask for clarification if the target format is truly absent from the prompt
        # Check both our detector AND raw pattern matching for explicit format descriptions
        if task_type == "time_conversion" and not self._detect_time_target_format(task_text):
            # Double-check: is there any explicit format description like "DD.MM.YYYY -> YYYY-MM-DD"?
            has_explicit_format = bool(re.search(
                r"(?:в\s+формат|to\s+format|->|→|==>)\s*\S+",
                task_text, re.IGNORECASE
            ))
            if not has_explicit_format:
                missing_information.append("Не указан целевой формат времени.")
                clarification_questions.append("В какой формат нужно конвертировать время: ISO 8601, unix timestamp или другой?")

    def _heuristic_draft(
        self,
        task: TaskEnvelope,
        inventory: list[RuntimePathDescriptor],
        task_text: str,
        task_type: str,
    ) -> ContractBuilderDraft:
        inputs = self._select_candidate_inputs(task_text, task_type, inventory)
        normalized_inputs = [
            ContractInput(name=item.name, path=item.path, source=item.source, type=item.type_name, required=True)
            for item in inputs
        ]
        output_key = self._infer_existing_code_output_key(task) or self._infer_output_key(task_text, normalized_inputs, task_type)
        helper_requirements = self._infer_helper_requirements([], [
            ContractInput(name=item.name, path=item.path, source=item.source, type=item.type_name, required=True)
            for item in inputs
        ], task_type)
        lua_shape = self._infer_lua_shape(task_type, helper_requirements, task.context.existing_code)
        draft_inputs = [
            DraftInput(
                name=item.name,
                path=item.path,
                source=item.source,
                type=item.type_name,
                required=item.required,
            )
            for item in inputs
        ]
        return ContractBuilderDraft(
            task_type=task_type,
            goal=self._goal_for_task_type(task_type, output_key, inputs[0].path if inputs else "context"),
            expected_behavior=[
                *(f"Считать {item.name} из {item.path}" for item in inputs),
                self._behavior_line_for_task_type(task_type, output_key),
            ],
            inputs=draft_inputs,
            outputs=[
                DraftOutput(
                    name=name,
                    format="json_lua_binding" if task.mode == TaskMode.LOWCODE_BINDING else "json",
                    value_type=self._infer_output_value_type_for_name(task_text, normalized_inputs, task_type, name),
                )
                for name in (
                    self._heuristic_output_names(task, task_text, normalized_inputs, task_type)
                )
            ],
            constraints=[],
            edge_cases=[],
            acceptance_criteria=[],
            missing_information=[],
            clarification_questions=[],
            lowcode_binding=LowcodeBindingSpec(
                json_key=output_key,
                lua_shape=lua_shape,
                helper_requirements=helper_requirements,
            ),
        )

    def _build_inventory(self, task: TaskEnvelope) -> list[RuntimePathDescriptor]:
        descriptors: list[RuntimePathDescriptor] = []
        runtime_payload = task.context.runtime_payload or {}
        self._collect_descriptors(runtime_payload, descriptors)
        if task.context.existing_code:
            descriptors.append(
                RuntimePathDescriptor(
                    path="context.existing_code",
                    source="context",
                    type_name="string",
                    name="existingCode",
                    tokens={"context", "existing", "code", "existingcode"},
                )
            )
        if task.context.files:
            descriptors.append(
                RuntimePathDescriptor(
                    path="context.files",
                    source="context",
                    type_name="array<object>",
                    name="files",
                    tokens={"context", "files", "file"},
                )
            )
        return descriptors

    def _extract_sample_value(self, path: str, runtime_payload: dict) -> Any:
        """Extract actual value from runtime_payload by dot-separated path, truncating large lists."""
        if not path or not runtime_payload:
            return None
        parts = path.split(".")
        node: Any = runtime_payload
        for part in parts:
            if not isinstance(node, dict) or part not in node:
                return None
            node = node[part]
        # Truncate large arrays so they don't bloat the contract
        if isinstance(node, list) and len(node) > 3:
            node = node[:3]
        return node

    def _infer_filter_fields(self, task_text: str, task: TaskEnvelope, inputs: list[ContractInput]) -> list[str]:
        """Extract filter field names mentioned in the task text or inferable from sample data."""
        fields: list[str] = []
        # Try to extract field names mentioned after "Discount", "Markdown", etc. via sample_value
        for input_item in inputs:
            if input_item.sample_value is not None and isinstance(input_item.sample_value, list):
                for item in input_item.sample_value:
                    if isinstance(item, dict):
                        for key in item:
                            key_lower = key.casefold()
                            if key_lower in task_text.casefold():
                                if key not in fields:
                                    fields.append(key)
                        break
        # Fallback: scan task_text for identifiers that look like field names
        if not fields:
            for match in IDENTIFIER_RE.findall(task_text):
                if match[0].isupper() and len(match) > 2 and match not in fields:
                    # Likely a field name like "Discount", "Markdown", "CALL"
                    # Verify it appears in sample data keys if available
                    for input_item in inputs:
                        if input_item.sample_value is not None and isinstance(input_item.sample_value, list):
                            for item in input_item.sample_value:
                                if isinstance(item, dict) and match in item:
                                    fields.append(match)
                                    break
        return fields

    def _infer_group_field(self, task_text: str, inputs: list[ContractInput]) -> str | None:
        """Infer the field to group by from task text and sample data."""
        prompt_lc = task_text.casefold()
        # Look for "по полю <field>" pattern
        m = re.search(r"по\s+полю\s+([A-Za-z_][A-Za-z0-9_]*)", task_text, re.IGNORECASE)
        if m:
            return m.group(1)
        # Look for "group by <field>" pattern
        m = re.search(r"group\s+by\s+([A-Za-z_][A-Za-z0-9_]*)", task_text, re.IGNORECASE)
        if m:
            return m.group(1)
        # Fallback: find sample data keys mentioned in task
        for input_item in inputs:
            if input_item.sample_value is not None and isinstance(input_item.sample_value, list):
                for item in input_item.sample_value:
                    if isinstance(item, dict):
                        for key in item:
                            if key.casefold() in prompt_lc and key.casefold() not in {"id", "name", "amount"}:
                                return key
                        break
        return None

    def _infer_dedup_field(self, task_text: str, inputs: list[ContractInput]) -> str | None:
        """Infer the deduplication key field."""
        m = re.search(r"по\s+полю\s+([A-Za-z_][A-Za-z0-9_]*)", task_text, re.IGNORECASE)
        if m:
            return m.group(1)
        m = re.search(r"дубликат\w*\s+по\s+([A-Za-z_][A-Za-z0-9_]*)", task_text, re.IGNORECASE)
        if m:
            return m.group(1)
        return None

    def _infer_merge_priority(self, task_text: str, inputs: list[ContractInput]) -> str | None:
        """Infer which source takes priority when merging."""
        prompt_lc = task_text.casefold()
        for input_item in inputs:
            name_lc = input_item.name.casefold()
            if name_lc in prompt_lc:
                # Check if this input is mentioned as the priority
                idx = prompt_lc.find(name_lc)
                after = prompt_lc[idx:]
                if "оставь" in after or "приоритет" in after or "prefer" in after:
                    return input_item.name
        # Check for pattern "оставь элемент из <name>"
        m = re.search(r"оставь\s+элемент\s+из\s+(\S+)", task_text, re.IGNORECASE)
        if m:
            ref = m.group(1).rstrip(".")
            for input_item in inputs:
                if ref.casefold() in input_item.path.casefold() or ref.casefold() in input_item.name.casefold():
                    return input_item.name
        return inputs[0].name if inputs else None

    def _collect_descriptors(
        self,
        value: Any,
        descriptors: list[RuntimePathDescriptor],
        path: str = "",
    ) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                child_path = f"{path}.{key}" if path else key
                descriptors.append(
                    RuntimePathDescriptor(
                        path=child_path,
                        source=child_path.rsplit(".", 1)[0] if "." in child_path else child_path,
                        type_name=self._infer_type_name(item),
                        name=self._path_name(child_path),
                        tokens=self._descriptor_tokens(child_path, item),
                    )
                )
                if isinstance(item, dict):
                    self._collect_descriptors(item, descriptors, child_path)

    def _descriptor_tokens(self, path: str, value: Any) -> set[str]:
        tokens = set(self._tokenize(path))
        if isinstance(value, list) and value:
            tokens.update(self._collect_sample_tokens(value[0]))
        if isinstance(value, dict):
            tokens.update(self._collect_sample_tokens(value))
        return tokens

    def _collect_sample_tokens(self, value: Any) -> set[str]:
        tokens: set[str] = set()
        if isinstance(value, dict):
            for key, item in value.items():
                tokens.update(self._tokenize(key))
                if isinstance(item, dict):
                    tokens.update(self._collect_sample_tokens(item))
        return tokens

    def _classify_task_type(
        self,
        task_text: str,
        existing_code: str | None,
        inventory: list[RuntimePathDescriptor],
    ) -> str:
        prompt = task_text.casefold()

        # Hard rule: code_extension requires existing_code
        if existing_code and any(keyword in prompt for keyword in TASK_TYPE_KEYWORDS[0][1]):
            return "code_extension"

        # Hard rule: field_projection via structural analysis
        if self._looks_like_field_projection_request(task_text, inventory):
            return "field_projection"

        # Score-based classification: collect scores for each task type
        scores: dict[str, int] = {}
        for task_type, keyword, score, negative_ctx in _CLASSIFICATION_RULES:
            if keyword in prompt:
                # If a negative context regex matches, this rule is suppressed
                if negative_ctx is not None and negative_ctx.search(task_text):
                    continue
                scores[task_type] = max(scores.get(task_type, 0), score)

        if scores:
            best_type = max(scores, key=lambda k: scores[k])
            best_score = scores[best_type]
            if best_score >= 5:
                return best_type

        # Fallback to stateful_update only if inventory hints at it AND prompt has state keywords
        state_keywords = ("state", "counter", "increment", "увелич", "обнови", "обновляй", "состояни")
        if any(item.path.startswith("wf.state") for item in inventory) and any(kw in prompt for kw in state_keywords):
            return "stateful_update"

        return "general_lowcode_task"

    def _task_type_from_constraints(self, constraints: list[str]) -> str | None:
        for constraint in constraints:
            if constraint.startswith("task_type:"):
                return constraint.split(":", 1)[1]
        return None

    def _select_candidate_inputs(
        self,
        task_text: str,
        task_type: str,
        inventory: list[RuntimePathDescriptor],
    ) -> list[RuntimePathDescriptor]:
        prompt_tokens = set(self._tokenize(task_text))
        candidates: list[tuple[int, RuntimePathDescriptor]] = []

        for descriptor in inventory:
            overlap = prompt_tokens & descriptor.tokens
            score = len(overlap)
            if descriptor.path == "context.existing_code" and task_type == "code_extension":
                score += 50
            if descriptor.type_name.startswith("array<") and any(token in prompt_tokens for token in {"массив", "список", "array", "list"}):
                score += 4
            if task_type == "time_conversion" and any(token in descriptor.tokens for token in {"time", "timestamp", "date", "created", "createdat"}):
                score += 4
            if task_type == "stateful_update" and descriptor.path.startswith("wf.state"):
                score += 6
            if task_type == "field_projection" and descriptor.type_name in {"object", "array<object>"}:
                score += 7
            if task_type in {"extraction_value", "time_conversion", "aggregation", "stateful_update", "string_split"} and descriptor.type_name in {
                "string",
                "number",
                "boolean",
            }:
                score += 3
            if task_type == "boolean_comparison" and descriptor.type_name in {"number", "boolean", "string"}:
                score += 5
            if task_type in {"grouping", "merge_dedup"} and descriptor.type_name.startswith("array<"):
                score += 5
            if descriptor.path.startswith("context.files"):
                score -= 3
            if score > 0:
                candidates.append((score * 100 + descriptor.path.count(".") * 2, descriptor))

        if not candidates:
            non_context = [item for item in inventory if not item.path.startswith("context.")]
            if len(non_context) == 1:
                return [non_context[0]]
            if task_type == "code_extension":
                existing = next((item for item in inventory if item.path == "context.existing_code"), None)
                return [existing] if existing else []
            return []

        candidates.sort(key=lambda item: item[0], reverse=True)
        if task_type == "time_conversion":
            return self._select_time_conversion_inputs(task_text, [descriptor for _, descriptor in candidates])
        selected: list[RuntimePathDescriptor] = []
        seen_paths: set[str] = set()
        for _, descriptor in candidates:
            if descriptor.path in seen_paths:
                continue
            selected.append(descriptor)
            seen_paths.add(descriptor.path)
            if task_type in {"extraction_value", "code_extension", "stateful_update", "field_projection", "string_split"}:
                break
            if task_type in {"boolean_comparison", "merge_dedup"} and len(selected) >= 2:
                break
            if len(selected) >= 3:
                break
        return selected

    def _match_descriptor_by_name(
        self,
        name: str,
        inventory: list[RuntimePathDescriptor],
    ) -> RuntimePathDescriptor | None:
        if self._is_vague(name):
            return None
        name_tokens = set(self._tokenize(name))
        matches = []
        for descriptor in inventory:
            overlap = len(name_tokens & descriptor.tokens)
            if overlap:
                matches.append((overlap * 100 - descriptor.path.count("."), descriptor))
        if not matches:
            return None
        matches.sort(key=lambda item: item[0], reverse=True)
        return matches[0][1]

    def _infer_output_key(
        self,
        prompt: str,
        inputs: list[ContractInput],
        task_type: str,
    ) -> str:
        prompt_lc = prompt.casefold()
        base_name = inputs[0].name if inputs else "result"
        base_pascal = self._to_pascal_case(base_name)

        if "последн" in prompt_lc or "last" in prompt_lc:
            return f"last{base_pascal[:-1] if base_pascal.endswith('s') else base_pascal}" or "lastValue"
        if "перв" in prompt_lc or "first" in prompt_lc:
            return f"first{base_pascal[:-1] if base_pascal.endswith('s') else base_pascal}" or "firstValue"
        if task_type == "filtering":
            if "active" in prompt_lc or "актив" in prompt_lc:
                return f"active{base_pascal}"
            return f"filtered{base_pascal}"
        if task_type == "field_projection":
            return base_name[:1].lower() + base_pascal[1:] if base_pascal else "projectedResult"
        if task_type == "structure_transformation":
            if "домен" in prompt_lc or "domain" in prompt_lc:
                singular = base_pascal[:-1] if base_pascal.endswith("s") else base_pascal
                return f"{singular[:1].lower() + singular[1:]}Domains"
            return f"transformed{base_pascal}"
        if task_type == "time_conversion":
            target = self._detect_time_target_format(prompt)
            if target == "iso":
                return "isoTime"
            if target == "unix":
                return "unixTimestamp"
            return "convertedTime"
        if task_type == "aggregation":
            if "count" in prompt_lc or "колич" in prompt_lc or "подсчёт" in prompt_lc:
                return f"{base_name}Count"
            if "сумм" in prompt_lc or "sum" in prompt_lc or "total" in prompt_lc or "стоимост" in prompt_lc:
                return "totalPrice" if "price" in prompt_lc or "стоимост" in prompt_lc or "цен" in prompt_lc else f"total{base_pascal}"
            return f"aggregated{base_pascal}"
        if task_type == "grouping":
            return f"grouped{base_pascal}"
        if task_type == "merge_dedup":
            return f"merged{base_pascal}"
        if task_type == "string_split":
            return "splitResult"
        if task_type == "boolean_comparison":
            return "comparisonResult"
        if task_type == "stateful_update":
            return f"updated{base_pascal}"
        if task_type == "code_extension":
            return inputs[0].name if inputs else "result"
        camel = base_name[:1].lower() + base_pascal[1:] if base_pascal else "result"
        return camel or "result"

    def _infer_output_value_type(
        self,
        prompt: str,
        inputs: list[ContractInput],
        task_type: str,
    ) -> str:
        output_name = self._infer_output_key(prompt, inputs, task_type)
        return self._infer_output_value_type_for_name(prompt, inputs, task_type, output_name)

    def _infer_output_value_type_for_name(
        self,
        prompt: str,
        inputs: list[ContractInput],
        task_type: str,
        output_name: str,
    ) -> str:
        prompt_lc = prompt.casefold()
        input_type = inputs[0].type if inputs else "string"
        if task_type == "aggregation":
            if "count" in prompt_lc or "колич" in prompt_lc or "подсчёт" in prompt_lc:
                return "number"
            if "сумм" in prompt_lc or "sum" in prompt_lc or "total" in prompt_lc or "стоимост" in prompt_lc:
                return "number"
        if task_type == "boolean_comparison":
            return "boolean"
        if task_type == "string_split":
            return "object"
        if task_type == "merge_dedup":
            return inputs[0].type if inputs else "array<object>"
        if task_type == "grouping":
            return "object"
        if task_type == "time_conversion":
            target = self._detect_time_target_format(prompt)
            return "number" if target == "unix" else "string"
        if task_type == "code_extension":
            output_lc = output_name.casefold()
            if any(token in output_lc for token in ("count", "sum", "num", "square", "squared", "unix", "timestamp")):
                return "number"
            if any(token in output_lc for token in ("iso", "time", "date")):
                return "string"
            return input_type
        if task_type == "filtering":
            return input_type
        if task_type == "field_projection":
            return input_type
        if task_type == "stateful_update":
            return input_type if input_type in {"number", "object"} else "number"
        if task_type == "extraction_value" and input_type.startswith("array<") and input_type.endswith(">"):
            return input_type[6:-1]
        return input_type

    def _infer_helper_requirements(
        self,
        raw_helpers: list[str],
        inputs: list[ContractInput],
        task_type: str,
    ) -> list[str]:
        helpers = [item.strip() for item in raw_helpers if item.strip()]
        if helpers:
            return self._dedupe(helpers)
        array_inputs = any(item.type.startswith("array<") for item in inputs)
        if task_type in {"filtering", "structure_transformation", "field_projection"} and array_inputs:
            return ["_utils.array.new"]
        return []

    def _infer_lua_shape(
        self,
        task_type: str,
        helper_requirements: list[str],
        existing_code: str | None,
    ) -> Literal["return_expression", "statement_block"]:
        if existing_code:
            parsed_shape = self._infer_existing_code_shape(existing_code)
            if parsed_shape is not None:
                return parsed_shape
        if task_type in {"stateful_update", "code_extension"} or helper_requirements:
            return "statement_block"
        return "return_expression"

    def _infer_existing_code_output_key(self, task: TaskEnvelope) -> str | None:
        keys = self._existing_code_output_keys(task)
        if len(keys) == 1:
            return keys[0]
        return None

    def _existing_code_output_keys(self, task: TaskEnvelope) -> list[str]:
        existing_code = task.context.existing_code
        if not existing_code:
            return []
        try:
            payload = json.loads(existing_code)
        except json.JSONDecodeError:
            return []
        if isinstance(payload, dict) and payload:
            return [self._normalize_name(str(key)) or str(key) for key in payload.keys()]
        return []

    def _infer_existing_code_shape(
        self,
        existing_code: str,
    ) -> Literal["return_expression", "statement_block"] | None:
        try:
            payload = json.loads(existing_code)
            if not isinstance(payload, dict) or not payload:
                return None
            first_value = next(iter(payload.values()))
        except json.JSONDecodeError:
            # Normalized code
            first_value = existing_code

        if not isinstance(first_value, str):
            return None
        
        inner = first_value.strip()
        if inner.startswith("lua{") and inner.endswith("}lua"):
            inner = inner[4:-4].strip()
        
        if not inner:
            return None
            
        if inner.startswith("return "):
            return "return_expression"
        
        # Heuristic: if it has multiple lines or starts with Lua keywords, it's a statement_block
        lines = [l.strip() for l in inner.splitlines() if l.strip()]
        if not lines:
            return "return_expression"
            
        if len(lines) > 1:
            return "statement_block"
            
        first = lines[0]
        keywords = {"local", "if", "for", "while", "repeat", "function", "do"}
        if any(first.startswith(kw + " ") or first == kw for kw in keywords):
            return "statement_block"
            
        if "=" in first and not first.startswith("return "):
            return "statement_block"
            
        return "return_expression"

    def _resolve_contract_version(self, job_id: UUID | str | None) -> int:
        if self._artifact_store is None or job_id is None:
            return 1
        history = self._artifact_store.list_job_artifacts(job_id, artifact_type=self._config.artifact_type)
        if not history:
            return 1
        return history[-1].version + 1

    def _infer_type_name(self, value: Any) -> str:
        if value is None:
            return "null"
        if isinstance(value, bool):
            return "boolean"
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return "number"
        if isinstance(value, str):
            return "string"
        if isinstance(value, list):
            if not value:
                return "array<unknown>"
            return f"array<{self._infer_type_name(value[0])}>"
        if isinstance(value, dict):
            return "object"
        return "unknown"

    def _path_name(self, path: str) -> str:
        alias = self._path_alias(path)
        return alias or "value"

    def _normalize_name(self, value: str | None) -> str | None:
        if value is None:
            return None
        compact = value.strip()
        if not compact or self._is_vague(compact):
            return None
        return self._to_camel_case(compact)

    def _path_alias(self, path: str) -> str | None:
        parts = [part for part in path.split(".") if part]
        if not parts:
            return None

        structural = {"wf", "vars", "state", "initvariables", "context"}
        meaningful_parts = [part for part in parts if part.casefold() not in structural]
        if not meaningful_parts:
            meaningful_parts = parts[-2:] if len(parts) >= 2 else parts

        leaf = meaningful_parts[-1]
        normalized_leaf = self._normalize_name(leaf)
        if normalized_leaf is not None:
            return normalized_leaf

        for ancestor in reversed(meaningful_parts[:-1]):
            normalized_ancestor = self._normalize_name(ancestor)
            if normalized_ancestor is not None:
                leaf_pascal = self._to_pascal_case(leaf)
                return f"{normalized_ancestor}{leaf_pascal}" if leaf_pascal else normalized_ancestor

        fallback_parts = meaningful_parts[-2:] if len(meaningful_parts) >= 2 else meaningful_parts
        fallback = self._to_camel_case(" ".join(fallback_parts))
        return fallback or None

    def _heuristic_output_names(
        self,
        task: TaskEnvelope,
        task_text: str,
        inputs: list[ContractInput],
        task_type: str,
    ) -> list[str]:
        if task_type != "code_extension":
            return [self._infer_existing_code_output_key(task) or self._infer_output_key(task_text, inputs, task_type)]
        existing_keys = self._existing_code_output_keys(task)
        inferred_new_key = self._infer_extension_output_key(task_text, existing_keys)
        result = list(existing_keys)
        if inferred_new_key and inferred_new_key not in result:
            result.append(inferred_new_key)
        if not result:
            result.append(self._infer_output_key(task_text, inputs, task_type))
        return result

    def _infer_extension_output_key(self, task_text: str, existing_keys: list[str]) -> str | None:
        prompt_lc = task_text.casefold()
        if not any(marker in prompt_lc for marker in ("добав", "допол", "extend", "add", "augment")):
            return None
        existing_lookup = {key.casefold() for key in existing_keys}
        semantic_key = self._semantic_extension_output_key(task_text)
        if semantic_key is not None and semantic_key.casefold() not in existing_lookup:
            return semantic_key
        for candidate in self._extract_prompt_identifiers(task_text):
            normalized = self._normalize_name(candidate)
            if normalized is None or normalized.casefold() in existing_lookup:
                continue
            return normalized
        return None

    def _infer_time_source_constraints(
        self,
        task: TaskEnvelope,
        inputs: list[ContractInput],
    ) -> dict[str, str | None]:
        if len(inputs) >= 2:
            inferred = [self._infer_time_source_format(task, item.path) for item in inputs[:2]]
            if "date_yyyymmdd" in inferred and "time_hhmmss" in inferred:
                return {
                    "source_format": "date_plus_time_parts",
                    "secondary_source_format": "time_hhmmss" if inferred[0] == "date_yyyymmdd" else "date_yyyymmdd",
                    "composition": "compose_from_parts",
                }
        primary_format = self._infer_time_source_format(task, inputs[0].path) if inputs else None
        return {
            "source_format": primary_format,
            "secondary_source_format": None,
            "composition": "single_input" if primary_format else None,
        }

    def _infer_time_source_format(self, task: TaskEnvelope, path: str) -> str | None:
        sample = self._get_path(task.context.runtime_payload or {}, path)
        if isinstance(sample, (int, float)):
            return "epoch_seconds"
        if isinstance(sample, str):
            if re.fullmatch(r"\d{8}", sample):
                return "date_yyyymmdd"
            if re.fullmatch(r"\d{6}", sample):
                return "time_hhmmss"
            if re.match(r"^\d{4}-\d{2}-\d{2}T", sample):
                return "iso8601"
        tokens = set(self._tokenize(path))
        if {"datum", "date"} & tokens:
            return "date_yyyymmdd"
        if {"time"} & tokens:
            return "time_hhmmss"
        if {"timestamp", "unix"} & tokens:
            return "epoch_seconds"
        return None

    def _time_conversion_selection_is_complete(self, selected: list[RuntimePathDescriptor]) -> bool:
        if not selected:
            return False
        if len(selected) == 1:
            return False
        token_sets = [descriptor.tokens for descriptor in selected]
        return any({"date", "datum"} & tokens for tokens in token_sets) and any({"time"} & tokens for tokens in token_sets)

    def _infer_normalize_field(
        self,
        task_text: str,
        task: TaskEnvelope,
        inputs: list[ContractInput],
    ) -> str | None:
        prompt_identifiers = self._extract_prompt_identifiers(task_text)
        prompt_tokens = set(self._tokenize(task_text))
        nested_candidate_values: list[str] = []
        object_candidate_values: list[str] = []
        runtime_payload = task.context.runtime_payload or {}
        for input_item in inputs:
            sample = self._get_path(runtime_payload, input_item.path)
            if isinstance(sample, list) and sample and isinstance(sample[0], dict):
                nested_candidate_values.extend(str(key) for key in sample[0].keys())
            elif isinstance(sample, dict):
                object_candidate_values.extend(str(key) for key in sample.keys())
        nested_match = self._match_prompt_field_candidate(prompt_identifiers, prompt_tokens, nested_candidate_values)
        if nested_match is not None:
            return nested_match
        object_match = self._match_prompt_field_candidate(prompt_identifiers, prompt_tokens, object_candidate_values)
        if object_match is not None:
            return object_match
        nested_lookup = {value.casefold(): value for value in nested_candidate_values}
        if "items" in nested_lookup:
            return nested_lookup["items"]
        object_lookup = {value.casefold(): value for value in object_candidate_values}
        if "items" in object_lookup:
            return object_lookup["items"]
        return None

    def _infer_code_extension_mode(self, task_text: str, task: TaskEnvelope) -> str:
        existing_keys = self._existing_code_output_keys(task)
        new_key = self._infer_extension_output_key(task_text, existing_keys)
        if new_key is not None:
            return "add_derived_binding"
        if any(marker in task_text.casefold() for marker in ("исправ", "patch", "fix")):
            return "patch_binding"
        return "augment_bindings"

    def _normalize_type_name(self, value: str | None) -> str | None:
        if value is None:
            return None
        compact = value.strip()
        if not compact or self._is_vague(compact):
            return None
        compact = compact.replace(" ", "")
        return compact.lower()

    def _normalize_text_list(self, values: list[str]) -> list[str]:
        return [item.strip() for item in values if item and item.strip() and not self._is_vague(item)]

    def _dedupe(self, values: list[str]) -> list[str]:
        result: list[str] = []
        seen: set[str] = set()
        for item in values:
            if item in seen:
                continue
            seen.add(item)
            result.append(item)
        return result

    def _tokenize(self, text: str) -> list[str]:
        normalized = CAMEL_SPLIT_RE.sub(" ", text.replace("_", " ").replace("-", " ").replace(".", " "))
        tokens = [token.casefold() for token in TOKEN_RE.findall(normalized)]
        expanded: list[str] = []
        for token in tokens:
            expanded.append(token)
            if token.endswith("s") and len(token) > 3:
                expanded.append(token[:-1])
            if token.endswith("es") and len(token) > 4:
                expanded.append(token[:-2])
        return expanded

    def _name_tokens(self, text: str) -> list[str]:
        normalized = CAMEL_SPLIT_RE.sub(" ", text.replace("_", " ").replace("-", " ").replace(".", " "))
        return [token.casefold() for token in TOKEN_RE.findall(normalized)]

    def _to_pascal_case(self, text: str) -> str:
        tokens = [token for token in self._name_tokens(text) if token]
        if not tokens:
            return "Result"
        return "".join(token[:1].upper() + token[1:] for token in tokens)

    def _to_camel_case(self, text: str) -> str:
        pascal = self._to_pascal_case(text)
        return pascal[:1].lower() + pascal[1:] if pascal else "result"

    def _is_vague(self, value: str) -> bool:
        tokens = set(self._tokenize(value))
        return bool(tokens) and tokens.issubset(VAGUE_TERMS)

    def _apply_regeneration_guidance(
        self,
        contract: Contract,
        task_text: str,
        task_type: str,
        regeneration_brief: RegenerationBrief,
    ) -> Contract:
        reason_codes = set(regeneration_brief.reason_codes)
        inputs = list(contract.inputs)
        outputs = list(contract.outputs)

        if "vague_input_name" in reason_codes:
            inputs = [
                item.model_copy(update={"name": self._path_alias(item.path) or item.name})
                for item in inputs
            ]

        if "vague_output_name" in reason_codes:
            inferred_output = self._infer_output_key(task_text, inputs, task_type)
            outputs = [outputs[0].model_copy(update={"name": inferred_output})]
            constraints = [
                item
                for item in contract.constraints
                if not item.startswith("json_output_key:")
            ] + [f"json_output_key:{inferred_output}"]
        else:
            constraints = list(contract.constraints)

        return contract.model_copy(
            update={
                "inputs": inputs,
                "outputs": outputs,
                "constraints": self._dedupe(constraints),
            }
        )

    def _slugify_constraint(self, value: str) -> str:
        text = value.strip()
        if ":" in text:
            left, right = text.split(":", 1)
            return f"{self._slugify_constraint(left)}:{right.strip()}"
        return re.sub(r"[^a-z0-9_]+", "_", text.casefold().replace(" ", "_")).strip("_")

    def _goal_for_task_type(
        self,
        task_type: str,
        output_key: str,
        primary_path: str,
        selection_fields: list[str] | None = None,
    ) -> str:
        if task_type == "field_projection" and selection_fields:
            return (
                f"Очистить структуру из {primary_path}, сохранив только поля "
                f"{', '.join(selection_fields)}, и вернуть {output_key}"
            )
        templates = {
            "extraction_value": f"Получить {output_key} из {primary_path}",
            "filtering": f"Отфильтровать данные из {primary_path} и вернуть {output_key}",
            "structure_transformation": f"Преобразовать данные из {primary_path} и вернуть {output_key}",
            "time_conversion": f"Сконвертировать значение из {primary_path} и вернуть {output_key}",
            "code_extension": "Доработать existing_code без изменения контракта выхода",
            "stateful_update": f"Обновить state по данным из {primary_path} и вернуть {output_key}",
            "aggregation": f"Вычислить агрегат по данным из {primary_path} и вернуть {output_key}",
            "general_lowcode_task": f"Обработать данные из {primary_path} и вернуть {output_key}",
        }
        return templates.get(task_type, f"Сформировать {output_key} из {primary_path}")

    def _behavior_line_for_task_type(
        self,
        task_type: str,
        output_key: str,
        selection_fields: list[str] | None = None,
    ) -> str:
        if task_type == "field_projection" and selection_fields:
            return (
                f"Вернуть результат в ключе {output_key}, сохранив в каждом объекте только поля "
                f"{', '.join(selection_fields)}"
            )
        templates = {
            "extraction_value": f"Вернуть вычисленное значение в ключе {output_key}",
            "filtering": f"Вернуть отфильтрованный результат в ключе {output_key}",
            "structure_transformation": f"Вернуть преобразованный результат в ключе {output_key}",
            "time_conversion": f"Вернуть сконвертированное время в ключе {output_key}",
            "code_extension": f"Сохранить совместимость по выходному ключу {output_key}",
            "stateful_update": f"Вернуть обновленное состояние в ключе {output_key}",
            "aggregation": f"Вернуть агрегированное значение в ключе {output_key}",
        }
        return templates.get(task_type, f"Вернуть результат в ключе {output_key}")

    def _detect_time_target_format(self, prompt: str) -> str | None:
        prompt_lc = prompt.casefold()
        if "iso" in prompt_lc:
            return "iso"
        if "unix" in prompt_lc or "timestamp" in prompt_lc or "таймстамп" in prompt_lc:
            return "unix"
        # Detect explicit date format patterns in the prompt
        # "в формат YYYY-MM-DD" or "формат YYYY-MM-DD"
        if re.search(r"yyyy[.\-/]mm[.\-/]dd", prompt_lc):
            return "date_yyyy_mm_dd"
        if re.search(r"dd[.\-/]mm[.\-/]yyyy", prompt_lc):
            return "date_dd_mm_yyyy"
        if re.search(r"mm[.\-/]dd[.\-/]yyyy", prompt_lc):
            return "date_mm_dd_yyyy"
        # Detect "в формат" + some description
        m = re.search(r"в\s+формат[еу]?\s+(\S+)", prompt_lc)
        if m:
            fmt = m.group(1)
            if any(c in fmt for c in {"y", "m", "d", "h"}):
                return f"custom:{fmt}"
            return f"custom:{fmt}"
        return None

    def _looks_like_field_projection_request(
        self,
        task_text: str,
        inventory: list[RuntimePathDescriptor],
    ) -> bool:
        prompt_lc = task_text.casefold()
        if not any(marker in prompt_lc for marker in FIELD_PROJECTION_MARKERS):
            return False
        if not self._has_field_selection_marker(task_text):
            return False
        if not any(item.type_name in {"object", "array<object>"} for item in inventory):
            return False
        return len(self._extract_prompt_identifiers(task_text)) >= 2

    def _extract_selection_fields(
        self,
        task: TaskEnvelope,
        task_text: str,
        inputs: list[ContractInput],
        inventory: list[RuntimePathDescriptor],
        task_type: str,
    ) -> list[str]:
        if task_type != "field_projection":
            return []
        available_keys = self._available_object_keys(task, inputs, inventory)
        prompt_fields = self._extract_prompt_identifiers(task_text)
        if not available_keys:
            return prompt_fields
        key_lookup = {key.casefold(): key for key in available_keys}
        result: list[str] = []
        seen: set[str] = set()
        for field in prompt_fields:
            actual = key_lookup.get(field.casefold())
            if actual is None or actual in seen:
                continue
            seen.add(actual)
            result.append(actual)
        return result

    def _extract_prompt_identifiers(self, task_text: str) -> list[str]:
        segments = [match.group(1) for match in FIELD_LIST_CONTEXT_RE.finditer(task_text)]
        if not segments:
            segments = [task_text]
        result: list[str] = []
        seen: set[str] = set()
        for segment in segments:
            for candidate in IDENTIFIER_RE.findall(segment):
                lowered = candidate.casefold()
                if lowered in VAGUE_TERMS or len(candidate) <= 1:
                    continue
                if lowered in {"wf", "vars", "state", "initvariables", "context"}:
                    continue
                if candidate in seen:
                    continue
                seen.add(candidate)
                result.append(candidate)
        return result

    def _select_time_conversion_inputs(
        self,
        task_text: str,
        candidates: list[RuntimePathDescriptor],
    ) -> list[RuntimePathDescriptor]:
        if not candidates:
            return []
        if self._prefers_composed_time_inputs(task_text, candidates):
            pair = self._best_time_part_pair(candidates)
            if pair is not None:
                return list(pair)
        return [candidates[0]]

    def _prefers_composed_time_inputs(
        self,
        task_text: str,
        candidates: list[RuntimePathDescriptor],
    ) -> bool:
        prompt_lc = task_text.casefold()
        explicit_parts = "yyyymmdd" in prompt_lc and "hhmmss" in prompt_lc
        mentions_date_and_time = (
            any(marker in prompt_lc for marker in ("date", "datum", "дата", "дат"))
            and any(marker in prompt_lc for marker in ("time", "время", "врем"))
        )
        if not explicit_parts and not mentions_date_and_time:
            return False
        return self._best_time_part_pair(candidates) is not None

    def _best_time_part_pair(
        self,
        candidates: list[RuntimePathDescriptor],
    ) -> tuple[RuntimePathDescriptor, RuntimePathDescriptor] | None:
        indexed = list(enumerate(candidates))
        date_candidates = [(index, descriptor) for index, descriptor in indexed if self._looks_like_date_part(descriptor)]
        time_candidates = [(index, descriptor) for index, descriptor in indexed if self._looks_like_time_part(descriptor)]
        if not date_candidates or not time_candidates:
            return None

        best_pair: tuple[int, int, RuntimePathDescriptor, RuntimePathDescriptor] | None = None
        for date_index, date_descriptor in date_candidates:
            for time_index, time_descriptor in time_candidates:
                if date_descriptor.path == time_descriptor.path:
                    continue
                same_parent = int(self._parent_path(date_descriptor.path) == self._parent_path(time_descriptor.path))
                score = same_parent * 1000 - (date_index + time_index)
                if best_pair is None or score > best_pair[0]:
                    best_pair = (score, same_parent, date_descriptor, time_descriptor)
        if best_pair is None:
            return None
        return best_pair[2], best_pair[3]

    def _looks_like_date_part(self, descriptor: RuntimePathDescriptor) -> bool:
        if descriptor.type_name != "string":
            return False
        tokens = descriptor.tokens
        return bool({"date", "datum"} & tokens)

    def _looks_like_time_part(self, descriptor: RuntimePathDescriptor) -> bool:
        if descriptor.type_name != "string":
            return False
        tokens = descriptor.tokens
        return "time" in tokens and "timestamp" not in tokens

    def _parent_path(self, path: str) -> str:
        return path.rsplit(".", 1)[0] if "." in path else path

    def _match_prompt_field_candidate(
        self,
        prompt_identifiers: list[str],
        prompt_tokens: set[str],
        candidate_values: list[str],
    ) -> str | None:
        if not candidate_values:
            return None
        candidate_lookup = {value.casefold(): value for value in candidate_values}
        for identifier in prompt_identifiers:
            actual = candidate_lookup.get(identifier.casefold())
            if actual is not None:
                return actual
        for candidate in candidate_values:
            candidate_tokens = set(self._tokenize(candidate))
            if candidate_tokens and candidate_tokens.issubset(prompt_tokens):
                return candidate
        return None

    def _semantic_extension_output_key(self, task_text: str) -> str | None:
        tokens = self._tokenize(task_text)
        if self._contains_token_stem(tokens, "squar", "квадрат"):
            return "squared"
        if self._contains_token_stem(tokens, "double", "удво"):
            return "doubled"
        if self._contains_token_stem(tokens, "count", "колич"):
            return "count"
        if self._contains_token_stem(tokens, "unix", "timestamp", "таймстамп"):
            return "unixTimestamp"
        if self._contains_token_stem(tokens, "iso", "8601"):
            return "isoTime"
        if self._contains_token_stem(tokens, "domain", "домен"):
            return "domain"
        return None

    def _contains_token_stem(self, tokens: list[str], *stems: str) -> bool:
        return any(any(token.startswith(stem) for stem in stems) for token in tokens)

    def _available_object_keys(
        self,
        task: TaskEnvelope,
        inputs: list[ContractInput],
        inventory: list[RuntimePathDescriptor],
    ) -> list[str]:
        runtime_payload = task.context.runtime_payload or {}
        candidate_paths = [item.path for item in inputs]
        if not candidate_paths:
            candidate_paths = [item.path for item in inventory if item.type_name in {"object", "array<object>"}]
        for path in candidate_paths:
            value = self._get_path(runtime_payload, path)
            if isinstance(value, list) and value and isinstance(value[0], dict):
                return [str(key) for key in value[0].keys()]
            if isinstance(value, dict):
                return [str(key) for key in value.keys()]
        return []

    def _get_path(self, payload: dict[str, Any], path: str) -> Any:
        current: Any = payload
        for part in path.split("."):
            if not isinstance(current, dict) or part not in current:
                return None
            current = current[part]
        return current

    def _task_text(self, task: TaskEnvelope) -> str:
        answered_lines = [
            f"{item.question} Ответ: {item.answer}"
            for item in task.context.clarification_history
            if item.answer
        ]
        if not answered_lines:
            return task.user_prompt
        return task.user_prompt + "\n" + "\n".join(answered_lines)

    def _has_field_selection_marker(self, task_text: str) -> bool:
        return FIELD_SELECTION_RE.search(task_text) is not None


__all__ = [
    "ContractBuilder",
    "ContractBuilderConfig",
    "ContractBuilderDraft",
    "DraftInput",
    "DraftOutput",
    "LowcodeBindingSpec",
]
