"""Pipeline orchestrator for the end-to-end agent workflow."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, NonNegativeInt

from executor.runtime import ExecuteRequest, ExecutionMode
from skebot_core.artifact_store import (
    ArtifactStoreNotFoundError,
    JobHistory,
    SQLiteArtifactStore,
)
from skebot_core.coder import CodeEditContext, Coder
from skebot_core.contract_builder import ContractBuilder
from skebot_core.contract_reviewer import ContractReviewer
from skebot_core.executor_client import ExecutorClient
from skebot_core.schemas import (
    AgentEventStatus,
    ClarificationRequest,
    CodeCandidate,
    CodeCandidateSource,
    ComplexityEstimate,
    ComplexityLevel,
    Contract,
    ExecutionResult,
    ExecutionStatus,
    RepairBrief,
    ReviewDecision,
    ReviewDecisionType,
    RootCause,
    TaskEnvelope,
    TestPlan,
    WorkflowStage,
)
from skebot_core.test_plan_reviewer import TestPlanReviewer
from skebot_core.test_planner import TestPlanner
from skebot_core.tester import Tester


logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class OrchestratorConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    task_artifact_type: str = "task_envelope"
    contract_artifact_type: str = "contract"
    contract_review_artifact_type: str = "contract_review_decision"
    complexity_artifact_type: str = "complexity_estimate"
    test_plan_artifact_type: str = "test_plan"
    test_plan_review_artifact_type: str = "test_plan_review_decision"
    code_artifact_type: str = "code_candidate"
    generated_suite_artifact_type: str = "generated_test_suite"
    repair_brief_artifact_type: str = "repair_brief"
    clarification_artifact_type: str = "clarification_request"
    max_stage_steps: int = Field(default=32, ge=1)


class OrchestrationResult(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    job_id: UUID
    status: AgentEventStatus
    current_stage: WorkflowStage
    iteration_count: NonNegativeInt
    stop_reason: str = Field(min_length=1)


class PipelineOrchestrator:
    """Coordinates the full contract -> code -> tests -> execute -> repair pipeline."""

    def __init__(
        self,
        *,
        artifact_store: SQLiteArtifactStore,
        contract_builder: ContractBuilder,
        contract_reviewer: ContractReviewer,
        test_planner: TestPlanner,
        test_plan_reviewer: TestPlanReviewer,
        coder: Coder,
        tester: Tester,
        executor_client: ExecutorClient,
        config: OrchestratorConfig | None = None,
    ) -> None:
        self._artifact_store = artifact_store
        self._contract_builder = contract_builder
        self._contract_reviewer = contract_reviewer
        self._test_planner = test_planner
        self._test_plan_reviewer = test_plan_reviewer
        self._coder = coder
        self._tester = tester
        self._executor_client = executor_client
        self._config = config or OrchestratorConfig()

    def start_job(self, task: TaskEnvelope) -> OrchestrationResult:
        self._ensure_session(task)
        job = self._artifact_store.create_job(
            task.session_id,
            status=AgentEventStatus.PENDING,
            current_stage=WorkflowStage.TASK_INTAKE,
        )
        self._artifact_store.save_artifact(
            job.id,
            self._config.task_artifact_type,
            task,
            version=1,
        )
        self._artifact_store.append_event(
            job.id,
            stage=WorkflowStage.TASK_INTAKE,
            status=AgentEventStatus.COMPLETED,
            summary="Создан новый job для пользовательской задачи",
            payload={"task_id": str(task.task_id), "session_id": str(task.session_id)},
            created_at=task.created_at,
        )
        self._transition(
            job.id,
            next_stage=WorkflowStage.CONTRACT_BUILD,
            status=AgentEventStatus.PENDING,
            summary="Job поставлен в очередь на построение контракта",
        )
        return self.run_job(job.id)

    def resume_job(self, job_id: UUID | str) -> OrchestrationResult:
        return self.run_job(job_id)

    def run_job(self, job_id: UUID | str) -> OrchestrationResult:
        for _ in range(self._config.max_stage_steps):
            job = self._artifact_store.get_job(job_id)
            task = self._latest_task(job.id)

            if job.current_stage == WorkflowStage.COMPLETED:
                return self._result(job.id, "pipeline_completed")
            if job.current_stage == WorkflowStage.USER_CLARIFICATION:
                return self._result(job.id, "waiting_user_clarification")
            if job.status == AgentEventStatus.ABORTED:
                return self._result(job.id, "aborted")

            try:
                if job.current_stage in {WorkflowStage.TASK_INTAKE, WorkflowStage.CONTRACT_BUILD}:
                    self._run_contract_build(job.id, task)
                    continue
                if job.current_stage == WorkflowStage.CONTRACT_REVIEW:
                    outcome = self._run_contract_review(job.id, task)
                    if outcome is not None:
                        return outcome
                    continue
                if job.current_stage == WorkflowStage.TEST_PLAN_GENERATION:
                    self._run_test_plan_generation(job.id)
                    continue
                if job.current_stage == WorkflowStage.TEST_REVIEW:
                    outcome = self._run_test_plan_review(job.id)
                    if outcome is not None:
                        return outcome
                    continue
                if job.current_stage == WorkflowStage.CODE_GENERATION:
                    self._run_code_generation(job.id, task)
                    continue
                if job.current_stage == WorkflowStage.TEST_GENERATION:
                    outcome = self._run_test_generation(job.id, task)
                    if outcome is not None:
                        return outcome
                    continue
                if job.current_stage == WorkflowStage.EXECUTION:
                    outcome = self._run_execution(job.id, task)
                    if outcome is not None:
                        return outcome
                    continue
                if job.current_stage == WorkflowStage.REPAIR_ANALYSIS:
                    outcome = self._run_repair_analysis(job.id, task)
                    if outcome is not None:
                        return outcome
                    continue
                if job.current_stage == WorkflowStage.REPAIR_GENERATION:
                    self._run_repair_generation(job.id, task)
                    continue
            except Exception as exc:
                self._handle_stage_exception(job.id, job.current_stage, exc)
                raise

            self._abort(
                job.id,
                stage=job.current_stage,
                summary=f"Неизвестная стадия orchestrator: {job.current_stage.value}",
            )
            return self._result(job.id, "unknown_stage")

        self._abort(
            job_id,
            stage=self._artifact_store.get_job(job_id).current_stage,
            summary="Orchestrator превысил безопасный лимит шагов и был остановлен",
        )
        return self._result(job_id, "stage_step_limit_exceeded")

    def get_job_history(self, job_id: UUID | str) -> JobHistory:
        return self._artifact_store.get_job_history(job_id)

    def _run_contract_build(self, job_id: UUID | str, task: TaskEnvelope) -> None:
        self._mark_stage_started(job_id, WorkflowStage.CONTRACT_BUILD, "Orchestrator запускает Contract Builder")
        contract = self._contract_builder.build_contract(task, job_id=job_id)
        self._transition(
            job_id,
            next_stage=WorkflowStage.CONTRACT_REVIEW,
            status=AgentEventStatus.PENDING,
            summary="Контракт собран, переход к Contract Reviewer",
            payload={"contract_id": str(contract.contract_id), "contract_version": contract.version},
        )

    def _run_contract_review(self, job_id: UUID | str, task: TaskEnvelope) -> OrchestrationResult | None:
        self._mark_stage_started(job_id, WorkflowStage.CONTRACT_REVIEW, "Orchestrator запускает Contract Reviewer")
        contract = self._latest_artifact_model(job_id, self._config.contract_artifact_type, Contract)
        review, _complexity = self._contract_reviewer.review_contract(task, contract, job_id=job_id)
        if review.decision == ReviewDecisionType.APPROVE:
            self._transition(
                job_id,
                next_stage=WorkflowStage.TEST_PLAN_GENERATION,
                status=AgentEventStatus.PENDING,
                summary="Контракт утвержден, переход к Test Planner",
                payload={"review_id": str(review.review_id), "contract_version": contract.version},
            )
            return None
        if review.decision == ReviewDecisionType.CLARIFY_USER:
            return self._result(job_id, "waiting_user_clarification")
        if review.decision == ReviewDecisionType.REGENERATE:
            if not self._schedule_iteration(
                job_id,
                loop_kind="contract_regeneration",
                next_stage=WorkflowStage.CONTRACT_BUILD,
                summary="Reviewer запросил перегенерацию контракта",
                payload={"contract_version": contract.version, "review_id": str(review.review_id)},
            ):
                return self._result(job_id, "iteration_budget_exhausted")
            return None
        self._abort(job_id, stage=WorkflowStage.CONTRACT_REVIEW, summary=review.summary)
        return self._result(job_id, "review_aborted")

    def _run_test_plan_generation(self, job_id: UUID | str) -> None:
        self._mark_stage_started(job_id, WorkflowStage.TEST_PLAN_GENERATION, "Orchestrator запускает Test Planner")
        contract = self._latest_artifact_model(job_id, self._config.contract_artifact_type, Contract)
        test_plan = self._test_planner.build_test_plan(contract, job_id=job_id)
        self._transition(
            job_id,
            next_stage=WorkflowStage.TEST_REVIEW,
            status=AgentEventStatus.PENDING,
            summary="План тестов собран, переход к Test Plan Reviewer",
            payload={"test_plan_id": str(test_plan.test_plan_id), "test_plan_version": test_plan.version},
        )

    def _run_test_plan_review(self, job_id: UUID | str) -> OrchestrationResult | None:
        self._mark_stage_started(job_id, WorkflowStage.TEST_REVIEW, "Orchestrator запускает Test Plan Reviewer")
        contract = self._latest_artifact_model(job_id, self._config.contract_artifact_type, Contract)
        test_plan = self._latest_artifact_model(job_id, self._config.test_plan_artifact_type, TestPlan)
        review = self._test_plan_reviewer.review_test_plan(contract, test_plan, job_id=job_id)
        if review.decision == ReviewDecisionType.APPROVE:
            self._transition(
                job_id,
                next_stage=WorkflowStage.CODE_GENERATION,
                status=AgentEventStatus.PENDING,
                summary="План тестов утвержден, переход к Coder",
                payload={"review_id": str(review.review_id), "test_plan_version": test_plan.version},
            )
            return None
        if review.decision == ReviewDecisionType.CLARIFY_USER:
            return self._result(job_id, "waiting_user_clarification")
        if review.decision == ReviewDecisionType.REGENERATE:
            if not self._schedule_iteration(
                job_id,
                loop_kind="test_regeneration",
                next_stage=WorkflowStage.TEST_PLAN_GENERATION,
                summary="Reviewer запросил перегенерацию плана тестов",
                payload={"test_plan_version": test_plan.version, "review_id": str(review.review_id)},
            ):
                return self._result(job_id, "iteration_budget_exhausted")
            return None
        self._abort(job_id, stage=WorkflowStage.TEST_REVIEW, summary=review.summary)
        return self._result(job_id, "review_aborted")

    def _run_code_generation(self, job_id: UUID | str, task: TaskEnvelope) -> None:
        self._mark_stage_started(job_id, WorkflowStage.CODE_GENERATION, "Orchestrator запускает Coder по контракту")
        contract = self._latest_artifact_model(job_id, self._config.contract_artifact_type, Contract)
        candidate = self._coder.generate_from_contract(
            contract,
            retrieval_hints=self._retrieval_hints(job_id, task),
            edit_context=self._contract_edit_context(task, contract),
            job_id=job_id,
        )
        self._transition(
            job_id,
            next_stage=WorkflowStage.TEST_GENERATION,
            status=AgentEventStatus.PENDING,
            summary="Код сгенерирован, переход к Tester",
            payload={"code_candidate_id": str(candidate.code_candidate_id), "code_candidate_version": candidate.version},
        )

    def _run_test_generation(self, job_id: UUID | str, task: TaskEnvelope) -> OrchestrationResult | None:
        self._mark_stage_started(job_id, WorkflowStage.TEST_GENERATION, "Orchestrator запускает Tester")
        contract = self._latest_artifact_model(job_id, self._config.contract_artifact_type, Contract)
        test_plan = self._latest_artifact_model(job_id, self._config.test_plan_artifact_type, TestPlan)
        code_candidate = self._latest_artifact_model(job_id, self._config.code_artifact_type, CodeCandidate)
        suite = self._tester.build_test_suite(contract, test_plan, code_candidate.interface_summary, job_id=job_id)

        if not task.ui_settings.auto_execute_tests:
            self._artifact_store.update_job(
                job_id,
                status=AgentEventStatus.COMPLETED,
                current_stage=WorkflowStage.TEST_GENERATION,
            )
            self._artifact_store.append_event(
                job_id,
                stage=WorkflowStage.TEST_GENERATION,
                status=AgentEventStatus.COMPLETED,
                summary="Тестовый suite собран, автоисполнение отключено",
                payload={"test_suite_id": str(suite.test_suite_id), "version": suite.version},
            )
            return self._result(job_id, "auto_execute_tests_disabled")

        self._transition(
            job_id,
            next_stage=WorkflowStage.EXECUTION,
            status=AgentEventStatus.PENDING,
            summary="Test suite готов, переход к Executor",
            payload={"test_suite_id": str(suite.test_suite_id), "test_suite_version": suite.version},
        )
        return None

    def _run_execution(self, job_id: UUID | str, task: TaskEnvelope) -> OrchestrationResult | None:
        self._mark_stage_started(job_id, WorkflowStage.EXECUTION, "Orchestrator отправляет suite в Executor")
        code_candidate = self._latest_artifact_model(job_id, self._config.code_artifact_type, CodeCandidate)
        test_suite = self._latest_artifact_model(job_id, self._config.generated_suite_artifact_type, type_hint=Any)
        execution_result = self._executor_client.execute(
            ExecuteRequest(
                code_candidate=code_candidate,
                test_suite=self._coerce_test_suite(test_suite),
                mode=ExecutionMode(code_candidate.mode.value),
                job_id=UUID(str(job_id)),
            )
        )
        if execution_result.status == ExecutionStatus.PASSED:
            self._transition(
                job_id,
                next_stage=WorkflowStage.COMPLETED,
                status=AgentEventStatus.COMPLETED,
                summary="Все тесты прошли, pipeline завершен успешно",
                payload={"execution_id": str(execution_result.execution_id)},
            )
            return self._result(job_id, "pipeline_completed")
        if not task.ui_settings.auto_repair:
            self._artifact_store.append_event(
                job_id,
                stage=WorkflowStage.EXECUTION,
                status=AgentEventStatus.FAILED,
                summary="Тесты упали, автоисправление отключено",
                payload={"execution_id": str(execution_result.execution_id)},
            )
            return self._result(job_id, "auto_repair_disabled")

        self._transition(
            job_id,
            next_stage=WorkflowStage.REPAIR_ANALYSIS,
            status=AgentEventStatus.PENDING,
            summary="Исполнение завершилось ошибками, переход к анализу ремонта",
            payload={"execution_id": str(execution_result.execution_id)},
        )
        return None

    def _run_repair_analysis(self, job_id: UUID | str, task: TaskEnvelope) -> OrchestrationResult | None:
        self._mark_stage_started(job_id, WorkflowStage.REPAIR_ANALYSIS, "Orchestrator анализирует результаты выполнения")
        contract = self._latest_artifact_model(job_id, self._config.contract_artifact_type, Contract)
        latest_candidate = self._latest_artifact_model(job_id, self._config.code_artifact_type, CodeCandidate)
        execution_result = self._latest_execution_result(job_id)
        repair_brief = self._build_repair_brief(
            job_id=job_id,
            contract=contract,
            code_candidate=latest_candidate,
            execution_result=execution_result,
        )
        self._artifact_store.save_artifact(
            job_id,
            self._config.repair_brief_artifact_type,
            repair_brief,
            version=repair_brief.version,
        )
        self._artifact_store.append_event(
            job_id,
            stage=WorkflowStage.REPAIR_ANALYSIS,
            status=AgentEventStatus.COMPLETED,
            summary="Сформирован RepairBrief по результатам выполнения",
            payload={
                "repair_brief_id": str(repair_brief.repair_brief_id),
                "root_cause": repair_brief.suspected_root_cause.value,
                "repair_brief_version": repair_brief.version,
            },
        )

        if repair_brief.suspected_root_cause == RootCause.CODE:
            if not self._schedule_iteration(
                job_id,
                loop_kind="code_repair",
                next_stage=WorkflowStage.REPAIR_GENERATION,
                summary="Проблема классифицирована как code, переход к repair coding",
                payload={"repair_brief_version": repair_brief.version},
            ):
                return self._result(job_id, "iteration_budget_exhausted")
            return None

        if repair_brief.suspected_root_cause == RootCause.CONTRACT:
            if not self._schedule_iteration(
                job_id,
                loop_kind="contract_regeneration",
                next_stage=WorkflowStage.CONTRACT_BUILD,
                summary="Проблема классифицирована как contract, начинается новый цикл контракта",
                payload={"repair_brief_version": repair_brief.version},
            ):
                return self._result(job_id, "iteration_budget_exhausted")
            return None

        if repair_brief.suspected_root_cause == RootCause.TEST_PLAN:
            if not self._schedule_iteration(
                job_id,
                loop_kind="test_regeneration",
                next_stage=WorkflowStage.TEST_PLAN_GENERATION,
                summary="Проблема классифицирована как test_plan, план тестов будет пересобран",
                payload={"repair_brief_version": repair_brief.version},
            ):
                return self._result(job_id, "iteration_budget_exhausted")
            return None

        if repair_brief.suspected_root_cause == RootCause.TEST_SUITE:
            if not self._schedule_iteration(
                job_id,
                loop_kind="test_regeneration",
                next_stage=WorkflowStage.TEST_GENERATION,
                summary="Проблема классифицирована как test_suite, suite будет пересобран",
                payload={"repair_brief_version": repair_brief.version},
            ):
                return self._result(job_id, "iteration_budget_exhausted")
            return None

        if repair_brief.suspected_root_cause == RootCause.TASK:
            self._freeze_for_repair_clarification(job_id, task, contract, repair_brief)
            return self._result(job_id, "waiting_user_clarification")

        self._abort(
            job_id,
            stage=WorkflowStage.REPAIR_ANALYSIS,
            summary="Проблема классифицирована как executor/runtime и не может быть решена автоматически",
        )
        return self._result(job_id, "executor_root_cause")

    def _run_repair_generation(self, job_id: UUID | str, task: TaskEnvelope) -> None:
        self._mark_stage_started(job_id, WorkflowStage.REPAIR_GENERATION, "Orchestrator запускает Coder по RepairBrief")
        repair_brief = self._latest_artifact_model(job_id, self._config.repair_brief_artifact_type, RepairBrief)
        latest_candidate = self._latest_artifact_model(job_id, self._config.code_artifact_type, CodeCandidate)
        repaired_candidate = self._coder.generate_from_repair_brief(
            repair_brief,
            retrieval_hints=self._retrieval_hints(job_id, task),
            edit_context=self._repair_edit_context(latest_candidate),
            job_id=job_id,
        )
        if repaired_candidate.interface_summary.output_binding_keys != latest_candidate.interface_summary.output_binding_keys:
            self._transition(
                job_id,
                next_stage=WorkflowStage.TEST_GENERATION,
                status=AgentEventStatus.PENDING,
                summary="Исправленный код изменил interface_summary, test suite будет пересобран",
                payload={"code_candidate_version": repaired_candidate.version},
            )
            return
        self._transition(
            job_id,
            next_stage=WorkflowStage.EXECUTION,
            status=AgentEventStatus.PENDING,
            summary="Исправленный код готов, переход к повторному исполнению",
            payload={"code_candidate_version": repaired_candidate.version},
        )

    def _build_repair_brief(
        self,
        *,
        job_id: UUID | str,
        contract: Contract,
        code_candidate: CodeCandidate,
        execution_result: ExecutionResult,
    ) -> RepairBrief:
        messages = [item.message for item in execution_result.runtime_errors]
        messages.extend(filter(None, (item.actual for item in execution_result.failures)))
        messages.extend(filter(None, (item.expected for item in execution_result.failures)))
        combined_text = " ".join(messages).casefold()

        root_cause = RootCause.CODE
        clarification_questions: list[str] = []
        can_be_solved_without_user = True

        if any(token in combined_text for token in ("unsupported oracle_type", "missing output block for format validation")):
            root_cause = RootCause.TEST_SUITE
        elif any(token in combined_text for token in ("generatedtestsuite", "entrypoint file", "tests/helpers")):
            root_cause = RootCause.TEST_SUITE
        elif any(token in combined_text for token in ("missing-path handling mismatch", "value type mismatch", "expected exact result mismatch", "graceful invalid-input handling")):
            root_cause = RootCause.CODE
        elif any(token in combined_text for token in ("incomplete task", "clarify", "ambiguous")):
            root_cause = RootCause.TASK
            can_be_solved_without_user = False
            clarification_questions = contract.clarification_questions or [
                "Уточни ожидаемое поведение для кейсов, на которых execution провалился."
            ]

        fix_targets = self._repair_fix_targets(contract, execution_result, root_cause)
        observed_failures = self._repair_observed_failures(execution_result)
        do_not_change = self._repair_do_not_change(contract)
        version = self._next_artifact_version(job_id, self._config.repair_brief_artifact_type)

        return RepairBrief(
            repair_brief_id=uuid4(),
            version=version,
            contract_id=contract.contract_id,
            code_candidate_id=code_candidate.code_candidate_id,
            execution_id=execution_result.execution_id,
            suspected_root_cause=root_cause,
            confidence=self._repair_confidence(root_cause, execution_result),
            observed_failures=observed_failures,
            fix_targets=fix_targets,
            do_not_change=do_not_change,
            can_be_solved_without_user=can_be_solved_without_user,
            clarification_questions=clarification_questions,
        )

    def _repair_fix_targets(
        self,
        contract: Contract,
        execution_result: ExecutionResult,
        root_cause: RootCause,
    ) -> list[str]:
        if root_cause == RootCause.TEST_SUITE:
            return ["Пересобрать GeneratedTestSuite так, чтобы он был исполним в executor runtime."]
        if root_cause == RootCause.TASK:
            return ["Собрать уточнение пользователя перед следующей итерацией."]

        combined = " ".join(
            [item.message for item in execution_result.runtime_errors]
            + [item.actual or "" for item in execution_result.failures]
        ).casefold()
        targets: list[str] = []
        if any(token in combined for token in ("unexpected symbol", "syntax error", "[string")):
            targets.append("Исправить Lua syntax error в одном или нескольких binding blocks.")
        if any(token in combined for token in ("attempt to index a nil value", "nil value", "missing-path handling mismatch")):
            targets.append("Добавить защиту от nil и отсутствующих входных данных.")
        if any(token in combined for token in ("expected exact result mismatch", "value type mismatch")):
            targets.append("Скорректировать логику вычисления выходного значения под контракт и тест-кейсы.")
        if any(token in combined for token in ("missing code for output key", "output block must keep lua wrapper")):
            targets.append("Сохранить все обязательные output binding keys и lua{...}lua wrapper.")
        if not targets:
            targets.append(f"Исправить код так, чтобы он удовлетворял контракту и output key {contract.outputs[0].name}.")
        return self._dedupe(targets)

    def _repair_observed_failures(self, execution_result: ExecutionResult) -> list[str]:
        failures = [
            f"{entry.case_id}: {entry.message}"
            for entry in execution_result.runtime_errors
        ]
        failures.extend(
            f"{entry.case_id}: {entry.actual or entry.expected or entry.kind.value}"
            for entry in execution_result.failures
        )
        return failures or ["suite_bootstrap: execution failed without explicit diagnostics"]

    def _repair_do_not_change(self, contract: Contract) -> list[str]:
        result = [f"Не менять выходной ключ {output.name}" for output in contract.outputs]
        result.extend(f"Не менять формат {output.format}" for output in contract.outputs)
        return self._dedupe(result)

    def _repair_confidence(self, root_cause: RootCause, execution_result: ExecutionResult) -> float:
        if root_cause == RootCause.CODE:
            return 0.82 if execution_result.runtime_errors else 0.74
        if root_cause in {RootCause.TEST_PLAN, RootCause.TEST_SUITE}:
            return 0.68
        if root_cause == RootCause.TASK:
            return 0.64
        return 0.55

    def _freeze_for_repair_clarification(
        self,
        job_id: UUID | str,
        task: TaskEnvelope,
        contract: Contract,
        repair_brief: RepairBrief,
    ) -> None:
        asked_at = _utcnow()
        request = ClarificationRequest(
            clarification_id=uuid4(),
            task_id=task.task_id,
            contract_version=contract.version,
            source_stage=WorkflowStage.REPAIR_ANALYSIS,
            asked_by="reviewer",
            asked_at=asked_at,
            questions=repair_brief.clarification_questions,
            blocking=True,
        )
        self._artifact_store.create_clarification_request(
            job_id,
            task_id=task.task_id,
            contract_version=contract.version,
            source_stage=WorkflowStage.REPAIR_ANALYSIS,
            questions=request.questions,
            asked_by=request.asked_by,
            blocking=True,
            clarification_id=request.clarification_id,
            created_at=asked_at,
        )
        self._artifact_store.save_artifact(job_id, self._config.clarification_artifact_type, request)
        self._artifact_store.update_job(
            job_id,
            status=AgentEventStatus.WAITING_USER_CLARIFICATION,
            current_stage=WorkflowStage.USER_CLARIFICATION,
        )
        self._artifact_store.append_event(
            job_id,
            stage=WorkflowStage.USER_CLARIFICATION,
            status=AgentEventStatus.WAITING_USER_CLARIFICATION,
            summary="Автоматический repair-анализ запросил уточнения пользователя",
            payload={"clarification_id": str(request.clarification_id), "repair_brief_id": str(repair_brief.repair_brief_id)},
        )

    def _ensure_session(self, task: TaskEnvelope) -> None:
        try:
            self._artifact_store.get_session(task.session_id)
        except ArtifactStoreNotFoundError:
            self._artifact_store.create_session(
                task.ui_settings,
                session_id=task.session_id,
                created_at=task.created_at,
            )

    def _latest_task(self, job_id: UUID | str) -> TaskEnvelope:
        return self._latest_artifact_model(job_id, self._config.task_artifact_type, TaskEnvelope)

    def _latest_execution_result(self, job_id: UUID | str) -> ExecutionResult:
        executions = self._artifact_store.list_execution_runs(job_id)
        if not executions:
            raise ArtifactStoreNotFoundError(f"Execution history for job {job_id} was not found")
        return ExecutionResult.model_validate(executions[-1].payload_json)

    def _latest_artifact_model(
        self,
        job_id: UUID | str,
        artifact_type: str,
        type_hint: type[Any],
    ):
        artifacts = self._artifact_store.list_job_artifacts(job_id, artifact_type=artifact_type)
        if not artifacts:
            raise ArtifactStoreNotFoundError(f"Artifact {artifact_type} for job {job_id} was not found")
        payload = artifacts[-1].payload_json
        if type_hint is Any:
            return payload
        return type_hint.model_validate(payload)

    def _next_artifact_version(self, job_id: UUID | str, artifact_type: str) -> int:
        artifacts = self._artifact_store.list_job_artifacts(job_id, artifact_type=artifact_type)
        if not artifacts:
            return 1
        return artifacts[-1].version + 1

    def _coerce_test_suite(self, payload: Any):
        from skebot_core.schemas import GeneratedTestSuite

        if isinstance(payload, GeneratedTestSuite):
            return payload
        return GeneratedTestSuite.model_validate(payload)

    def _mark_stage_started(
        self,
        job_id: UUID | str,
        stage: WorkflowStage,
        summary: str,
        payload: dict[str, Any] | None = None,
    ) -> None:
        self._artifact_store.update_job(
            job_id,
            status=AgentEventStatus.IN_PROGRESS,
            current_stage=stage,
            updated_at=_utcnow(),
        )
        self._artifact_store.append_event(
            job_id,
            stage=stage,
            status=AgentEventStatus.IN_PROGRESS,
            summary=summary,
            payload=payload or {},
            created_at=_utcnow(),
        )

    def _transition(
        self,
        job_id: UUID | str,
        *,
        next_stage: WorkflowStage,
        status: AgentEventStatus,
        summary: str,
        payload: dict[str, Any] | None = None,
        iteration_count: int | None = None,
        complexity_level: ComplexityLevel | None = None,
    ) -> None:
        self._artifact_store.update_job(
            job_id,
            status=status,
            current_stage=next_stage,
            iteration_count=iteration_count,
            complexity_level=complexity_level,
            updated_at=_utcnow(),
        )
        self._artifact_store.append_event(
            job_id,
            stage=next_stage,
            status=status,
            summary=summary,
            payload=payload or {},
            created_at=_utcnow(),
        )

    def _schedule_iteration(
        self,
        job_id: UUID | str,
        *,
        loop_kind: str,
        next_stage: WorkflowStage,
        summary: str,
        payload: dict[str, Any] | None = None,
    ) -> bool:
        job = self._artifact_store.get_job(job_id)
        complexity = self._latest_complexity(job_id)
        counts = self._iteration_counts(job_id)

        if job.iteration_count + 1 > complexity.max_total_iterations:
            self._abort(
                job_id,
                stage=job.current_stage,
                summary=(
                    f"Превышен max_total_iterations={complexity.max_total_iterations}, "
                    "pipeline остановлен"
                ),
            )
            return False
        if loop_kind == "code_repair" and counts["code_repairs"] + 1 > complexity.max_code_repairs:
            self._abort(job_id, stage=job.current_stage, summary="Превышен лимит code repair итераций")
            return False
        if loop_kind == "contract_regeneration" and counts["contract_regenerations"] + 1 > complexity.max_contract_regenerations:
            self._abort(job_id, stage=job.current_stage, summary="Превышен лимит регенераций контракта")
            return False
        if loop_kind == "test_regeneration" and counts["test_regenerations"] + 1 > complexity.max_test_regenerations:
            self._abort(job_id, stage=job.current_stage, summary="Превышен лимит регенераций тестов")
            return False

        self._transition(
            job_id,
            next_stage=next_stage,
            status=AgentEventStatus.PENDING,
            summary=summary,
            payload=payload,
            iteration_count=job.iteration_count + 1,
        )
        return True

    def _latest_complexity(self, job_id: UUID | str) -> ComplexityEstimate:
        artifacts = self._artifact_store.list_job_artifacts(job_id, artifact_type=self._config.complexity_artifact_type)
        if artifacts:
            return ComplexityEstimate.model_validate(artifacts[-1].payload_json)
        return ComplexityEstimate(
            level=ComplexityLevel.SIMPLE,
            score=25,
            max_total_iterations=2,
            max_code_repairs=1,
            max_contract_regenerations=1,
            max_test_regenerations=1,
            notes="Complexity estimate fallback for orchestrator.",
        )

    def _iteration_counts(self, job_id: UUID | str) -> dict[str, int]:
        history = self._artifact_store.get_job_history(job_id)
        contract_regenerations = max(
            len([artifact for artifact in history.artifacts if artifact.artifact_type == self._config.contract_artifact_type]) - 1,
            0,
        )
        test_regenerations = max(
            len([artifact for artifact in history.artifacts if artifact.artifact_type == self._config.test_plan_artifact_type]) - 1,
            0,
        )
        code_repairs = len(
            [
                artifact
                for artifact in history.artifacts
                if artifact.artifact_type == self._config.code_artifact_type
                and artifact.payload_json.get("created_from") == CodeCandidateSource.REPAIR_BRIEF.value
            ]
        )
        return {
            "contract_regenerations": contract_regenerations,
            "test_regenerations": test_regenerations,
            "code_repairs": code_repairs,
        }

    def _contract_edit_context(self, task: TaskEnvelope, contract: Contract) -> CodeEditContext | None:
        if not task.context.existing_code:
            return None
        if not any(
            constraint in contract.constraints
            for constraint in ("preserve_existing_code_structure", "task_type:code_extension")
        ):
            return None
        return CodeEditContext(
            original_code=task.context.existing_code,
            allowed_change_areas=[f"lua body for key {item.name}" for item in contract.outputs] or ["existing code body"],
        )

    def _repair_edit_context(self, latest_candidate: CodeCandidate) -> CodeEditContext:
        return CodeEditContext(
            original_code=latest_candidate.code,
            allowed_change_areas=[
                f"lua body for key {output_key}"
                for output_key in latest_candidate.interface_summary.output_binding_keys
            ],
        )

    def _retrieval_hints(self, job_id: UUID | str, task: TaskEnvelope) -> list[str]:
        if not task.ui_settings.enable_retrieval:
            return []
        hits = self._artifact_store.list_retrieval_hits(job_id)
        result = [item.source_ref for item in hits if item.source_ref]
        return self._dedupe(result)

    def _abort(self, job_id: UUID | str, *, stage: WorkflowStage, summary: str) -> None:
        self._artifact_store.update_job(
            job_id,
            status=AgentEventStatus.ABORTED,
            current_stage=stage,
            updated_at=_utcnow(),
        )
        self._artifact_store.append_event(
            job_id,
            stage=stage,
            status=AgentEventStatus.ABORTED,
            summary=summary,
            payload={},
            created_at=_utcnow(),
        )

    def _handle_stage_exception(self, job_id: UUID | str, stage: WorkflowStage, exc: Exception) -> None:
        logger.exception("orchestrator_stage_failed job_id=%s stage=%s", job_id, stage.value)
        self._artifact_store.update_job(
            job_id,
            status=AgentEventStatus.FAILED,
            current_stage=stage,
            updated_at=_utcnow(),
        )
        self._artifact_store.append_event(
            job_id,
            stage=stage,
            status=AgentEventStatus.FAILED,
            summary=f"Стадия {stage.value} завершилась исключением",
            payload={"error": str(exc)},
            created_at=_utcnow(),
        )

    def _result(self, job_id: UUID | str, stop_reason: str) -> OrchestrationResult:
        job = self._artifact_store.get_job(job_id)
        return OrchestrationResult(
            job_id=job.id,
            status=job.status,
            current_stage=job.current_stage,
            iteration_count=job.iteration_count,
            stop_reason=stop_reason,
        )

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
    "OrchestrationResult",
    "OrchestratorConfig",
    "PipelineOrchestrator",
]
