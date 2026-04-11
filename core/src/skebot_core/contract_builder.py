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

TASK_TYPE_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    (
        "code_extension",
        ("дополни", "добавь", "исправь", "patch", "modify", "extend", "existing code", "код"),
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
    default_temperature: float = 0.0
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
        job_id: UUID | str | None = None,
    ) -> Contract:
        inventory = self._build_inventory(task)
        task_text = self._task_text(task)
        task_type = self._classify_task_type(task_text, task.context.existing_code, inventory)
        prompt = self._build_prompt(task, inventory, task_type)

        try:
            draft = self._llm_adapter.generate_json(
                prompt,
                ContractBuilderDraft,
                GenerationSettings(
                    prompt_template_id=self._config.prompt_template_id,
                    temperature=self._config.default_temperature,
                    json_retries=self._config.default_json_retries,
                ),
            )
        except LLMAdapterError as exc:
            logger.warning("contract_builder_fallback task_id=%s error=%s", task.task_id, exc)
            draft = self._heuristic_draft(task, inventory, task_text, task_type)

        contract = self._normalize_contract(task, draft, inventory, task_text, task_type, job_id)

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
    ) -> str:
        return build_contract_builder_prompt(
            task=task,
            task_type=task_type,
            runtime_inventory_lines=[
                f"- {descriptor.path} :: {descriptor.type_name}"
                for descriptor in inventory
                if descriptor.path != "context.files"
            ],
        )

    def _normalize_contract(
        self,
        task: TaskEnvelope,
        draft: ContractBuilderDraft,
        inventory: list[RuntimePathDescriptor],
        task_text: str,
        task_type: str,
        job_id: UUID | str | None,
    ) -> Contract:
        version = self._resolve_contract_version(job_id)
        inputs = self._normalize_inputs(task, draft, inventory, task_type, task_text)
        lowcode_spec = self._resolve_lowcode_spec(task, draft, inputs, task_type, task_text)
        outputs = self._normalize_outputs(task, draft, inputs, lowcode_spec, task_type, task_text)

        missing_information = self._normalize_text_list(draft.missing_information)
        clarification_questions = self._normalize_text_list(draft.clarification_questions)
        self._append_missing_information_for_unresolved_context(
            task,
            inputs,
            task_text,
            task_type,
            missing_information,
            clarification_questions,
        )

        incomplete_task = bool(missing_information or clarification_questions)
        if incomplete_task and not clarification_questions:
            clarification_questions.append("Уточни недостающие данные, чтобы можно было построить точный контракт.")

        constraints = self._normalize_constraints(task, draft.constraints, task_type, lowcode_spec, outputs)
        edge_cases = self._normalize_edge_cases(draft.edge_cases, inputs)
        acceptance_criteria = self._normalize_acceptance_criteria(draft.acceptance_criteria)
        expected_behavior = self._normalize_expected_behavior(draft.expected_behavior, inputs, outputs, task_type)
        goal = self._normalize_goal(draft.goal, inputs, outputs, task_type, task_text)

        return Contract(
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

        for item in draft.inputs:
            descriptor = None
            if item.path and item.path in inventory_by_path and not self._is_vague(item.path):
                descriptor = inventory_by_path[item.path]
            elif item.name:
                descriptor = self._match_descriptor_by_name(item.name, inventory)
            if descriptor is None and selected_descriptors:
                descriptor = selected_descriptors[0]
            if descriptor is None or descriptor.path in seen_paths:
                continue
            results.append(
                ContractInput(
                    name=self._normalize_name(item.name) or descriptor.name,
                    path=descriptor.path,
                    source=descriptor.source,
                    type=self._normalize_type_name(item.type) or descriptor.type_name,
                    required=item.required,
                )
            )
            seen_paths.add(descriptor.path)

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
                )
            )
            seen_paths.add(descriptor.path)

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
        output_name = self._normalize_name(draft_output.name) or lowcode_spec.json_key or self._infer_output_key(
            task_text,
            inputs,
            task_type,
        )
        value_type = self._normalize_type_name(draft_output.value_type) or self._infer_output_value_type(
            task_text,
            inputs,
            task_type,
        )
        output_format = "json_lua_binding" if task.mode == TaskMode.LOWCODE_BINDING else (draft_output.format or "json")
        return [
            ContractOutput(
                name=output_name,
                format=output_format,
                value_type=value_type,
            )
        ]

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
        lowcode_spec: LowcodeBindingSpec,
        outputs: list[ContractOutput],
    ) -> list[str]:
        constraints = [self._slugify_constraint(item) for item in raw_constraints if item.strip()]
        constraints.append(f"task_type:{task_type}")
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
    ) -> list[str]:
        behavior = self._normalize_text_list(raw_expected_behavior)
        if not behavior:
            for item in inputs:
                behavior.append(f"Считать {item.name} из {item.path}")
            behavior.append(self._behavior_line_for_task_type(task_type, outputs[0].name))
        return self._dedupe(behavior)

    def _normalize_goal(
        self,
        raw_goal: str | None,
        inputs: list[ContractInput],
        outputs: list[ContractOutput],
        task_type: str,
        user_prompt: str,
    ) -> str:
        if raw_goal and not self._is_vague(raw_goal):
            return raw_goal.strip()
        if inputs:
            return self._goal_for_task_type(task_type, outputs[0].name, inputs[0].path)
        return user_prompt.strip()

    def _append_missing_information_for_unresolved_context(
        self,
        task: TaskEnvelope,
        inputs: list[ContractInput],
        task_text: str,
        task_type: str,
        missing_information: list[str],
        clarification_questions: list[str],
    ) -> None:
        if not inputs:
            missing_information.append("Не удалось определить точный источник входных данных.")
            clarification_questions.append("Укажи точный путь к входным данным в runtime payload или коде.")
        if task_type == "code_extension" and not task.context.existing_code:
            missing_information.append("Отсутствует existing_code для задачи на дополнение кода.")
            clarification_questions.append("Пришли existing_code, который нужно дополнить или исправить.")
        if task_type == "time_conversion" and not self._detect_time_target_format(task_text):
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
        output_key = self._infer_existing_code_output_key(task) or self._infer_output_key(task_text, [
            ContractInput(name=item.name, path=item.path, source=item.source, type=item.type_name, required=True)
            for item in inputs
        ], task_type)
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
                    name=output_key,
                    format="json_lua_binding" if task.mode == TaskMode.LOWCODE_BINDING else "json",
                    value_type=self._infer_output_value_type(
                        task_text,
                        [
                            ContractInput(
                                name=item.name,
                                path=item.path,
                                source=item.source,
                                type=item.type_name,
                                required=True,
                            )
                            for item in inputs
                        ],
                        task_type,
                    ),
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
        if existing_code and any(keyword in prompt for keyword in TASK_TYPE_KEYWORDS[0][1]):
            return "code_extension"
        if any(token in prompt for token in {"сконверт", "конверт", "формат"}) and any(
            {"time", "timestamp", "date", "createdat", "updatedat", "unix", "utc"} & item.tokens
            for item in inventory
        ):
            return "time_conversion"
        for task_type, keywords in TASK_TYPE_KEYWORDS:
            if any(keyword in prompt for keyword in keywords):
                return task_type
        if any(item.path.startswith("wf.state") for item in inventory):
            return "stateful_update"
        return "general_lowcode_task"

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
            if task_type in {"extraction_value", "time_conversion", "aggregation", "stateful_update"} and descriptor.type_name in {
                "string",
                "number",
                "boolean",
            }:
                score += 3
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
        selected: list[RuntimePathDescriptor] = []
        seen_paths: set[str] = set()
        for _, descriptor in candidates:
            if descriptor.path in seen_paths:
                continue
            selected.append(descriptor)
            seen_paths.add(descriptor.path)
            if task_type in {"extraction_value", "time_conversion", "code_extension", "stateful_update"}:
                break
            if len(selected) >= 2:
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
            return f"{base_name}Count" if "count" in prompt_lc or "колич" in prompt_lc else f"aggregated{base_pascal}"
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
        prompt_lc = prompt.casefold()
        input_type = inputs[0].type if inputs else "string"
        if task_type == "aggregation" and ("count" in prompt_lc or "колич" in prompt_lc):
            return "number"
        if task_type == "time_conversion":
            target = self._detect_time_target_format(prompt)
            return "number" if target == "unix" else "string"
        if task_type == "filtering":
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
        if task_type in {"filtering", "structure_transformation"} and array_inputs:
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
        existing_code = task.context.existing_code
        if not existing_code:
            return None
        try:
            payload = json.loads(existing_code)
        except json.JSONDecodeError:
            return None
        if isinstance(payload, dict) and len(payload) == 1:
            key = next(iter(payload))
            return self._normalize_name(key) or None
        return None

    def _infer_existing_code_shape(
        self,
        existing_code: str,
    ) -> Literal["return_expression", "statement_block"] | None:
        try:
            payload = json.loads(existing_code)
        except json.JSONDecodeError:
            return None
        if not isinstance(payload, dict) or not payload:
            return None
        first_value = next(iter(payload.values()))
        if not isinstance(first_value, str):
            return None
        inner = first_value.strip()
        if inner.startswith("lua{return") and inner.endswith("}lua"):
            return "return_expression"
        if inner.startswith("lua{") and inner.endswith("}lua"):
            return "statement_block"
        return None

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
        last = path.split(".")[-1]
        return self._normalize_name(last) or "value"

    def _normalize_name(self, value: str | None) -> str | None:
        if value is None:
            return None
        compact = value.strip()
        if not compact or self._is_vague(compact):
            return None
        return self._to_camel_case(compact)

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

    def _slugify_constraint(self, value: str) -> str:
        text = value.strip()
        if ":" in text:
            left, right = text.split(":", 1)
            return f"{self._slugify_constraint(left)}:{right.strip()}"
        return re.sub(r"[^a-z0-9_]+", "_", text.casefold().replace(" ", "_")).strip("_")

    def _goal_for_task_type(self, task_type: str, output_key: str, primary_path: str) -> str:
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

    def _behavior_line_for_task_type(self, task_type: str, output_key: str) -> str:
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
        return None

    def _task_text(self, task: TaskEnvelope) -> str:
        answered_lines = [
            f"{item.question} Ответ: {item.answer}"
            for item in task.context.clarification_history
            if item.answer
        ]
        if not answered_lines:
            return task.user_prompt
        return task.user_prompt + "\n" + "\n".join(answered_lines)


__all__ = [
    "ContractBuilder",
    "ContractBuilderConfig",
    "ContractBuilderDraft",
    "DraftInput",
    "DraftOutput",
    "LowcodeBindingSpec",
]
