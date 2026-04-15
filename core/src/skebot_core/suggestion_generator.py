"""LLM-backed user suggestion artifacts for /generate responses."""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, PositiveInt

from skebot_core.artifact_store import JobHistory, SQLiteArtifactStore
from skebot_core.llm_adapter import GenerationSettings, LLMAdapter, LLMAdapterError
from skebot_core.prompts import build_user_suggestions_prompt
from skebot_core.schemas import (
    AgentEventStatus,
    CodeCandidate,
    Contract,
    ExecutionResult,
    RepairBrief,
    ReviewDecision,
    RootCause,
    TaskEnvelope,
    UserSuggestionsArtifact,
    UserSuggestionsDraft,
    WorkflowStage,
)


class SuggestionGeneratorConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    artifact_type: str = "user_suggestions"
    source_name: str = "llm"
    fallback_source_name: str = "fallback"
    max_questions: PositiveInt = 3
    max_suggestions: PositiveInt = 5


class SuggestionGenerator:
    """Builds persisted user suggestions after a pipeline run."""

    def __init__(
        self,
        *,
        llm_adapter: LLMAdapter,
        artifact_store: SQLiteArtifactStore,
        config: SuggestionGeneratorConfig | None = None,
    ) -> None:
        self._llm_adapter = llm_adapter
        self._artifact_store = artifact_store
        self._config = config or SuggestionGeneratorConfig()

    def generate_for_job(
        self,
        job_id: UUID | str,
        *,
        status: AgentEventStatus,
        current_stage: WorkflowStage,
        stop_reason: str,
    ) -> UserSuggestionsArtifact:
        history = self._artifact_store.get_job_history(job_id)
        task = self._latest_artifact_model(history, "task_envelope", TaskEnvelope)
        if task is None:
            raise ValueError(f"TaskEnvelope for job {job_id} was not found")

        context_summary = self._build_context_summary(history)
        pipeline_result = {
            "status": status.value,
            "current_stage": current_stage.value,
            "stop_reason": stop_reason,
        }
        source = self._config.source_name

        try:
            draft = self._llm_adapter.generate_json(
                build_user_suggestions_prompt(
                    task=task,
                    pipeline_result=pipeline_result,
                    context_summary=context_summary,
                ),
                UserSuggestionsDraft,
                GenerationSettings(
                    prompt_template_id="user_suggestions",
                    temperature=0.1,
                    num_predict=1024,
                    json_retries=1,
                ),
            )
        except (LLMAdapterError, ValueError):
            draft = self._fallback_draft(history, status=status, current_stage=current_stage, stop_reason=stop_reason)
            source = self._config.fallback_source_name

        draft = self._align_draft_with_job_state(
            history,
            draft,
            status=status,
            current_stage=current_stage,
            stop_reason=stop_reason,
        )

        artifact = UserSuggestionsArtifact(
            suggestion_id=uuid4(),
            version=self._next_version(job_id),
            current_stage=current_stage,
            trigger_status=status,
            trigger_stop_reason=stop_reason,
            source=source,
            summary=draft.summary,
            needs_user_input=draft.needs_user_input,
            questions=draft.questions[: self._config.max_questions],
            suggestions=draft.suggestions[: self._config.max_suggestions],
        )
        self._artifact_store.save_artifact(job_id, self._config.artifact_type, artifact, version=artifact.version)
        return artifact

    @staticmethod
    def flatten(artifact: UserSuggestionsArtifact) -> list[str]:
        items = artifact.questions + artifact.suggestions
        result: list[str] = []
        seen: set[str] = set()
        for item in items:
            normalized = item.strip()
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            result.append(normalized)
        return result

    def _build_context_summary(self, history: JobHistory) -> dict[str, Any]:
        contract = self._latest_artifact_model(history, "contract", Contract)
        contract_review = self._latest_artifact_model(history, "contract_review_decision", ReviewDecision)
        test_review = self._latest_artifact_model(history, "test_plan_review_decision", ReviewDecision)
        repair_brief = self._latest_artifact_model(history, "repair_brief", RepairBrief)
        candidate = self._latest_artifact_model(history, "code_candidate", CodeCandidate)
        latest_execution = self._latest_execution_result(history)

        summary: dict[str, Any] = {
            "job": history.job.model_dump(mode="json"),
            "open_clarifications": self._open_clarification_questions(history),
        }
        if contract is not None:
            summary["contract"] = {
                "goal": contract.goal,
                "expected_behavior": contract.expected_behavior[:4],
                "inputs": [item.model_dump(mode="json") for item in contract.inputs],
                "outputs": [item.model_dump(mode="json") for item in contract.outputs],
                "constraints": contract.constraints,
                "edge_cases": contract.edge_cases[:4],
                "missing_information": contract.missing_information,
                "clarification_questions": contract.clarification_questions,
                "incomplete_task": contract.incomplete_task,
            }
        if contract_review is not None:
            summary["contract_review"] = contract_review.model_dump(mode="json")
        if test_review is not None:
            summary["test_plan_review"] = test_review.model_dump(mode="json")
        if repair_brief is not None:
            summary["repair_brief"] = {
                "root_cause": repair_brief.suspected_root_cause.value,
                "failure_kinds": repair_brief.failure_kinds,
                "affected_case_ids": repair_brief.affected_case_ids,
                "suggested_strategy": repair_brief.suggested_strategy,
                "observed_failures": repair_brief.observed_failures[:4],
                "fix_targets": repair_brief.fix_targets[:4],
                "clarification_questions": repair_brief.clarification_questions,
            }
        if latest_execution is not None:
            summary["execution"] = {
                "status": latest_execution.status.value,
                "tests_passed": latest_execution.tests_passed,
                "tests_failed": latest_execution.tests_failed,
                "runtime_errors": [item.model_dump(mode="json") for item in latest_execution.runtime_errors[:3]],
                "failures": [item.model_dump(mode="json") for item in latest_execution.failures[:3]],
            }
        if candidate is not None:
            summary["code_candidate"] = {
                "output_binding_keys": candidate.interface_summary.output_binding_keys,
                "created_from": candidate.created_from.value,
                "no_repair_applied": candidate.no_repair_applied,
            }
        return summary

    def _fallback_draft(
        self,
        history: JobHistory,
        *,
        status: AgentEventStatus,
        current_stage: WorkflowStage,
        stop_reason: str,
    ) -> UserSuggestionsDraft:
        contract = self._latest_artifact_model(history, "contract", Contract)
        contract_review = self._latest_artifact_model(history, "contract_review_decision", ReviewDecision)
        test_review = self._latest_artifact_model(history, "test_plan_review_decision", ReviewDecision)
        repair_brief = self._latest_artifact_model(history, "repair_brief", RepairBrief)
        latest_execution = self._latest_execution_result(history)

        questions: list[str] = []
        suggestions: list[str] = []

        if contract is not None:
            questions.extend(contract.clarification_questions)
            questions.extend(f"Уточните недостающие данные: {item}" for item in contract.missing_information)
        for review in (contract_review, test_review):
            if review is None:
                continue
            questions.extend(review.clarification_questions)
            suggestions.extend(f"Добавьте в постановку явное требование: {item}" for item in review.missing_requirements)
            suggestions.extend(f"Сделайте формулировку точнее: {item}" for item in review.weakened_requirements)
        if repair_brief is not None:
            if repair_brief.suspected_root_cause == RootCause.TASK:
                questions.extend(repair_brief.clarification_questions)
            elif repair_brief.suspected_root_cause == RootCause.CODE:
                suggestions.extend(f"Уточните ожидаемое поведение: {item}" for item in repair_brief.fix_targets)
            elif repair_brief.suspected_root_cause == RootCause.EXECUTOR:
                suggestions.append("Проверьте доступность runtime и зависимостей executor.")
        if latest_execution is not None and latest_execution.failures:
            first_failure = latest_execution.failures[0]
            suggestions.append(
                f"Зафиксируйте ожидаемый результат для case {first_failure.case_id}: "
                f"expected={first_failure.expected}."
            )
        if status == AgentEventStatus.COMPLETED:
            suggestions.append("Если хотите, можно добавить более строгие edge cases и дополнительные проверки формата.")
            suggestions.append("Если хотите, можно расширить постановку и сгенерировать более устойчивую обработку входных данных.")
        if not questions and not suggestions:
            if current_stage == WorkflowStage.USER_CLARIFICATION or stop_reason == "waiting_user_clarification":
                questions.append("Уточните ожидаемый результат и обработку edge cases, чтобы pipeline мог продолжить работу.")
            else:
                suggestions.append("Если хотите, можно добавить пример входа и ожидаемого результата для более точной генерации.")

        questions = self._dedupe_preserve_order(questions)[: self._config.max_questions]
        suggestions = self._dedupe_preserve_order(suggestions)[: self._config.max_suggestions]
        needs_user_input = bool(
            questions
            and (
                status == AgentEventStatus.WAITING_USER_CLARIFICATION
                or current_stage == WorkflowStage.USER_CLARIFICATION
                or stop_reason == "waiting_user_clarification"
            )
        )
        summary = (
            "Нужны дополнительные уточнения для продолжения генерации."
            if needs_user_input
            else "Можно улучшить постановку или расширить результат дополнительными шагами."
        )
        return UserSuggestionsDraft(
            summary=summary,
            needs_user_input=needs_user_input,
            questions=questions,
            suggestions=suggestions,
        )

    def _next_version(self, job_id: UUID | str) -> int:
        artifacts = self._artifact_store.list_job_artifacts(job_id, artifact_type=self._config.artifact_type)
        return len(artifacts) + 1

    @staticmethod
    def _dedupe_preserve_order(items: list[str]) -> list[str]:
        result: list[str] = []
        seen: set[str] = set()
        for item in items:
            normalized = item.strip()
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            result.append(normalized)
        return result

    @staticmethod
    def _latest_artifact_model(history: JobHistory, artifact_type: str, model_type):
        candidates = [artifact for artifact in history.artifacts if artifact.artifact_type == artifact_type]
        if not candidates:
            return None
        return model_type.model_validate(candidates[-1].payload_json)

    @staticmethod
    def _latest_execution_result(history: JobHistory) -> ExecutionResult | None:
        if not history.execution_runs:
            return None
        return ExecutionResult.model_validate(history.execution_runs[-1].payload_json)

    @staticmethod
    def _open_clarification_questions(history: JobHistory) -> list[str]:
        questions: list[str] = []
        for thread in history.clarifications:
            for entry in thread.entries:
                if entry.answer is None:
                    questions.append(entry.question)
        return questions

    def _align_draft_with_job_state(
        self,
        history: JobHistory,
        draft: UserSuggestionsDraft,
        *,
        status: AgentEventStatus,
        current_stage: WorkflowStage,
        stop_reason: str,
    ) -> UserSuggestionsDraft:
        open_questions = self._dedupe_preserve_order(self._open_clarification_questions(history))
        questions = self._dedupe_preserve_order(draft.questions)
        suggestions = self._dedupe_preserve_order(draft.suggestions)

        if (
            status == AgentEventStatus.WAITING_USER_CLARIFICATION
            or current_stage == WorkflowStage.USER_CLARIFICATION
            or stop_reason == "waiting_user_clarification"
        ):
            effective_questions = open_questions or questions or [
                "Уточните недостающие данные, чтобы pipeline смог продолжить генерацию."
            ]
            return UserSuggestionsDraft(
                summary="Нужны уточнения пользователя для продолжения генерации.",
                needs_user_input=True,
                questions=effective_questions[: self._config.max_questions],
                suggestions=suggestions[: self._config.max_suggestions],
            )

        if status == AgentEventStatus.ABORTED and stop_reason.endswith("_limit_exhausted"):
            loop_name = stop_reason.replace("_limit_exhausted", "")
            suggestions = self._dedupe_preserve_order(
                suggestions
                + [f"Автоматический pipeline исчерпал бюджет цикла {loop_name}. Стоит уточнить постановку или усилить контракт/тесты для этого семейства задач."]
            )
            return UserSuggestionsDraft(
                summary="Автоматический pipeline остановился после исчерпания лимита итераций.",
                needs_user_input=False,
                questions=[],
                suggestions=suggestions[: self._config.max_suggestions],
            )

        if status == AgentEventStatus.COMPLETED:
            return UserSuggestionsDraft(
                summary=draft.summary,
                needs_user_input=False,
                questions=[],
                suggestions=suggestions[: self._config.max_suggestions] or ["Если хотите, можно добавить дополнительные edge cases и проверки формата."],
            )

        return UserSuggestionsDraft(
            summary=draft.summary,
            needs_user_input=False,
            questions=[],
            suggestions=suggestions[: self._config.max_suggestions] or ["Если хотите, можно добавить пример входа и ожидаемого результата для более точной генерации."],
        )
