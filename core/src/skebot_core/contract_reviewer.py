"""Reviewer role for validating a Contract against the original TaskEnvelope."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from skebot_core.artifact_store import SQLiteArtifactStore
from skebot_core.iteration_policy import budget_for_level_name
from skebot_core.llm_adapter import GenerationSettings, LLMAdapter, LLMAdapterError
from skebot_core.prompts import build_contract_reviewer_prompt
from skebot_core.schemas import (
    AgentEventStatus,
    ClarificationRequest,
    ComplexityEstimate,
    ComplexityLevel,
    Contract,
    ReviewArtifactType,
    ReviewDecision,
    ReviewDecisionType,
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

CODE_EXTENSION_MARKERS = ("дополни", "добавь", "исправь", "patch", "modify", "extend", "existing code", "код")
TIME_MARKERS = ("timestamp", "unix", "utc", "iso", "date", "time", "createdat", "updatedat", "дата", "время", "таймстамп", "формат", "сконверт", "конверт")
FILTER_MARKERS = ("filter", "active", "оставь", "отфильтр", "только")
TRANSFORM_MARKERS = ("transform", "convert", "map", "преобраз", "сформир", "разверни", "domain", "домен")
STATE_MARKERS = ("state", "counter", "increment", "увелич", "обнови", "состояни")
FIELD_PROJECTION_MARKERS = ("очист", "оставь", "сохрани", "убери", "удали", "keep", "preserve", "remove", "only", "clean")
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


@dataclass(slots=True)
class RuntimePathDescriptor:
    path: str
    type_name: str
    tokens: set[str] = field(default_factory=set)


@dataclass(slots=True)
class ReviewSignals:
    reason_codes: list[str] = field(default_factory=list)
    missing_requirements: list[str] = field(default_factory=list)
    hallucinated_requirements: list[str] = field(default_factory=list)
    weakened_requirements: list[str] = field(default_factory=list)
    clarification_questions: list[str] = field(default_factory=list)
    complexity_score: int = 0
    complexity_notes: list[str] = field(default_factory=list)


class ContractReviewerConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    prompt_template_id: str = "contract-reviewer.v1"
    default_temperature: float = 0.0
    default_json_retries: int = 2
    review_artifact_type: str = "contract_review_decision"
    complexity_artifact_type: str = "complexity_estimate"


class ComplexityEstimateDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    level: Literal["simple", "medium", "hard"] | None = None
    score: int | None = Field(default=None, ge=0, le=100)
    notes: str | None = None


class ContractReviewDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    decision: Literal["approve", "regenerate", "clarify_user"] | None = None
    reason_codes: list[str] = Field(default_factory=list)
    missing_requirements: list[str] = Field(default_factory=list)
    hallucinated_requirements: list[str] = Field(default_factory=list)
    weakened_requirements: list[str] = Field(default_factory=list)
    clarification_questions: list[str] = Field(default_factory=list)
    summary: str | None = None
    complexity: ComplexityEstimateDraft | None = None


class ContractReviewer:
    """Reviews a contract against the original task and estimates complexity."""

    def __init__(
        self,
        llm_adapter: LLMAdapter,
        artifact_store: SQLiteArtifactStore | None = None,
        config: ContractReviewerConfig | None = None,
    ) -> None:
        self._llm_adapter = llm_adapter
        self._artifact_store = artifact_store
        self._config = config or ContractReviewerConfig()

    def review_contract(
        self,
        task: TaskEnvelope,
        contract: Contract,
        *,
        job_id: UUID | str | None = None,
    ) -> tuple[ReviewDecision, ComplexityEstimate]:
        inventory = self._build_inventory(task)
        prompt = self._build_prompt(task, contract, inventory)

        try:
            draft = self._llm_adapter.generate_json(
                prompt,
                ContractReviewDraft,
                GenerationSettings(
                    prompt_template_id=self._config.prompt_template_id,
                    temperature=self._config.default_temperature,
                    json_retries=self._config.default_json_retries,
                ),
            )
        except LLMAdapterError as exc:
            logger.warning("contract_reviewer_fallback task_id=%s error=%s", task.task_id, exc)
            draft = ContractReviewDraft()

        signals = self._collect_review_signals(task, contract, inventory)
        review = self._normalize_review(task, contract, draft, signals)
        complexity = self._normalize_complexity(task, contract, draft.complexity, review, signals)

        if self._artifact_store is not None and job_id is not None:
            task_history = self._artifact_store.list_job_artifacts(job_id, artifact_type="task_envelope")
            if not task_history:
                self._artifact_store.save_artifact(job_id, "task_envelope", task, version=1)

            clarification_request: ClarificationRequest | None = None
            if review.decision == ReviewDecisionType.CLARIFY_USER:
                asked_at = datetime.now(timezone.utc)
                stored_request = self._artifact_store.create_clarification_request(
                    job_id,
                    task_id=task.task_id,
                    contract_version=contract.version,
                    source_stage=WorkflowStage.CONTRACT_REVIEW,
                    questions=review.clarification_questions,
                    asked_by="reviewer",
                    blocking=True,
                    created_at=asked_at,
                )
                clarification_request = ClarificationRequest(
                    clarification_id=stored_request.id,
                    task_id=task.task_id,
                    contract_version=contract.version,
                    source_stage=WorkflowStage.CONTRACT_REVIEW,
                    asked_by="reviewer",
                    asked_at=asked_at,
                    questions=review.clarification_questions,
                    blocking=True,
                )
                self._artifact_store.save_artifact(
                    job_id,
                    "clarification_request",
                    clarification_request,
                )

            self._artifact_store.save_artifact(
                job_id,
                self._config.review_artifact_type,
                review,
                version=contract.version,
            )
            self._artifact_store.save_artifact(
                job_id,
                self._config.complexity_artifact_type,
                complexity,
                version=contract.version,
            )
            stage = WorkflowStage.USER_CLARIFICATION if review.decision == ReviewDecisionType.CLARIFY_USER else WorkflowStage.CONTRACT_REVIEW
            status = (
                AgentEventStatus.WAITING_USER_CLARIFICATION
                if review.decision == ReviewDecisionType.CLARIFY_USER
                else AgentEventStatus.COMPLETED
            )
            self._artifact_store.append_event(
                job_id,
                stage=stage,
                status=status,
                summary=review.summary,
                payload={
                    "review_id": str(review.review_id),
                    "decision": review.decision.value,
                    "complexity_level": complexity.level.value,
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
                current_stage=stage,
                complexity_level=complexity.level,
            )

        return review, complexity

    def _build_prompt(
        self,
        task: TaskEnvelope,
        contract: Contract,
        inventory: list[RuntimePathDescriptor],
    ) -> str:
        return build_contract_reviewer_prompt(
            task=task,
            contract=contract,
            runtime_inventory_lines=[f"- {item.path} :: {item.type_name}" for item in inventory],
        )

    def _normalize_review(
        self,
        task: TaskEnvelope,
        contract: Contract,
        draft: ContractReviewDraft,
        signals: ReviewSignals,
    ) -> ReviewDecision:
        reason_codes = self._dedupe(
            [self._slugify_reason(code) for code in draft.reason_codes if code.strip()]
            + [self._slugify_reason(code) for code in signals.reason_codes]
        )
        missing_requirements = self._dedupe(self._normalize_text_list(draft.missing_requirements) + signals.missing_requirements)
        hallucinated_requirements = self._dedupe(
            self._normalize_text_list(draft.hallucinated_requirements) + signals.hallucinated_requirements
        )
        weakened_requirements = self._dedupe(
            self._normalize_text_list(draft.weakened_requirements) + signals.weakened_requirements
        )
        clarification_questions = self._dedupe(
            self._normalize_text_list(draft.clarification_questions)
            + self._normalize_text_list(contract.clarification_questions)
            + signals.clarification_questions
        )

        decision = self._resolve_decision(
            raw_decision=draft.decision,
            reason_codes=reason_codes,
            missing_requirements=missing_requirements,
            hallucinated_requirements=hallucinated_requirements,
            weakened_requirements=weakened_requirements,
            clarification_questions=clarification_questions,
            contract=contract,
        )

        if decision == ReviewDecisionType.APPROVE:
            reason_codes = []
            missing_requirements = []
            hallucinated_requirements = []
            weakened_requirements = []
            clarification_questions = []

        summary = self._build_review_summary(
            draft.summary,
            decision,
            missing_requirements,
            hallucinated_requirements,
            weakened_requirements,
            clarification_questions,
        )

        return ReviewDecision(
            review_id=uuid4(),
            artifact_type=ReviewArtifactType.CONTRACT,
            artifact_version=contract.version,
            decision=decision,
            reason_codes=reason_codes,
            missing_requirements=missing_requirements,
            hallucinated_requirements=hallucinated_requirements,
            weakened_requirements=weakened_requirements,
            needs_user_clarification=decision == ReviewDecisionType.CLARIFY_USER,
            clarification_questions=clarification_questions,
            summary=summary,
        )

    def _normalize_complexity(
        self,
        task: TaskEnvelope,
        contract: Contract,
        draft: ComplexityEstimateDraft | None,
        review: ReviewDecision,
        signals: ReviewSignals,
    ) -> ComplexityEstimate:
        heuristic_score = signals.complexity_score
        raw_score = draft.score if draft and draft.score is not None else heuristic_score
        score = max(raw_score, heuristic_score)

        heuristic_level = self._level_from_score(score)
        raw_level = ComplexityLevel(draft.level) if draft and draft.level else heuristic_level
        level = self._max_level(raw_level, heuristic_level)
        level = self._max_level(level, self._level_from_score(score))

        notes = self._build_complexity_notes(
            raw_notes=draft.notes if draft else None,
            review=review,
            heuristic_notes=signals.complexity_notes,
        )
        max_total_iterations, max_code_repairs, max_contract_regenerations, max_test_regenerations = self._budgets_for_level(
            level
        )

        return ComplexityEstimate(
            level=level,
            score=score,
            max_total_iterations=max_total_iterations,
            max_code_repairs=max_code_repairs,
            max_contract_regenerations=max_contract_regenerations,
            max_test_regenerations=max_test_regenerations,
            notes=notes,
        )

    def _collect_review_signals(
        self,
        task: TaskEnvelope,
        contract: Contract,
        inventory: list[RuntimePathDescriptor],
    ) -> ReviewSignals:
        signals = ReviewSignals()
        inventory_paths = {item.path for item in inventory}
        contract_text = json.dumps(contract.model_dump(mode="json"), ensure_ascii=False).casefold()
        prompt_lc = self._task_text(task).casefold()
        task_type = self._task_type(contract)

        if contract.task_id != task.task_id:
            signals.hallucinated_requirements.append("Контракт привязан к другому task_id и не соответствует исходной задаче.")
            signals.reason_codes.append("task_id_mismatch")

        for input_item in contract.inputs:
            if self._is_vague(input_item.name):
                signals.weakened_requirements.append(
                    f"Input {input_item.path} использует туманное имя {input_item.name!r}."
                )
                signals.reason_codes.append("vague_input_name")
            if self._is_vague(input_item.path):
                signals.weakened_requirements.append("В контракте указан туманный input.path вместо точного runtime path.")
                signals.reason_codes.append("vague_input_path")
            if input_item.path not in inventory_paths:
                # Improvement: if inventory is practically empty, don't block on paths.
                # User might be defining a contract for a path that they intend to use but haven't provided a sample for.
                is_mostly_empty_inventory = len([i for i in inventory if i.path != "context.files"]) == 0
                if not is_mostly_empty_inventory:
                    signals.hallucinated_requirements.append(
                        f"Путь {input_item.path} отсутствует среди доступных runtime/context paths."
                    )
                    signals.reason_codes.append("unsupported_input_path")
            if input_item.path.startswith("wf.state"):
                signals.complexity_notes.append("Есть stateful update.")
                signals.complexity_score += 10
            if input_item.type.startswith("array<"):
                signals.complexity_notes.append("Есть обработка массива.")
                signals.complexity_score += 8
            if input_item.type == "object" or input_item.type.startswith("array<object>"):
                signals.complexity_notes.append("Есть вложенные object-структуры.")
                signals.complexity_score += 8
            if input_item.path.count(".") >= 3:
                signals.complexity_notes.append("Есть глубокие пути доступа в runtime payload.")
                signals.complexity_score += 4

        for output_item in contract.outputs:
            if self._is_vague(output_item.name):
                signals.weakened_requirements.append(
                    f"Output {output_item.name!r} слишком туманный для следующих ролей."
                )
                signals.reason_codes.append("vague_output_name")
            if self._is_vague(output_item.value_type):
                signals.weakened_requirements.append("В контракте не указан точный value_type результата.")
                signals.reason_codes.append("vague_output_type")

        if task.mode == TaskMode.LOWCODE_BINDING:
            output_name = contract.outputs[0].name
            if contract.outputs[0].format != "json_lua_binding":
                signals.weakened_requirements.append(
                    "Для mode=lowcode_binding output.format должен быть json_lua_binding."
                )
                signals.reason_codes.append("lowcode_output_format_missing")
            if not self._has_constraint(contract, f"json_output_key:{output_name}"):
                signals.weakened_requirements.append(
                    f"В constraints не зафиксирован json_output_key:{output_name}."
                )
                signals.reason_codes.append("missing_json_output_key")
            if not self._has_constraint_prefix(contract, "lua_shape:"):
                signals.weakened_requirements.append(
                    "В constraints не указан lua_shape, поэтому Coder не знает форму Lua-кода."
                )
                signals.reason_codes.append("missing_lua_shape")
            if not self._has_constraint_prefix(contract, "lua_helpers:"):
                signals.weakened_requirements.append(
                    "В constraints не указаны helper requirements, поэтому контракт недостаточен для codegen."
                )
                signals.reason_codes.append("missing_lua_helpers")

        if not contract.constraints:
            signals.weakened_requirements.append(
                "В контракте отсутствуют machine-readable constraints для Coder и Test Planner."
            )
            signals.reason_codes.append("missing_constraints")

        if task_type == "time_conversion":
            if not self._has_constraint_prefix(contract, "time_source_format:"):
                signals.missing_requirements.append(
                    "Для time_conversion в constraints должен быть указан time_source_format."
                )
                signals.reason_codes.append("missing_time_source_format")
            if not self._has_constraint_prefix(contract, "time_target_format:"):
                signals.missing_requirements.append(
                    "Для time_conversion в constraints должен быть указан time_target_format."
                )
                signals.reason_codes.append("missing_time_target_format")
            if len(contract.inputs) > 1 and not self._has_constraint(contract, "time_composition:compose_from_parts"):
                signals.weakened_requirements.append(
                    "Для time_conversion с несколькими inputs должен быть указан time_composition:compose_from_parts."
                )
                signals.reason_codes.append("missing_time_composition")
            if self._requires_composed_time_inputs(task, inventory):
                if len(contract.inputs) < 2:
                    signals.missing_requirements.append(
                        "Для time_conversion из date/time parts в контракте должны быть оба input path."
                    )
                    signals.reason_codes.append("missing_time_part_input")
                if not self._has_constraint(contract, "time_composition:compose_from_parts"):
                    signals.missing_requirements.append(
                        "Для time_conversion из date/time parts в constraints должен быть time_composition:compose_from_parts."
                    )
                    signals.reason_codes.append("missing_time_composition")
                if not self._has_constraint(contract, "time_source_format:date_plus_time_parts"):
                    signals.missing_requirements.append(
                        "Для time_conversion из date/time parts должен быть указан time_source_format:date_plus_time_parts."
                    )
                    signals.reason_codes.append("missing_date_plus_time_source_format")

        if task_type == "structure_transformation":
            if self._looks_like_array_normalization_request(prompt_lc, inventory):
                expected_normalize_field = self._infer_normalize_field(task, contract)
                actual_normalize_field = self._constraint_value(contract, "normalize_field:")
                if not self._has_constraint_prefix(contract, "normalize_field:"):
                    signals.missing_requirements.append(
                        "Для structure_transformation в контракте должен быть зафиксирован normalize_field."
                    )
                    signals.reason_codes.append("missing_normalize_field")
                elif expected_normalize_field and actual_normalize_field and actual_normalize_field.casefold() != expected_normalize_field.casefold():
                    signals.missing_requirements.append(
                        f"В контракте normalize_field должен указывать на {expected_normalize_field!r}, а не на {actual_normalize_field!r}."
                    )
                    signals.reason_codes.append("wrong_normalize_field")
                if not self._has_constraint_prefix(contract, "normalization_rule:"):
                    signals.missing_requirements.append(
                        "Для structure_transformation в контракте должно быть machine-readable правило нормализации."
                    )
                    signals.reason_codes.append("missing_normalization_rule")
                if not self._has_constraint_prefix(contract, "mutation_mode:"):
                    signals.weakened_requirements.append(
                        "Для structure_transformation должен быть указан mutation_mode."
                    )
                    signals.reason_codes.append("missing_mutation_mode")

        if not self._behavior_is_specific(contract):
            signals.weakened_requirements.append(
                "Ожидаемое поведение сформулировано слишком расплывчато и недостаточно для следующих ролей."
            )
            signals.reason_codes.append("underspecified_expected_behavior")

        if self._requires_edge_cases(contract, prompt_lc) and not contract.edge_cases:
            signals.weakened_requirements.append(
                "Для этой задачи в контракте должны быть явно перечислены edge cases."
            )
            signals.reason_codes.append("missing_edge_cases")

        if any(marker in prompt_lc for marker in ("последн", "last")) and not any(
            marker in contract_text for marker in ("последн", "last")
        ):
            signals.missing_requirements.append("Требование вернуть последний элемент потеряно в контракте.")
            signals.reason_codes.append("missing_last_element_requirement")

        if any(marker in prompt_lc for marker in ("перв", "first")) and not any(
            marker in contract_text for marker in ("перв", "first")
        ):
            signals.missing_requirements.append("Требование вернуть первый элемент потеряно в контракте.")
            signals.reason_codes.append("missing_first_element_requirement")

        if any(marker in prompt_lc for marker in FILTER_MARKERS) and not any(
            marker in contract_text for marker in ("filter", "filtered", "active", "актив", "отфильтр")
        ):
            signals.missing_requirements.append("В контракте потеряно требование фильтрации.")
            signals.reason_codes.append("missing_filtering_requirement")

        if self._looks_like_field_projection_request(prompt_lc, inventory):
            prompt_fields = self._extract_prompt_identifiers(task.user_prompt)
            contract_fields = self._selection_fields(contract)
            if not self._has_constraint(contract, "task_type:field_projection"):
                signals.missing_requirements.append(
                    "В контракте потеряно требование структурной очистки с сохранением только выбранных полей."
                )
                signals.reason_codes.append("missing_field_projection_requirement")
            if not contract_fields:
                signals.missing_requirements.append(
                    "В constraints не зафиксирован список полей, которые нужно сохранить в результате."
                )
                signals.reason_codes.append("missing_selection_fields")
            elif any(
                field.casefold() not in {item.casefold() for item in contract_fields}
                for field in prompt_fields
            ):
                signals.weakened_requirements.append(
                    "В контракте не перечислены все поля, которые нужно сохранить при структурной очистке."
                )
                signals.reason_codes.append("incomplete_selection_fields")

        if any(marker in prompt_lc for marker in ("domain", "домен")) and not any(
            marker in contract_text for marker in ("domain", "домен")
        ):
            signals.missing_requirements.append("В контракте потеряно требование извлечь domain.")
            signals.reason_codes.append("missing_domain_requirement")

        if any(marker in prompt_lc for marker in TIME_MARKERS) and not any(
            marker in contract_text for marker in ("time", "date", "timestamp", "iso", "unix", "время", "дата")
        ):
            signals.missing_requirements.append("В контракте потеряно требование преобразования времени.")
            signals.reason_codes.append("missing_time_conversion_requirement")

        if any(marker in prompt_lc for marker in STATE_MARKERS) and not any(
            marker in contract_text for marker in ("state", "counter", "updated", "состояни", "обнов")
        ):
            signals.missing_requirements.append("В контракте потеряно требование stateful update.")
            signals.reason_codes.append("missing_stateful_requirement")

        if any(marker in prompt_lc for marker in CODE_EXTENSION_MARKERS):
            user_said_no_code = any(
                ans.lower() in {"нет", "no", "ничего", "none", "нету", "нет кода"}
                for turn in task.context.clarification_history
                for ans in [turn.answer] if ans
            )
            if not task.context.existing_code and not user_said_no_code:
                signals.clarification_questions.append(
                    "Пришли existing_code, который нужно дополнить или исправить."
                )
                signals.reason_codes.append("missing_existing_code")
            elif not any(item.path == "context.existing_code" for item in contract.inputs):
                signals.missing_requirements.append(
                    "Для задачи на дополнение кода контракт должен ссылаться на context.existing_code."
                )
                signals.reason_codes.append("missing_existing_code_input")
            else:
                existing_keys = self._existing_code_output_keys(task)
                contract_output_names = {item.name for item in contract.outputs}
                inferred_new_key = self._infer_extension_output_key(task.user_prompt, existing_keys)
                if not self._has_constraint(contract, "extension_source:existing_code"):
                    signals.missing_requirements.append(
                        "В code_extension контракте должен быть extension_source:existing_code."
                    )
                    signals.reason_codes.append("missing_extension_source")
                if not self._has_constraint(contract, "preserve_existing_interface:true"):
                    signals.weakened_requirements.append(
                        "В code_extension контракте должен быть preserve_existing_interface:true."
                    )
                    signals.reason_codes.append("missing_preserve_existing_interface")
                if not self._has_constraint_prefix(contract, "extension_mode:"):
                    signals.weakened_requirements.append(
                        "В code_extension контракте должен быть указан extension_mode."
                    )
                    signals.reason_codes.append("missing_extension_mode")
                if existing_keys and not set(existing_keys).issubset(contract_output_names):
                    signals.missing_requirements.append(
                        "В code_extension контракте потеряны существующие output keys из existing_code."
                    )
                    signals.reason_codes.append("missing_existing_output_keys")
                if inferred_new_key is not None and inferred_new_key not in contract_output_names:
                    signals.missing_requirements.append(
                        f"В code_extension контракте отсутствует новый output key {inferred_new_key!r}."
                    )
                    signals.reason_codes.append("missing_extension_output")

        if self._looks_like_ambiguous_time_request(prompt_lc):
            signals.clarification_questions.append(
                "В какой формат нужно конвертировать время: ISO 8601, unix timestamp или другой?"
            )
            signals.reason_codes.append("ambiguous_time_target")

        if contract.incomplete_task or contract.missing_information:
            signals.reason_codes.append("task_incomplete")
            if not contract.clarification_questions and contract.missing_information:
                signals.clarification_questions.append(
                    "Уточни недостающие данные, чтобы можно было утвердить контракт."
                )

        findings_count = (
            len(signals.missing_requirements)
            + len(signals.hallucinated_requirements)
            + len(signals.weakened_requirements)
        )
        if findings_count:
            signals.complexity_score += min(18, findings_count * 3)
            signals.complexity_notes.append("Есть несоответствия контракта исходной задаче.")
        if signals.clarification_questions:
            signals.complexity_score += 10
            signals.complexity_notes.append("Без ответа пользователя процесс не может продолжаться линейно.")

        signals.complexity_score = min(100, max(12, signals.complexity_score + self._base_complexity_delta(task, contract)))
        signals.complexity_notes.extend(self._complexity_notes_from_prompt(task, contract, prompt_lc))
        signals.complexity_notes = self._dedupe(signals.complexity_notes)
        return signals

    def _build_inventory(self, task: TaskEnvelope) -> list[RuntimePathDescriptor]:
        descriptors: list[RuntimePathDescriptor] = []
        runtime_payload = task.context.runtime_payload or {}
        self._collect_descriptors(runtime_payload, descriptors)
        if task.context.existing_code:
            descriptors.append(
                RuntimePathDescriptor(
                    path="context.existing_code",
                    type_name="string",
                    tokens={"context", "existing", "code", "existingcode"},
                )
            )
        if task.context.files:
            descriptors.append(
                RuntimePathDescriptor(
                    path="context.files",
                    type_name="array<object>",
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
                        type_name=self._infer_type_name(item),
                        tokens=self._descriptor_tokens(child_path, item),
                    )
                )
                if isinstance(item, dict):
                    self._collect_descriptors(item, descriptors, child_path)

    def _collect_sample_tokens(self, value: Any) -> set[str]:
        tokens: set[str] = set()
        if isinstance(value, dict):
            for key, item in value.items():
                tokens.update(self._tokenize(key))
                if isinstance(item, dict):
                    tokens.update(self._collect_sample_tokens(item))
        return tokens

    def _descriptor_tokens(self, path: str, value: Any) -> set[str]:
        tokens = set(self._tokenize(path))
        if isinstance(value, list) and value:
            tokens.update(self._collect_sample_tokens(value[0]))
        if isinstance(value, dict):
            tokens.update(self._collect_sample_tokens(value))
        return tokens

    def _build_review_summary(
        self,
        raw_summary: str | None,
        decision: ReviewDecisionType,
        missing_requirements: list[str],
        hallucinated_requirements: list[str],
        weakened_requirements: list[str],
        clarification_questions: list[str],
    ) -> str:
        if raw_summary and not self._is_vague(raw_summary):
            return raw_summary.strip()
        if decision == ReviewDecisionType.APPROVE:
            return "Контракт покрывает задачу и достаточен для кодогенерации и тест-плана"
        if decision == ReviewDecisionType.CLARIFY_USER:
            return (
                "Перед следующими ролями нужно уточнение пользователя: "
                f"{clarification_questions[0]}"
            )
        issues = missing_requirements + hallucinated_requirements + weakened_requirements
        return (
            "Контракт нужно перегенерировать: "
            + (issues[0] if issues else "найдены несоответствия исходной задаче")
        )

    def _build_complexity_notes(
        self,
        *,
        raw_notes: str | None,
        review: ReviewDecision,
        heuristic_notes: list[str],
    ) -> str:
        parts: list[str] = []
        if raw_notes and not self._is_vague(raw_notes):
            parts.append(raw_notes.strip())
        parts.extend(note for note in heuristic_notes if note.strip())
        if review.decision == ReviewDecisionType.CLARIFY_USER:
            parts.append("Нужны уточнения пользователя перед следующим этапом.")
        elif review.decision == ReviewDecisionType.REGENERATE:
            parts.append("Контракт потребует как минимум одну дополнительную итерацию.")
        deduped = self._dedupe(parts)
        return " ".join(deduped) if deduped else "Оценка основана на структуре входных данных и проверке контракта."

    def _resolve_decision(
        self,
        *,
        raw_decision: str | None,
        reason_codes: list[str],
        missing_requirements: list[str],
        hallucinated_requirements: list[str],
        weakened_requirements: list[str],
        clarification_questions: list[str],
        contract: Contract,
    ) -> ReviewDecisionType:
        if raw_decision == ReviewDecisionType.CLARIFY_USER.value and clarification_questions:
            return ReviewDecisionType.CLARIFY_USER
        if clarification_questions or contract.incomplete_task or contract.missing_information:
            return ReviewDecisionType.CLARIFY_USER
        
        # We only REGENERATE if the LLM explicitly said so OR we have a critical blocker.
        # Otherwise, we prefer to proceed to coding.
        critical_codes = {
            "missing_selection_fields",
            "wrong_normalize_field",
            "missing_time_part_input"
        }
        has_critical = any(code in critical_codes for code in reason_codes)
        
        if raw_decision == ReviewDecisionType.REGENERATE.value or has_critical:
            return ReviewDecisionType.REGENERATE
            
        return ReviewDecisionType.APPROVE

    def _budgets_for_level(self, level: ComplexityLevel) -> tuple[int, int, int, int]:
        budget = budget_for_level_name(level.value)
        return (
            budget.max_total_iterations,
            budget.max_code_repairs,
            budget.max_contract_regenerations,
            budget.max_test_regenerations,
        )

    def _base_complexity_delta(self, task: TaskEnvelope, contract: Contract) -> int:
        prompt_lc = task.user_prompt.casefold()
        score = 0
        if len(contract.inputs) > 1:
            score += 8
        if task.context.existing_code:
            score += 8
        if any(marker in prompt_lc for marker in FILTER_MARKERS + TRANSFORM_MARKERS):
            score += 8
        if any(marker in prompt_lc for marker in TIME_MARKERS):
            score += 6
        if any(marker in prompt_lc for marker in STATE_MARKERS):
            score += 10
        score += min(10, len(contract.edge_cases) * 2)
        if contract.incomplete_task:
            score += 12
        return score

    def _complexity_notes_from_prompt(
        self,
        task: TaskEnvelope,
        contract: Contract,
        prompt_lc: str,
    ) -> list[str]:
        notes: list[str] = []
        if any(marker in prompt_lc for marker in FILTER_MARKERS):
            notes.append("Есть логика фильтрации.")
        if any(marker in prompt_lc for marker in TRANSFORM_MARKERS):
            notes.append("Есть структурная трансформация данных.")
        if any(marker in prompt_lc for marker in TIME_MARKERS):
            notes.append("Есть конвертация времени или формата даты.")
        if any(marker in prompt_lc for marker in CODE_EXTENSION_MARKERS) and task.context.existing_code:
            notes.append("Нужно сохранить совместимость с existing_code.")
        if len(contract.inputs) > 1:
            notes.append("Есть несколько входных источников.")
        if contract.edge_cases:
            notes.append("Есть обязательные edge cases, которые должны пройти через тест-план.")
        return notes

    def _level_from_score(self, score: int) -> ComplexityLevel:
        if score <= 25:
            return ComplexityLevel.SIMPLE
        if score <= 65:
            return ComplexityLevel.MEDIUM
        return ComplexityLevel.HARD

    def _max_level(self, left: ComplexityLevel, right: ComplexityLevel) -> ComplexityLevel:
        order = {
            ComplexityLevel.SIMPLE: 0,
            ComplexityLevel.MEDIUM: 1,
            ComplexityLevel.HARD: 2,
        }
        return left if order[left] >= order[right] else right

    def _behavior_is_specific(self, contract: Contract) -> bool:
        input_paths = [item.path.casefold() for item in contract.inputs]
        output_names = [item.name.casefold() for item in contract.outputs]
        has_specific_reference = False
        for line in contract.expected_behavior:
            if self._is_vague(line):
                return False
            lowered = line.casefold()
            if any(path in lowered for path in input_paths) or any(name in lowered for name in output_names):
                has_specific_reference = True
        return has_specific_reference

    def _requires_edge_cases(self, contract: Contract, prompt_lc: str) -> bool:
        # Require edge cases only for complex tasks that actually need them
        is_complex_type = any(
            input_item.type.startswith("array<object>") 
            or input_item.type == "object" 
            for input_item in contract.inputs
        )
        is_complex_task = any(
            marker in prompt_lc 
            for marker in TIME_MARKERS + FILTER_MARKERS + STATE_MARKERS + TRANSFORM_MARKERS
        )
        return is_complex_type or is_complex_task

    def _looks_like_ambiguous_time_request(self, prompt_lc: str) -> bool:
        if not any(marker in prompt_lc for marker in TIME_MARKERS):
            return False
        return "iso" not in prompt_lc and "unix" not in prompt_lc and "timestamp" not in prompt_lc and "8601" not in prompt_lc

    def _looks_like_field_projection_request(
        self,
        prompt_lc: str,
        inventory: list[RuntimePathDescriptor],
    ) -> bool:
        if not any(marker in prompt_lc for marker in FIELD_PROJECTION_MARKERS):
            return False
        if FIELD_SELECTION_RE.search(prompt_lc) is None:
            return False
        if not any(item.type_name in {"object", "array<object>"} for item in inventory):
            return False
        return len(self._extract_prompt_identifiers(prompt_lc)) >= 2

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

    def _selection_fields(self, contract: Contract) -> list[str]:
        for constraint in contract.constraints:
            if constraint.startswith("selection_fields:"):
                return [item for item in constraint.split(":", 1)[1].split("|") if item]
        return []

    def _task_type(self, contract: Contract) -> str:
        for constraint in contract.constraints:
            if constraint.startswith("task_type:"):
                return constraint.split(":", 1)[1]
        return "general_lowcode_task"

    def _has_constraint(self, contract: Contract, expected_value: str) -> bool:
        return expected_value in contract.constraints

    def _has_constraint_prefix(self, contract: Contract, prefix: str) -> bool:
        return any(item.startswith(prefix) for item in contract.constraints)

    def _existing_code_output_keys(self, task: TaskEnvelope) -> list[str]:
        existing_code = task.context.existing_code
        if not existing_code:
            return []
        try:
            payload = json.loads(existing_code)
        except json.JSONDecodeError:
            return []
        if not isinstance(payload, dict):
            return []
        return [str(key) for key in payload.keys()]

    def _infer_extension_output_key(self, task_text: str, existing_keys: list[str]) -> str | None:
        prompt_lc = task_text.casefold()
        if not any(marker in prompt_lc for marker in ("добав", "допол", "extend", "add", "augment")):
            return None
        existing_lookup = {item.casefold() for item in existing_keys}
        semantic_key = self._semantic_extension_output_key(task_text)
        if semantic_key is not None and semantic_key.casefold() not in existing_lookup:
            return semantic_key
        for candidate in self._extract_prompt_identifiers(task_text):
            normalized = self._to_camel_case(candidate)
            if normalized.casefold() in existing_lookup or self._is_vague(candidate):
                continue
            return normalized
        return None

    def _looks_like_array_normalization_request(
        self,
        prompt_lc: str,
        inventory: list[RuntimePathDescriptor],
    ) -> bool:
        if not any(marker in prompt_lc for marker in ("массив", "array", "arrays", "преобраз", "нормализ", "always")):
            return False
        if "items" not in prompt_lc and not any("items" in descriptor.tokens for descriptor in inventory):
            return False
        return any(descriptor.type_name in {"object", "array<object>"} for descriptor in inventory)

    def _requires_composed_time_inputs(
        self,
        task: TaskEnvelope,
        inventory: list[RuntimePathDescriptor],
    ) -> bool:
        prompt_lc = self._task_text(task).casefold()
        explicit_parts = "yyyymmdd" in prompt_lc and "hhmmss" in prompt_lc
        mentions_date_and_time = (
            any(marker in prompt_lc for marker in ("date", "datum", "дата", "дат"))
            and any(marker in prompt_lc for marker in ("time", "время", "врем"))
        )
        if not explicit_parts and not mentions_date_and_time:
            return False
        return self._best_time_part_pair(inventory) is not None

    def _best_time_part_pair(
        self,
        inventory: list[RuntimePathDescriptor],
    ) -> tuple[RuntimePathDescriptor, RuntimePathDescriptor] | None:
        indexed = list(enumerate(inventory))
        date_candidates = [(index, descriptor) for index, descriptor in indexed if self._looks_like_date_part(descriptor)]
        time_candidates = [(index, descriptor) for index, descriptor in indexed if self._looks_like_time_part(descriptor)]
        if not date_candidates or not time_candidates:
            return None

        best_pair: tuple[int, RuntimePathDescriptor, RuntimePathDescriptor] | None = None
        for date_index, date_descriptor in date_candidates:
            for time_index, time_descriptor in time_candidates:
                if date_descriptor.path == time_descriptor.path:
                    continue
                same_parent = int(self._parent_path(date_descriptor.path) == self._parent_path(time_descriptor.path))
                score = same_parent * 1000 - (date_index + time_index)
                if best_pair is None or score > best_pair[0]:
                    best_pair = (score, date_descriptor, time_descriptor)
        if best_pair is None:
            return None
        return best_pair[1], best_pair[2]

    def _looks_like_date_part(self, descriptor: RuntimePathDescriptor) -> bool:
        return descriptor.type_name == "string" and bool({"date", "datum"} & descriptor.tokens)

    def _looks_like_time_part(self, descriptor: RuntimePathDescriptor) -> bool:
        return descriptor.type_name == "string" and "time" in descriptor.tokens and "timestamp" not in descriptor.tokens

    def _parent_path(self, path: str) -> str:
        return path.rsplit(".", 1)[0] if "." in path else path

    def _infer_normalize_field(
        self,
        task: TaskEnvelope,
        contract: Contract,
    ) -> str | None:
        prompt_identifiers = self._extract_prompt_identifiers(task.user_prompt)
        prompt_tokens = set(self._tokenize(task.user_prompt))
        runtime_payload = task.context.runtime_payload or {}
        nested_candidate_values: list[str] = []
        object_candidate_values: list[str] = []
        for input_item in contract.inputs:
            value = self._get_path(runtime_payload, input_item.path)
            if isinstance(value, list) and value and isinstance(value[0], dict):
                nested_candidate_values.extend(str(key) for key in value[0].keys())
            elif isinstance(value, dict):
                object_candidate_values.extend(str(key) for key in value.keys())

        nested_match = self._match_prompt_field_candidate(prompt_identifiers, prompt_tokens, nested_candidate_values)
        if nested_match is not None:
            return nested_match
        object_match = self._match_prompt_field_candidate(prompt_identifiers, prompt_tokens, object_candidate_values)
        if object_match is not None:
            return object_match
        nested_lookup = {value.casefold(): value for value in nested_candidate_values}
        if "items" in nested_lookup:
            return nested_lookup["items"]
        return None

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

    def _constraint_value(self, contract: Contract, prefix: str) -> str | None:
        for constraint in contract.constraints:
            if constraint.startswith(prefix):
                return constraint.split(":", 1)[1]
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

    def _get_path(self, payload: dict[str, Any], path: str) -> Any:
        current: Any = payload
        for part in path.split("."):
            if not isinstance(current, dict) or part not in current:
                return None
            current = current[part]
        return current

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

    def _normalize_text_list(self, values: list[str]) -> list[str]:
        return [item.strip() for item in values if item and item.strip()]

    def _dedupe(self, values: list[str]) -> list[str]:
        result: list[str] = []
        seen: set[str] = set()
        for item in values:
            if item in seen:
                continue
            seen.add(item)
            result.append(item)
        return result

    def _slugify_reason(self, value: str) -> str:
        return re.sub(r"[^a-z0-9_]+", "_", value.casefold().strip()).strip("_")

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

    def _is_vague(self, value: str) -> bool:
        tokens = set(self._tokenize(value))
        return bool(tokens) and tokens.issubset(VAGUE_TERMS)

    def _to_pascal_case(self, text: str) -> str:
        tokens = [token for token in self._tokenize(text) if token]
        if not tokens:
            return "Result"
        return "".join(token[:1].upper() + token[1:] for token in tokens)

    def _to_camel_case(self, text: str) -> str:
        pascal = self._to_pascal_case(text)
        return pascal[:1].lower() + pascal[1:] if pascal else "result"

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
    "ComplexityEstimateDraft",
    "ContractReviewDraft",
    "ContractReviewer",
    "ContractReviewerConfig",
]
