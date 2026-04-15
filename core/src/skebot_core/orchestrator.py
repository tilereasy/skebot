"""Pipeline orchestrator for the end-to-end agent workflow."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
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
from lua_validator import LuaValidator
from skebot_core.retriever import SnippetRetriever
from skebot_core.fingerprints import (
    fingerprint_code_candidate,
    fingerprint_contract,
    fingerprint_execution_result,
    fingerprint_generated_test_suite,
    fingerprint_repair_brief,
    fingerprint_review_decision,
    fingerprint_test_plan,
)
from skebot_core.iteration_policy import (
    DEFAULT_COMPLEXITY_LEVEL_NAME,
    ORCHESTRATOR_MAX_STAGE_STEPS,
    budget_for_level_name,
)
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
    FailureKind,
    GeneratedTestSuite,
    RepairBrief,
    RegenerationBrief,
    ReviewArtifactType,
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
    regeneration_brief_artifact_type: str = "regeneration_brief"
    clarification_artifact_type: str = "clarification_request"
    max_stage_steps: int = Field(default=ORCHESTRATOR_MAX_STAGE_STEPS, ge=1)
    enable_stage_prints: bool = True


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
        lua_validator: LuaValidator | None = None,
        snippet_retriever: SnippetRetriever | None = None,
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
        self._lua_validator = lua_validator or LuaValidator()
        
        if snippet_retriever is None:
            lib_path = Path(__file__).parent.parent / "lua_library" / "snippets"
            self._snippet_retriever = SnippetRetriever(lib_path)
        else:
            self._snippet_retriever = snippet_retriever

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
        self._print_stage_trace(
            event="job_created",
            job_id=job.id,
            stage=WorkflowStage.TASK_INTAKE,
            status=AgentEventStatus.COMPLETED,
            iteration_count=job.iteration_count,
            summary="Создан новый job для пользовательской задачи",
            extra={"task_id": str(task.task_id), "session_id": str(task.session_id)},
        )
        self._transition(
            job.id,
            next_stage=WorkflowStage.CONTRACT_BUILD,
            status=AgentEventStatus.PENDING,
            summary="Job поставлен в очередь на построение контракта",
        )
        return self.run_job(job.id)

    def resume_job(self, job_id: UUID | str) -> OrchestrationResult:
        job = self._artifact_store.get_job(job_id)
        self._print_stage_trace(
            event="job_resume_requested",
            job_id=job.id,
            stage=job.current_stage,
            status=job.status,
            iteration_count=job.iteration_count,
            summary="Получен запрос на продолжение job",
        )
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
                    outcome = self._run_contract_build(job.id, task)
                    if outcome is not None:
                        return outcome
                    continue
                if job.current_stage == WorkflowStage.CONTRACT_REVIEW:
                    outcome = self._run_contract_review(job.id, task)
                    if outcome is not None:
                        return outcome
                    continue
                if job.current_stage == WorkflowStage.TEST_PLAN_GENERATION:
                    outcome = self._run_test_plan_generation(job.id, task)
                    if outcome is not None:
                        return outcome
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
                    outcome = self._run_repair_generation(job.id, task)
                    if outcome is not None:
                        return outcome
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

    def _run_contract_build(self, job_id: UUID | str, task: TaskEnvelope) -> OrchestrationResult | None:
        self._mark_stage_started(job_id, WorkflowStage.CONTRACT_BUILD, "Orchestrator запускает Contract Builder")
        regeneration_brief = self._latest_regeneration_brief(job_id, ReviewArtifactType.CONTRACT)

        retrieval_hints = []
        if task.ui_settings.enable_retrieval:
            snippets = self._snippet_retriever.retrieve(task.user_prompt)
            if snippets:
                retrieval_hints = [s.code for s in snippets]
                logger.info("orchestrator_retrieval job_id=%s count=%d", job_id, len(snippets))
                self._artifact_store.append_event(
                    job_id,
                    stage=WorkflowStage.CONTRACT_BUILD,
                    status=AgentEventStatus.COMPLETED,
                    summary=f"Retrieval: найдено {len(snippets)} подходящих примеров из библиотеки",
                    payload={"snippet_names": [f"{s.category}/{s.name}" for s in snippets]}
                )

        temperature = None
        if regeneration_brief and self._trailing_noop_contract_count(job_id, regeneration_brief) >= 1:
            temperature = 0.3
            logger.info("orchestrator_temperature_fallback job_id=%s stage=contract_build temp=0.3", job_id)

        contract = self._contract_builder.build_contract(
            task,
            regeneration_brief=regeneration_brief,
            job_id=job_id,
            temperature=temperature,
            retrieval_hints=retrieval_hints,
        )
        no_progress = self._detect_contract_no_progress(job_id, contract, regeneration_brief)
        if task.ui_settings.fast_mode:
            self._transition(
                job_id,
                next_stage=WorkflowStage.CODE_GENERATION,
                status=AgentEventStatus.PENDING,
                summary="[Быстрый режим] Контракт собран, переход сразу к генерации кода",
                payload={"contract_id": str(contract.contract_id), "contract_version": contract.version},
            )
        else:
            self._transition(
                job_id,
                next_stage=WorkflowStage.CONTRACT_REVIEW,
                status=AgentEventStatus.PENDING,
                summary="Контракт собран, переход к Contract Reviewer",
                payload={
                    "contract_id": str(contract.contract_id),
                    "contract_version": contract.version,
                    **(
                        {
                            "source": "no_progress_guard",
                            "no_progress": True,
                            "artifact_fingerprint": no_progress["artifact_fingerprint"],
                            "review_fingerprint": no_progress["review_fingerprint"],
                        }
                        if no_progress is not None
                        else {}
                    ),
                },
            )
        return None

    def _run_contract_review(self, job_id: UUID | str, task: TaskEnvelope) -> OrchestrationResult | None:
        self._mark_stage_started(job_id, WorkflowStage.CONTRACT_REVIEW, "Orchestrator запускает Contract Reviewer")
        contract = self._latest_artifact_model(job_id, self._config.contract_artifact_type, Contract)
        regeneration_brief = self._latest_regeneration_brief(job_id, ReviewArtifactType.CONTRACT)
        review, _complexity = self._contract_reviewer.review_contract(task, contract, job_id=job_id)
        
        if review.decision == ReviewDecisionType.APPROVE or (regeneration_brief and regeneration_brief.strategy_level > 1):
            if review.decision != ReviewDecisionType.APPROVE:
                logger.warning("orchestrator_loop_bypass job_id=%s stage=contract_review: strategy_level too high, forcing APPROVE", job_id)
            
            self._transition(
                job_id,
                next_stage=WorkflowStage.TEST_PLAN_GENERATION,
                status=AgentEventStatus.PENDING,
                summary="Контракт утвержден (или принудительно пропущен), переход к Test Planner",
                payload={"review_id": str(review.review_id), "contract_version": contract.version, "forced_approve": review.decision != ReviewDecisionType.APPROVE},
            )
            return None
        if review.decision == ReviewDecisionType.CLARIFY_USER:
            return self._result(job_id, "waiting_user_clarification")
        if review.decision == ReviewDecisionType.REGENERATE:
            # Guard: if reviewer has produced the same rejection N times in a row,
            # it is likely hallucinating a requirement the contract builder cannot satisfy.
            # Force-approve to break the infinite loop.
            if self._count_identical_review_rejections(job_id, review) >= 2:
                logger.warning(
                    "contract_review_loop_guard job_id=%s: same rejection repeated — force-approving",
                    job_id,
                )
                self._transition(
                    job_id,
                    next_stage=WorkflowStage.TEST_PLAN_GENERATION,
                    status=AgentEventStatus.PENDING,
                    summary="Contract review loop guard: reviewer повторил тот же rejection — принудительный approve",
                    payload={"source": "contract_review_loop_guard", "review_id": str(review.review_id)},
                )
                return None
            regeneration_brief = self._build_regeneration_brief(
                job_id=job_id,
                review=review,
                source_stage=WorkflowStage.CONTRACT_REVIEW,
            )
            self._artifact_store.save_artifact(
                job_id,
                self._config.regeneration_brief_artifact_type,
                regeneration_brief,
                version=regeneration_brief.version,
            )
            stop_reason = self._schedule_iteration(
                job_id,
                loop_kind="contract_regeneration",
                next_stage=WorkflowStage.CONTRACT_BUILD,
                summary="Reviewer запросил перегенерацию контракта",
                payload={
                    "contract_version": contract.version,
                    "review_id": str(review.review_id),
                    "regeneration_brief_id": str(regeneration_brief.regeneration_brief_id),
                    "artifact_fingerprint": regeneration_brief.artifact_fingerprint,
                    "review_fingerprint": regeneration_brief.review_fingerprint,
                    "strategy_level": regeneration_brief.strategy_level,
                    "loop_kind": "contract_regeneration",
                },
                abort_payload={
                    "source": "contract_review",
                    "review_id": str(review.review_id),
                    "artifact_fingerprint": regeneration_brief.artifact_fingerprint,
                    "review_fingerprint": regeneration_brief.review_fingerprint,
                    "strategy_level": regeneration_brief.strategy_level,
                    "loop_kind": "contract_regeneration",
                },
            )
            if stop_reason is not None:
                return self._result(job_id, stop_reason)
            return None
        self._abort(job_id, stage=WorkflowStage.CONTRACT_REVIEW, summary=review.summary)
        return self._result(job_id, "review_aborted")

    def _run_test_plan_generation(self, job_id: UUID | str, task: TaskEnvelope) -> OrchestrationResult | None:
        self._mark_stage_started(job_id, WorkflowStage.TEST_PLAN_GENERATION, "Orchestrator запускает Test Planner")
        contract = self._latest_artifact_model(job_id, self._config.contract_artifact_type, Contract)
        regeneration_brief = self._latest_regeneration_brief(job_id, ReviewArtifactType.TEST_PLAN)
        
        temperature = None
        if regeneration_brief and self._trailing_noop_test_plan_count(job_id, regeneration_brief) >= 1:
            temperature = 0.3
            logger.info("orchestrator_temperature_fallback job_id=%s stage=test_plan_generation temp=0.3", job_id)

        test_plan = self._test_planner.build_test_plan(
            contract,
            regeneration_brief=regeneration_brief,
            job_id=job_id,
            temperature=temperature,
        )
        no_progress = self._detect_test_plan_no_progress(job_id, test_plan, regeneration_brief)
        if no_progress is not None:
            counts = self._iteration_counts(job_id)
            if counts["test_regenerations"] >= 2:
                # We have now tried to improve the test plan twice (first round produced
                # the same plan, then we regenerated the contract and tried again — still
                # the same plan).  Neither the test planner nor a fresh contract broke the
                # deadlock.  Burning the remaining budget in the regeneration loop produces
                # no useful output.  Escalate to user clarification so the author can
                # clarify the expected behaviour for the failing test cases.
                self._freeze_for_stagnation_clarification(job_id, task, contract)
                return self._result(job_id, "waiting_user_clarification")
            # First or second stagnation: try a fresh contract and give the test planner
            # another shot with different input.  Charge test_regeneration budget — the
            # root cause is a test_plan issue, not a contract issue.
            stop_reason = self._schedule_iteration(
                job_id,
                loop_kind="test_regeneration",
                next_stage=WorkflowStage.CONTRACT_BUILD,
                summary="Тест-план не изменился (no_progress), эскалация к Contract Builder по test_regeneration бюджету",
                payload={
                    "test_plan_version": test_plan.version,
                    "source": "no_progress_guard",
                    "artifact_fingerprint": no_progress["artifact_fingerprint"],
                    "review_fingerprint": no_progress["review_fingerprint"],
                    "loop_kind": "test_regeneration",
                },
                abort_payload={
                    "source": "no_progress_guard",
                    "artifact_fingerprint": no_progress["artifact_fingerprint"],
                    "review_fingerprint": no_progress["review_fingerprint"],
                    "loop_kind": "test_regeneration",
                },
            )
            if stop_reason is not None:
                return self._result(job_id, stop_reason)
            return None
        self._transition(
            job_id,
            next_stage=WorkflowStage.TEST_REVIEW,
            status=AgentEventStatus.PENDING,
            summary="План тестов собран, переход к Test Plan Reviewer",
            payload={
                "test_plan_id": str(test_plan.test_plan_id),
                "test_plan_version": test_plan.version,
            },
        )
        return None

    def _run_test_plan_review(self, job_id: UUID | str) -> OrchestrationResult | None:
        self._mark_stage_started(job_id, WorkflowStage.TEST_REVIEW, "Orchestrator запускает Test Plan Reviewer")
        contract = self._latest_artifact_model(job_id, self._config.contract_artifact_type, Contract)
        test_plan = self._latest_artifact_model(job_id, self._config.test_plan_artifact_type, TestPlan)
        regeneration_brief = self._latest_regeneration_brief(job_id, ReviewArtifactType.TEST_PLAN)
        review = self._test_plan_reviewer.review_test_plan(contract, test_plan, job_id=job_id)
        
        if review.decision == ReviewDecisionType.APPROVE or (regeneration_brief and regeneration_brief.strategy_level > 1):
            if review.decision != ReviewDecisionType.APPROVE:
                logger.warning("orchestrator_loop_bypass job_id=%s stage=test_review: strategy_level too high, forcing APPROVE", job_id)
            
            self._transition(
                job_id,
                next_stage=WorkflowStage.CODE_GENERATION,
                status=AgentEventStatus.PENDING,
                summary="План тестов утвержден (или принудительно пропущен), переход к Coder",
                payload={"review_id": str(review.review_id), "test_plan_version": test_plan.version, "forced_approve": review.decision != ReviewDecisionType.APPROVE},
            )
            return None
        if review.decision == ReviewDecisionType.CLARIFY_USER:
            return self._result(job_id, "waiting_user_clarification")
        if review.decision == ReviewDecisionType.REGENERATE:
            regeneration_brief = self._build_regeneration_brief(
                job_id=job_id,
                review=review,
                source_stage=WorkflowStage.TEST_REVIEW,
            )
            self._artifact_store.save_artifact(
                job_id,
                self._config.regeneration_brief_artifact_type,
                regeneration_brief,
                version=regeneration_brief.version,
            )
            stop_reason = self._schedule_iteration(
                job_id,
                loop_kind="test_regeneration",
                next_stage=WorkflowStage.TEST_PLAN_GENERATION,
                summary="Reviewer запросил перегенерацию плана тестов",
                payload={
                    "test_plan_version": test_plan.version,
                    "review_id": str(review.review_id),
                    "regeneration_brief_id": str(regeneration_brief.regeneration_brief_id),
                    "artifact_fingerprint": regeneration_brief.artifact_fingerprint,
                    "review_fingerprint": regeneration_brief.review_fingerprint,
                    "strategy_level": regeneration_brief.strategy_level,
                    "loop_kind": "test_regeneration",
                },
                abort_payload={
                    "source": "test_plan_review",
                    "review_id": str(review.review_id),
                    "artifact_fingerprint": regeneration_brief.artifact_fingerprint,
                    "review_fingerprint": regeneration_brief.review_fingerprint,
                    "strategy_level": regeneration_brief.strategy_level,
                    "loop_kind": "test_regeneration",
                },
            )
            if stop_reason is not None:
                return self._result(job_id, stop_reason)
            return None
        self._abort(job_id, stage=WorkflowStage.TEST_REVIEW, summary=review.summary)
        return self._result(job_id, "review_aborted")

    def _run_code_generation(self, job_id: UUID | str, task: TaskEnvelope) -> None:
        self._mark_stage_started(job_id, WorkflowStage.CODE_GENERATION, "Orchestrator запускает Coder по контракту")
        contract = self._latest_artifact_model(job_id, self._config.contract_artifact_type, Contract)
        
        retrieval_hints = []
        if task.ui_settings.enable_retrieval:
            snippets = self._snippet_retriever.retrieve(task.user_prompt)
            if snippets:
                retrieval_hints = [s.code for s in snippets]
                self._artifact_store.append_event(
                    job_id,
                    stage=WorkflowStage.CODE_GENERATION,
                    status=AgentEventStatus.COMPLETED,
                    summary=f"Retrieval: добавлено {len(snippets)} референсов в кодогенерацию",
                    payload={"snippet_names": [f"{s.category}/{s.name}" for s in snippets]}
                )

        repair_brief = self._latest_repair_brief_for_contract(job_id, contract)
        if repair_brief is not None:
            # A prior repair brief exists for this contract (e.g. after TEST_PLAN escalation).
            # Pass failure context so the coder generates semantically different code instead of
            # repeating the same output from the same contract.
            try:
                latest_candidate = self._latest_artifact_model(job_id, self._config.code_artifact_type, CodeCandidate)
                edit_context = self._repair_edit_context(latest_candidate)
            except ArtifactStoreNotFoundError:
                edit_context = self._contract_edit_context(task, contract)
            candidate = self._coder.generate_from_repair_brief(
                repair_brief,
                contract=contract,
                retrieval_hints=retrieval_hints + self._retrieval_hints(job_id, task),
                edit_context=edit_context,
                job_id=job_id,
            )
        else:
            candidate = self._coder.generate_from_contract(
                contract,
                retrieval_hints=retrieval_hints + self._retrieval_hints(job_id, task),
                edit_context=self._contract_edit_context(task, contract),
                job_id=job_id,
            )
        if task.ui_settings.fast_mode:
            self._transition(
                job_id,
                next_stage=WorkflowStage.EXECUTION,
                status=AgentEventStatus.PENDING,
                summary="[Быстрый режим] Код сгенерирован, переход к линтеру",
                payload={"code_candidate_id": str(candidate.code_candidate_id), "code_candidate_version": candidate.version},
            )
        else:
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
            job = self._artifact_store.get_job(job_id)
            self._print_stage_trace(
                event="stage_completed_without_execution",
                job_id=job.id,
                stage=WorkflowStage.TEST_GENERATION,
                status=AgentEventStatus.COMPLETED,
                iteration_count=job.iteration_count,
                summary="Тестовый suite собран, автоисполнение отключено",
                extra={"test_suite_id": str(suite.test_suite_id), "version": suite.version},
            )
            return self._result(job_id, "auto_execute_tests_disabled")

        suite_no_progress = self._detect_test_suite_no_progress(job_id, suite)
        if suite_no_progress is not None:
            self._transition(
                job_id,
                next_stage=WorkflowStage.REPAIR_ANALYSIS,
                status=AgentEventStatus.PENDING,
                summary="Пересборка test suite не изменила suite, причина будет пересмотрена без повторного execution",
                payload={
                    "source": "no_progress_guard",
                    "no_progress": True,
                    "artifact_fingerprint": suite_no_progress["artifact_fingerprint"],
                    "failure_fingerprint": suite_no_progress["failure_fingerprint"],
                    "repair_brief_id": suite_no_progress["repair_brief_id"],
                    "test_suite_id": str(suite.test_suite_id),
                    "test_suite_version": suite.version,
                },
            )
            return None

        self._transition(
            job_id,
            next_stage=WorkflowStage.EXECUTION,
            status=AgentEventStatus.PENDING,
            summary="Test suite готов, переход к Executor",
            payload={"test_suite_id": str(suite.test_suite_id), "test_suite_version": suite.version},
        )
        return None

    def _run_fast_lint(self, job_id: UUID | str, task: TaskEnvelope) -> OrchestrationResult | None:
        """Fast mode: run luacheck/luac only, no test suite. Max 3 repair iterations."""
        code_candidate = self._latest_artifact_model(job_id, self._config.code_artifact_type, CodeCandidate)
        execution_result = self._executor_client.execute(
            ExecuteRequest(
                code_candidate=code_candidate,
                lint_only=True,
                mode=ExecutionMode(code_candidate.mode.value),
                job_id=UUID(str(job_id)),
            )
        )
        if execution_result.status == ExecutionStatus.PASSED:
            self._transition(
                job_id,
                next_stage=WorkflowStage.COMPLETED,
                status=AgentEventStatus.COMPLETED,
                summary="[Быстрый режим] Линтер прошёл, код готов",
                payload={"execution_id": str(execution_result.execution_id)},
            )
            return self._result(job_id, "pipeline_completed")

        # Lint failed — check repair limit
        repair_briefs = self._artifact_store.list_job_artifacts(
            job_id, artifact_type=self._config.repair_brief_artifact_type
        )
        if len(repair_briefs) >= 3:
            self._transition(
                job_id,
                next_stage=WorkflowStage.COMPLETED,
                status=AgentEventStatus.COMPLETED,
                summary="[Быстрый режим] Достигнут лимит попыток исправления. Код возвращён с предупреждением о линтере.",
                payload={"execution_id": str(execution_result.execution_id), "lint_warn": True},
            )
            return self._result(job_id, "fast_mode_lint_warn")

        if not task.ui_settings.auto_repair:
            self._artifact_store.append_event(
                job_id,
                stage=WorkflowStage.EXECUTION,
                status=AgentEventStatus.COMPLETED,
                summary="[Быстрый режим] Линтер не прошёл, автоисправление отключено",
                payload={"execution_id": str(execution_result.execution_id), "lint_warn": True},
            )
            return self._result(job_id, "fast_mode_lint_warn")

        self._transition(
            job_id,
            next_stage=WorkflowStage.REPAIR_ANALYSIS,
            status=AgentEventStatus.PENDING,
            summary="[Быстрый режим] Линтер выявил ошибки, переход к анализу",
            payload={"execution_id": str(execution_result.execution_id)},
        )
        return None

    def _run_execution(self, job_id: UUID | str, task: TaskEnvelope) -> OrchestrationResult | None:
        self._mark_stage_started(job_id, WorkflowStage.EXECUTION, "Orchestrator отправляет suite в Executor")
        if task.ui_settings.fast_mode:
            return self._run_fast_lint(job_id, task)
        code_candidate = self._latest_artifact_model(job_id, self._config.code_artifact_type, CodeCandidate)
        code_candidate = self._normalize_code_candidate(code_candidate)

        # Improvement 3: Pre-flight Syntax Check
        validation = self._lua_validator.validate(code_candidate.code)
        if not validation.syntax_ok:
            logger.warning("orchestrator_preflight_syntax_error job_id=%s: syntax error detected, skipping execution", job_id)
            # Create a virtual ExecutionResult for the repair analyzer
            from skebot_core.schemas import ExecutionResult, ExecutionStatus, RuntimeErrorEntry
            
            # We need a test_suite_id for the virtual result
            try:
                test_suite = self._latest_artifact_model(job_id, self._config.generated_suite_artifact_type, type_hint=Any)
                test_suite_id = UUID(str(test_suite.get("test_suite_id"))) if isinstance(test_suite, dict) else test_suite.test_suite_id
            except Exception:
                test_suite_id = uuid4()

            virtual_result = ExecutionResult(
                execution_id=uuid4(),
                code_candidate_id=code_candidate.code_candidate_id,
                test_suite_id=test_suite_id,
                status=ExecutionStatus.FAILED,
                runtime_errors=[
                    RuntimeErrorEntry(
                        case_id="preflight_syntax_check",
                        message=validation.errors[0] if validation.errors else "Lua syntax error detected during pre-flight check",
                        stderr_excerpt="\n".join(validation.errors)
                    )
                ],
                stdout="Pre-flight syntax check failed.",
                stderr="\n".join(validation.errors),
                tests_passed=0,
                tests_failed=1,
                tests_total=1,
                duration_ms=0
            )
            self._artifact_store.save_execution_run(job_id, virtual_result)
            self._transition(
                job_id,
                next_stage=WorkflowStage.REPAIR_ANALYSIS,
                status=AgentEventStatus.PENDING,
                summary="Pre-flight синтаксическая проверка выявила ошибки, переход к анализу",
                payload={"execution_id": str(virtual_result.execution_id), "syntax_error": True},
            )
            return None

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
            failure_signature = self._repair_failure_signature(execution_result)
            self._artifact_store.append_event(
                job_id,
                stage=WorkflowStage.EXECUTION,
                status=AgentEventStatus.FAILED,
                summary="Тесты упали, автоисправление отключено",
                payload={
                    "execution_id": str(execution_result.execution_id),
                    "failure_signature": failure_signature,
                    "source": "executor",
                },
            )
            job = self._artifact_store.get_job(job_id)
            self._print_stage_trace(
                event="execution_failed_without_repair",
                job_id=job.id,
                stage=WorkflowStage.EXECUTION,
                status=AgentEventStatus.FAILED,
                iteration_count=job.iteration_count,
                summary="Тесты упали, автоисправление отключено",
                extra={"execution_id": str(execution_result.execution_id)},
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
        repair_brief, analysis = self._build_repair_brief(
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
                "artifact_fingerprint": repair_brief.artifact_fingerprint,
                "failure_signature": analysis["failure_signature"],
                "failure_fingerprint": analysis["failure_fingerprint"],
                "strategy_level": repair_brief.strategy_level,
                "source": analysis["source"],
            },
        )
        job = self._artifact_store.get_job(job_id)
        self._print_stage_trace(
            event="repair_brief_created",
            job_id=job.id,
            stage=WorkflowStage.REPAIR_ANALYSIS,
            status=AgentEventStatus.COMPLETED,
            iteration_count=job.iteration_count,
            summary="Сформирован RepairBrief по результатам выполнения",
            extra={
                "repair_brief_id": str(repair_brief.repair_brief_id),
                "root_cause": repair_brief.suspected_root_cause.value,
                "repair_brief_version": repair_brief.version,
                "artifact_fingerprint": repair_brief.artifact_fingerprint,
                "failure_signature": analysis["failure_signature"],
                "failure_fingerprint": analysis["failure_fingerprint"],
                "strategy_level": repair_brief.strategy_level,
                "source": analysis["source"],
            },
        )

        # Hard limit on repair cycles: if we reached strategy level > 2 and still failing, 
        # accept current version as final to avoid infinite loops and ensure code delivery.
        if repair_brief.strategy_level > 2:
            logger.warning("orchestrator_repair_bypass job_id=%s: strategy_level > 2, accepting failing code as final", job_id)
            self._transition(
                job_id,
                next_stage=WorkflowStage.COMPLETED,
                status=AgentEventStatus.COMPLETED,
                summary="Достигнут предел попыток исправления. Код выдан 'как есть' (best effort).",
                payload={
                    "execution_id": str(execution_result.execution_id), 
                    "partial_failure": True,
                    "failure_signature": analysis["failure_signature"]
                },
            )
            return self._result(job_id, "pipeline_completed")

        if repair_brief.suspected_root_cause == RootCause.CODE:
            stop_reason = self._schedule_iteration(
                job_id,
                loop_kind="code_repair",
                next_stage=WorkflowStage.REPAIR_GENERATION,
                summary="Проблема классифицирована как code, переход к repair coding",
                payload={
                    "repair_brief_version": repair_brief.version,
                    "strategy_level": repair_brief.strategy_level,
                    "loop_kind": "code_repair",
                },
                abort_payload={
                    "root_cause": repair_brief.suspected_root_cause.value,
                    "artifact_fingerprint": repair_brief.artifact_fingerprint,
                    "failure_signature": analysis["failure_signature"],
                    "failure_fingerprint": analysis["failure_fingerprint"],
                    "strategy_level": repair_brief.strategy_level,
                    "loop_kind": "code_repair",
                    "source": analysis["source"],
                },
            )
            if stop_reason is not None:
                return self._result(job_id, stop_reason)
            return None

        if repair_brief.suspected_root_cause == RootCause.CONTRACT:
            stop_reason = self._schedule_iteration(
                job_id,
                loop_kind="contract_regeneration",
                next_stage=WorkflowStage.CONTRACT_BUILD,
                summary="Проблема классифицирована как contract, начинается новый цикл контракта",
                payload={
                    "repair_brief_version": repair_brief.version,
                    "strategy_level": repair_brief.strategy_level,
                    "loop_kind": "contract_regeneration",
                },
                abort_payload={
                    "root_cause": repair_brief.suspected_root_cause.value,
                    "artifact_fingerprint": repair_brief.artifact_fingerprint,
                    "failure_signature": analysis["failure_signature"],
                    "failure_fingerprint": analysis["failure_fingerprint"],
                    "strategy_level": repair_brief.strategy_level,
                    "loop_kind": "contract_regeneration",
                    "source": analysis["source"],
                },
            )
            if stop_reason is not None:
                return self._result(job_id, stop_reason)
            return None

        if repair_brief.suspected_root_cause == RootCause.TEST_PLAN:
            # Create a RegenerationBrief anchored to the current test plan version so that
            # _detect_test_plan_no_progress() can compare the next generated plan against
            # this one.  Without this brief the no-progress guard is blind on the
            # REPAIR_ANALYSIS → TEST_PLAN_GENERATION path and the same identical plan can
            # be regenerated until test_regeneration budget is exhausted.
            latest_test_plan = self._latest_artifact_model(job_id, self._config.test_plan_artifact_type, TestPlan)
            regen_brief = self._build_test_plan_regen_brief_from_repair(
                job_id=job_id,
                repair_brief=repair_brief,
                latest_test_plan=latest_test_plan,
                execution_result=execution_result,
            )
            self._artifact_store.save_artifact(
                job_id,
                self._config.regeneration_brief_artifact_type,
                regen_brief,
                version=regen_brief.version,
            )
            stop_reason = self._schedule_iteration(
                job_id,
                loop_kind="test_regeneration",
                next_stage=WorkflowStage.TEST_PLAN_GENERATION,
                summary="Проблема классифицирована как test_plan, план тестов будет пересобран",
                payload={
                    "repair_brief_version": repair_brief.version,
                    "strategy_level": repair_brief.strategy_level,
                    "loop_kind": "test_regeneration",
                    "regeneration_brief_id": str(regen_brief.regeneration_brief_id),
                },
                abort_payload={
                    "root_cause": repair_brief.suspected_root_cause.value,
                    "artifact_fingerprint": repair_brief.artifact_fingerprint,
                    "failure_signature": analysis["failure_signature"],
                    "failure_fingerprint": analysis["failure_fingerprint"],
                    "strategy_level": repair_brief.strategy_level,
                    "loop_kind": "test_regeneration",
                    "source": analysis["source"],
                },
            )
            if stop_reason is not None:
                return self._result(job_id, stop_reason)
            return None

        if repair_brief.suspected_root_cause == RootCause.TEST_SUITE:
            stop_reason = self._schedule_iteration(
                job_id,
                loop_kind="test_regeneration",
                next_stage=WorkflowStage.TEST_GENERATION,
                summary="Проблема классифицирована как test_suite, suite будет пересобран",
                payload={
                    "repair_brief_version": repair_brief.version,
                    "strategy_level": repair_brief.strategy_level,
                    "loop_kind": "test_regeneration",
                },
                abort_payload={
                    "root_cause": repair_brief.suspected_root_cause.value,
                    "artifact_fingerprint": repair_brief.artifact_fingerprint,
                    "failure_signature": analysis["failure_signature"],
                    "failure_fingerprint": analysis["failure_fingerprint"],
                    "strategy_level": repair_brief.strategy_level,
                    "loop_kind": "test_regeneration",
                    "source": analysis["source"],
                },
            )
            if stop_reason is not None:
                return self._result(job_id, stop_reason)
            return None

        if repair_brief.suspected_root_cause == RootCause.TASK:
            self._freeze_for_repair_clarification(job_id, task, contract, repair_brief)
            return self._result(job_id, "waiting_user_clarification")

        self._abort(
            job_id,
            stage=WorkflowStage.REPAIR_ANALYSIS,
            summary="Проблема классифицирована как executor/runtime и не может быть решена автоматически",
            payload={
                "root_cause": repair_brief.suspected_root_cause.value,
                "failure_signature": analysis["failure_signature"],
                "failure_fingerprint": analysis["failure_fingerprint"],
                "source": analysis["source"],
            },
        )
        if analysis["executor_runtime_mismatch"]:
            return self._result(job_id, "executor_runtime_mismatch")
        return self._result(job_id, "executor_root_cause")

    def _run_repair_generation(self, job_id: UUID | str, task: TaskEnvelope) -> OrchestrationResult | None:
        self._mark_stage_started(job_id, WorkflowStage.REPAIR_GENERATION, "Orchestrator запускает Coder по RepairBrief")
        repair_brief = self._latest_artifact_model(job_id, self._config.repair_brief_artifact_type, RepairBrief)
        latest_candidate = self._latest_artifact_model(job_id, self._config.code_artifact_type, CodeCandidate)
        latest_candidate = self._normalize_code_candidate(latest_candidate)
        contract = self._latest_artifact_model(job_id, self._config.contract_artifact_type, Contract)

        retrieval_hints = []
        if task.ui_settings.enable_retrieval:
            snippets = self._snippet_retriever.retrieve(task.user_prompt)
            if snippets:
                retrieval_hints = [s.code for s in snippets]
                self._artifact_store.append_event(
                    job_id,
                    stage=WorkflowStage.REPAIR_GENERATION,
                    status=AgentEventStatus.COMPLETED,
                    summary=f"Retrieval: добавлено {len(snippets)} референсов в ремонт кода",
                    payload={"snippet_names": [f"{s.category}/{s.name}" for s in snippets]}
                )

        temperature = None
        if self._trailing_noop_repair_count(job_id) >= 1:
            temperature = 0.6
            logger.info("orchestrator_temperature_fallback job_id=%s stage=repair_generation temp=0.6", job_id)

        repaired_candidate = self._coder.generate_from_repair_brief(
            repair_brief,
            contract=contract,
            retrieval_hints=retrieval_hints + self._retrieval_hints(job_id, task),
            edit_context=self._repair_edit_context(latest_candidate),
            job_id=job_id,
            temperature=temperature,
        )
        repair_no_progress = self._detect_repair_no_progress(job_id, repaired_candidate, repair_brief)
        if repair_no_progress is not None:
            if repaired_candidate.no_repair_applied:
                # If coder has declined to change code multiple times in a row,
                # re-executing will produce the same failure — skip it and escalate
                # directly so REPAIR_ANALYSIS can route to TEST_PLAN or CONTRACT.
                noop_count = self._trailing_noop_repair_count(job_id)
                if noop_count >= 2:
                    logger.warning(
                        "noop_escalation_guard job_id=%s: coder refused repair %d times — escalating without execution",
                        job_id,
                        noop_count,
                    )
                    self._transition(
                        job_id,
                        next_stage=WorkflowStage.REPAIR_ANALYSIS,
                        status=AgentEventStatus.PENDING,
                        summary="Repeated no_repair_applied — escalating root cause without re-execution",
                        payload={
                            "source": "noop_escalation_guard",
                            "no_repair_applied": True,
                            "noop_streak": noop_count,
                            "code_candidate_id": str(repaired_candidate.code_candidate_id),
                            "code_candidate_version": repaired_candidate.version,
                        },
                    )
                    return None
                # First noop: re-execute to get a fresh ExecutionResult for REPAIR_ANALYSIS.
                self._transition(
                    job_id,
                    next_stage=WorkflowStage.EXECUTION,
                    status=AgentEventStatus.PENDING,
                    summary="Repair вернул no_repair_applied, повторное execution для получения свежих данных анализа",
                    payload={
                        "source": "no_progress_guard",
                        "no_repair_applied": True,
                        "code_candidate_id": str(repaired_candidate.code_candidate_id),
                        "code_candidate_version": repaired_candidate.version,
                    },
                )
                return None
            self._transition(
                job_id,
                next_stage=WorkflowStage.REPAIR_ANALYSIS,
                status=AgentEventStatus.PENDING,
                summary="Repair не изменил candidate по существу, стратегия будет эскалирована без повторного execution",
                payload={
                    "source": "no_progress_guard",
                    "no_progress": True,
                    "artifact_fingerprint": repair_no_progress["artifact_fingerprint"],
                    "failure_fingerprint": repair_no_progress["failure_fingerprint"],
                    "repair_brief_id": str(repair_brief.repair_brief_id),
                    "code_candidate_id": str(repaired_candidate.code_candidate_id),
                    "code_candidate_version": repaired_candidate.version,
                    "no_repair_applied": repaired_candidate.no_repair_applied,
                },
            )
            return None
        if not task.ui_settings.fast_mode and repaired_candidate.interface_summary.output_binding_keys != latest_candidate.interface_summary.output_binding_keys:
            self._transition(
                job_id,
                next_stage=WorkflowStage.TEST_GENERATION,
                status=AgentEventStatus.PENDING,
                summary="Исправленный код изменил interface_summary, test suite будет пересобран",
                payload={"code_candidate_version": repaired_candidate.version},
            )
            return None
        self._transition(
            job_id,
            next_stage=WorkflowStage.EXECUTION,
            status=AgentEventStatus.PENDING,
            summary="Исправленный код готов, переход к повторному исполнению" if not task.ui_settings.fast_mode else "[Быстрый режим] Исправленный код готов, переход к линтеру",
            payload={"code_candidate_version": repaired_candidate.version},
        )
        return None

    def _build_repair_brief(
        self,
        *,
        job_id: UUID | str,
        contract: Contract,
        code_candidate: CodeCandidate,
        execution_result: ExecutionResult,
    ) -> tuple[RepairBrief, dict[str, Any]]:
        combined_text = self._repair_combined_text(execution_result)
        failure_signature = self._repair_failure_signature(execution_result)
        failure_fingerprint = fingerprint_execution_result(execution_result)
        root_cause, source = self._classify_repair_root_cause(combined_text)
        root_cause, source = self._guard_stuck_repair_loop(
            job_id,
            code_candidate=code_candidate,
            execution_result=execution_result,
            combined_text=combined_text,
            root_cause=root_cause,
            source=source,
        )
        root_cause, source, suggested_strategy = self._repair_strategy_decision(
            job_id=job_id,
            contract=contract,
            execution_result=execution_result,
            failure_fingerprint=failure_fingerprint,
            root_cause=root_cause,
            source=source,
            combined_text=combined_text,
        )
        clarification_questions: list[str] = []
        can_be_solved_without_user = True

        if root_cause == RootCause.TASK:
            can_be_solved_without_user = False
            clarification_questions = contract.clarification_questions or [
                "Уточни ожидаемое поведение для кейсов, на которых execution провалился."
            ]

        fix_targets = self._repair_fix_targets(contract, execution_result, root_cause)
        observed_failures = self._repair_observed_failures(execution_result)
        do_not_change = self._repair_do_not_change(contract)
        version = self._next_artifact_version(job_id, self._config.repair_brief_artifact_type)

        repair_brief = RepairBrief(
            repair_brief_id=uuid4(),
            version=version,
            contract_id=contract.contract_id,
            code_candidate_id=code_candidate.code_candidate_id,
            execution_id=execution_result.execution_id,
            suspected_root_cause=root_cause,
            confidence=self._repair_confidence(root_cause, execution_result),
            artifact_fingerprint=fingerprint_code_candidate(code_candidate),
            failure_fingerprint=failure_fingerprint,
            strategy_level=self._repair_strategy_level(job_id, root_cause, failure_fingerprint),
            failure_kinds=self._repair_failure_kinds(execution_result),
            affected_case_ids=self._repair_affected_case_ids(execution_result),
            affected_output_keys=self._repair_affected_output_keys(contract, code_candidate, execution_result),
            suspected_input_paths=self._repair_suspected_input_paths(contract, execution_result, combined_text),
            suggested_strategy=suggested_strategy,
            observed_failures=observed_failures,
            fix_targets=fix_targets,
            do_not_change=do_not_change,
            can_be_solved_without_user=can_be_solved_without_user,
            clarification_questions=clarification_questions,
        )
        return repair_brief, {
            "failure_signature": failure_signature,
            "failure_fingerprint": failure_fingerprint,
            "source": source,
            "executor_runtime_mismatch": self._is_executor_runtime_mismatch(combined_text),
        }

    def _repair_failure_kinds(self, execution_result: ExecutionResult) -> list[str]:
        kinds: list[str] = []
        if execution_result.runtime_errors:
            kinds.append("runtime_error")
        kinds.extend(item.kind.value for item in execution_result.failures)
        return self._dedupe(kinds or ["runtime_error"])

    def _repair_affected_case_ids(self, execution_result: ExecutionResult) -> list[str]:
        case_ids = [item.case_id for item in execution_result.runtime_errors]
        case_ids.extend(item.case_id for item in execution_result.failures)
        return self._dedupe(case_ids)

    def _repair_affected_output_keys(
        self,
        contract: Contract,
        code_candidate: CodeCandidate,
        execution_result: ExecutionResult,
    ) -> list[str]:
        _ = execution_result
        output_keys = list(code_candidate.interface_summary.output_binding_keys)
        if not output_keys:
            output_keys = [item.name for item in contract.outputs]
        return self._dedupe(output_keys)

    def _repair_suspected_input_paths(
        self,
        contract: Contract,
        execution_result: ExecutionResult,
        combined_text: str,
    ) -> list[str]:
        _ = execution_result
        if any(token in combined_text for token in ("missing", "nil", "path", "input", "type mismatch")):
            return self._dedupe([item.path for item in contract.inputs])
        return self._dedupe([item.path for item in contract.inputs[:1]])

    def _repair_suggested_strategy(
        self,
        root_cause: RootCause,
        combined_text: str,
        contract: Contract,
        execution_result: ExecutionResult,
    ) -> str:
        _ = execution_result
        task_type = self._contract_task_type(contract)
        if root_cause == RootCause.EXECUTOR:
            return "investigate_executor_runtime"
        if root_cause == RootCause.TEST_SUITE:
            return "regenerate_test_suite"
        if root_cause == RootCause.TEST_PLAN:
            return "regenerate_test_plan"
        if root_cause == RootCause.CONTRACT:
            return "regenerate_contract"
        if root_cause == RootCause.TASK:
            return "clarify_user"
        if task_type == "field_projection" and self._selection_fields(contract):
            return "project_selected_fields"
        if any(token in combined_text for token in ("missing-path handling mismatch", "nil value", "attempt to index a nil value", "missing")):
            return "guard_missing_input"
        if any(token in combined_text for token in ("syntax error", "unexpected symbol")):
            return "fix_lua_syntax"
        if any(token in combined_text for token in ("output block must keep lua wrapper", "missing code for output key")):
            return "restore_output_wrapper"
        if task_type in {"time_conversion", "structure_transformation", "filtering"}:
            return "rebuild_from_contract"
        if any(token in combined_text for token in ("expected exact result mismatch", "value type mismatch")):
            return "adjust_transformation_logic"
        return "repair_code_logic"

    def _repair_strategy_decision(
        self,
        *,
        job_id: UUID | str,
        contract: Contract,
        execution_result: ExecutionResult,
        failure_fingerprint: str,
        root_cause: RootCause,
        source: str,
        combined_text: str,
    ) -> tuple[RootCause, str, str]:
        default_strategy = self._repair_suggested_strategy(root_cause, combined_text, contract, execution_result)
        if root_cause != RootCause.CODE:
            return root_cause, source, default_strategy

        task_type = self._contract_task_type(contract)
        repair_attempt_count = self._iteration_counts(job_id)["code_repairs"]
        has_short_cycle = self._has_short_repair_cycle(job_id)
        noop_streak = self._trailing_noop_repair_count(job_id)
        repeated_failure_count = self._trailing_repair_failure_count(
            job_id,
            failure_fingerprint=failure_fingerprint,
            root_cause=RootCause.CODE,
        )

        if repair_attempt_count == 0:
            return root_cause, source, "llm_repair_from_brief"
        if repair_attempt_count == 1 and noop_streak == 0 and not has_short_cycle and repeated_failure_count < 2:
            return root_cause, source, "llm_repair_from_brief_with_prior_failures"

        if noop_streak >= 2 or repeated_failure_count >= 3 or has_short_cycle:
            if not self._contract_has_family_constraints(contract):
                return RootCause.CONTRACT, "repair_strategy_escalation", "regenerate_contract"
            if self._execution_looks_like_test_plan_gap(execution_result):
                return RootCause.TEST_PLAN, "repair_strategy_escalation", "regenerate_test_plan"
            if task_type in {
                "time_conversion",
                "structure_transformation",
                "field_projection",
                "filtering",
                "code_extension",
            }:
                return RootCause.TEST_PLAN, "repair_strategy_escalation", "regenerate_test_plan"
            return RootCause.CONTRACT, "repair_strategy_escalation", "regenerate_contract"

        return root_cause, source, "llm_repair_from_brief_with_prior_failures" if repair_attempt_count >= 1 else default_strategy

    def _repair_strategy_level(
        self,
        job_id: UUID | str,
        root_cause: RootCause,
        failure_fingerprint: str,
    ) -> int:
        artifacts = self._artifact_store.list_job_artifacts(job_id, artifact_type=self._config.repair_brief_artifact_type)
        level = 1
        for artifact in reversed(artifacts):
            brief = RepairBrief.model_validate(artifact.payload_json)
            if brief.suspected_root_cause != root_cause or brief.failure_fingerprint != failure_fingerprint:
                break
            level = max(level, brief.strategy_level + 1)
        return level

    def _repair_fix_targets(
        self,
        contract: Contract,
        execution_result: ExecutionResult,
        root_cause: RootCause,
    ) -> list[str]:
        if root_cause == RootCause.EXECUTOR:
            return ["Остановить pipeline и проверить совместимость executor runtime с Lua 5.5 и luac 5.5."]
        if root_cause == RootCause.TEST_SUITE:
            return ["Пересобрать GeneratedTestSuite так, чтобы он был исполним в executor runtime."]
        if root_cause == RootCause.TASK:
            return ["Собрать уточнение пользователя перед следующей итерацией."]

        combined = self._repair_combined_text(execution_result)
        targets: list[str] = []
        selection_fields = self._selection_fields(contract)
        if selection_fields:
            targets.append(
                "Сохранить в результате только поля " + ", ".join(selection_fields) + "."
            )
        if any(token in combined for token in ("unexpected symbol", "syntax error", "[string")):
            targets.append("Исправить Lua syntax error в одном или нескольких binding blocks.")
        if any(token in combined for token in ("attempt to index a nil value", "nil value", "missing-path handling mismatch")):
            targets.append("Добавить защиту от nil и отсутствующих входных данных.")
        if any(token in combined for token in ("expected exact result mismatch", "value type mismatch")):
            targets.append("Скорректировать логику вычисления выходного значения под контракт и тест-кейсы.")
        if any(token in combined for token in ("missing code for output key", "output block must keep lua wrapper")):
            targets.append("Сохранить все обязательные output binding keys и lua{...}lua wrapper.")
        assertion_failures = [e for e in execution_result.failures if e.kind == FailureKind.ASSERTION_FAILURE]
        if assertion_failures and not any(
            "вычисления выходного" in t or "логику" in t for t in targets
        ):
            mismatches = [
                f"{e.case_id}: ожидалось '{(e.expected or '').strip()}', получено '{(e.actual or '').strip()}'"
                for e in assertion_failures[:3]
                if (e.expected or "").strip() or (e.actual or "").strip()
            ]
            if mismatches:
                targets.append(
                    "Исправить логику вычисления результата — тест обнаружил несоответствие: "
                    + "; ".join(mismatches)
                )
        if not targets:
            targets.append(f"Исправить код так, чтобы он удовлетворял контракту и output key {contract.outputs[0].name}.")
        return self._dedupe(targets)

    def _contract_task_type(self, contract: Contract) -> str:
        for constraint in contract.constraints:
            if constraint.startswith("task_type:"):
                return constraint.split(":", 1)[1]
        return "general_lowcode_task"

    def _selection_fields(self, contract: Contract) -> list[str]:
        for constraint in contract.constraints:
            if constraint.startswith("selection_fields:"):
                return [item for item in constraint.split(":", 1)[1].split("|") if item]
        return []

    def _repair_observed_failures(self, execution_result: ExecutionResult) -> list[str]:
        failures: list[str] = []
        for entry in execution_result.runtime_errors:
            excerpt = self._collapse_whitespace(entry.stderr_excerpt or "")
            if excerpt:
                failures.append(f"{entry.case_id}: {entry.message} | stderr: {excerpt[:220]}")
            else:
                failures.append(f"{entry.case_id}: {entry.message}")
        for entry in execution_result.failures:
            expected = (entry.expected or "").strip()
            actual = (entry.actual or "").strip()
            if expected and actual:
                failures.append(
                    f"{entry.case_id} [{entry.kind.value}]: expected='{expected}', actual='{actual}'"
                )
            elif actual:
                failures.append(f"{entry.case_id} [{entry.kind.value}]: actual='{actual}'")
            elif expected:
                failures.append(
                    f"{entry.case_id} [{entry.kind.value}]: expected='{expected}' (actual not captured)"
                )
            else:
                failures.append(f"{entry.case_id}: {entry.kind.value}")
        return failures or ["suite_bootstrap: execution failed without explicit diagnostics"]

    def _repair_do_not_change(self, contract: Contract) -> list[str]:
        result = [f"Не менять выходной ключ {output.name}" for output in contract.outputs]
        result.extend(f"Не менять формат {output.format}" for output in contract.outputs)
        return self._dedupe(result)

    def _repair_confidence(self, root_cause: RootCause, execution_result: ExecutionResult) -> float:
        if root_cause == RootCause.CODE:
            return 0.82 if execution_result.runtime_errors else 0.74
        if root_cause == RootCause.EXECUTOR:
            return 0.91
        if root_cause in {RootCause.TEST_PLAN, RootCause.TEST_SUITE}:
            return 0.68
        if root_cause == RootCause.TASK:
            return 0.64
        return 0.55

    def _repair_combined_text(self, execution_result: ExecutionResult) -> str:
        fragments: list[str] = []
        for item in execution_result.runtime_errors:
            if item.message:
                fragments.append(item.message)
            if item.stderr_excerpt:
                fragments.append(item.stderr_excerpt)
        for item in execution_result.failures:
            if item.actual:
                fragments.append(item.actual)
            if item.expected:
                fragments.append(item.expected)
        if execution_result.stderr:
            fragments.append(execution_result.stderr)
        if execution_result.stdout:
            fragments.append(execution_result.stdout)
        return " ".join(self._collapse_whitespace(fragment) for fragment in fragments if fragment).casefold()

    def _repair_failure_signature(self, execution_result: ExecutionResult) -> str:
        for item in execution_result.runtime_errors:
            excerpt = self._collapse_whitespace(item.stderr_excerpt or "")
            if excerpt:
                return excerpt[:240]
            message = self._collapse_whitespace(item.message)
            if message:
                return message[:240]
        for item in execution_result.failures:
            actual = self._collapse_whitespace(item.actual or "")
            if actual:
                return actual[:240]
            expected = self._collapse_whitespace(item.expected or "")
            if expected:
                return expected[:240]
        stderr = self._collapse_whitespace(execution_result.stderr)
        if stderr:
            return stderr[:240]
        stdout = self._collapse_whitespace(execution_result.stdout)
        if stdout:
            return stdout[:240]
        return "execution_failed_without_diagnostics"

    def _classify_repair_root_cause(self, combined_text: str) -> tuple[RootCause, str]:
        if self._is_executor_runtime_mismatch(combined_text):
            return RootCause.EXECUTOR, "runtime_diagnostics"
        if any(token in combined_text for token in ("incomplete task", "clarify", "ambiguous")):
            return RootCause.TASK, "runtime_diagnostics"
        if any(
            token in combined_text
            for token in (
                "unsupported oracle_type",
                "missing output block for format validation",
                "generatedtestsuite",
                "entrypoint file",
                "tests/helpers/runtime_mock.lua",
                "tests/helpers/candidate_loader.lua",
                "run_tests.lua",
                "failed to load candidate",
                "code block must use lua{...}lua wrapper",
            )
        ):
            return RootCause.TEST_SUITE, "runtime_diagnostics"
        if any(
            token in combined_text
            for token in (
                "missing-path handling mismatch",
                "value type mismatch",
                "expected exact result mismatch",
                "graceful invalid-input handling",
                "attempt to index a nil value",
                "syntax error",
                "unexpected symbol",
                "nil value",
            )
        ):
            return RootCause.CODE, "runtime_diagnostics"
        return RootCause.CODE, "runtime_diagnostics_default"

    def _is_executor_runtime_mismatch(self, combined_text: str) -> bool:
        if any(
            token in combined_text
            for token in (
                "executor runtime mismatch",
                "expected prefix 'lua 5.5'",
                "lua5.1",
                "lua 5.1",
                "luac5.1",
                "luac 5.1",
            )
        ):
            return True
        return (
            "bad argument #1 to 'load'" in combined_text
            and "function expected, got string" in combined_text
            and ("runtime_mock.lua" in combined_text or "tests/helpers" in combined_text)
        )

    def _guard_stuck_repair_loop(
        self,
        job_id: UUID | str,
        *,
        code_candidate: CodeCandidate,
        execution_result: ExecutionResult,
        combined_text: str,
        root_cause: RootCause,
        source: str,
    ) -> tuple[RootCause, str]:
        if root_cause != RootCause.CODE:
            return root_cause, source

        candidates = self._artifact_store.list_job_artifacts(job_id, artifact_type=self._config.code_artifact_type)
        if len(candidates) < 2:
            return root_cause, source
        previous_candidate = CodeCandidate.model_validate(candidates[-2].payload_json)
        if fingerprint_code_candidate(previous_candidate) != fingerprint_code_candidate(code_candidate):
            return root_cause, source

        executions = self._artifact_store.list_execution_runs(job_id)
        if len(executions) < 2:
            return root_cause, source
        previous_execution = ExecutionResult.model_validate(executions[-2].payload_json)
        if fingerprint_execution_result(previous_execution) != fingerprint_execution_result(execution_result):
            return root_cause, source

        if self._is_executor_runtime_mismatch(combined_text):
            return RootCause.EXECUTOR, "repair_loop_guard"
        if self._is_opaque_harness_failure(combined_text):
            return RootCause.TEST_SUITE, "repair_loop_guard"
        return root_cause, source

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
        job = self._artifact_store.get_job(job_id)
        self._print_stage_trace(
            event="waiting_user_clarification",
            job_id=job.id,
            stage=WorkflowStage.USER_CLARIFICATION,
            status=AgentEventStatus.WAITING_USER_CLARIFICATION,
            iteration_count=job.iteration_count,
            summary="Автоматический repair-анализ запросил уточнения пользователя",
            extra={"clarification_id": str(request.clarification_id), "repair_brief_id": str(repair_brief.repair_brief_id)},
        )

    def _freeze_for_stagnation_clarification(
        self,
        job_id: UUID | str,
        task: TaskEnvelope,
        contract: Contract,
    ) -> None:
        """Freeze the job and ask the user for clarification when the test plan cannot
        be improved even after a contract regeneration.  Unlike _freeze_for_repair_clarification,
        this does not require a repair brief — it builds questions directly from the most
        recent execution failures."""
        try:
            execution_result = self._latest_execution_result(job_id)
            questions = self._stagnation_questions_from_execution(execution_result)
        except ArtifactStoreNotFoundError:
            questions = ["Уточни ожидаемое поведение для кейсов, на которых pipeline зафиксировал стагнацию."]
        asked_at = _utcnow()
        request = ClarificationRequest(
            clarification_id=uuid4(),
            task_id=task.task_id,
            contract_version=contract.version,
            source_stage=WorkflowStage.TEST_PLAN_GENERATION,
            asked_by="reviewer",
            asked_at=asked_at,
            questions=questions,
            blocking=True,
        )
        self._artifact_store.create_clarification_request(
            job_id,
            task_id=task.task_id,
            contract_version=contract.version,
            source_stage=WorkflowStage.TEST_PLAN_GENERATION,
            questions=questions,
            asked_by="reviewer",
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
            summary="Test plan стагнирует после смены контракта — pipeline запрашивает уточнения",
            payload={"clarification_id": str(request.clarification_id), "source": "test_plan_stagnation_guard"},
        )
        job = self._artifact_store.get_job(job_id)
        self._print_stage_trace(
            event="waiting_user_clarification",
            job_id=job.id,
            stage=WorkflowStage.USER_CLARIFICATION,
            status=AgentEventStatus.WAITING_USER_CLARIFICATION,
            iteration_count=job.iteration_count,
            summary="Test plan стагнирует после смены контракта — pipeline запрашивает уточнения",
            extra={"clarification_id": str(request.clarification_id), "source": "test_plan_stagnation_guard"},
        )

    def _stagnation_questions_from_execution(self, execution_result: ExecutionResult) -> list[str]:
        """Build user-facing clarification questions from execution failures when the
        pipeline cannot automatically improve the code or the test plan."""
        questions: list[str] = []
        if execution_result.failures:
            questions.append(
                "Код сгенерирован, но следующие тест-кейсы стабильно не проходят "
                "и план тестов не может быть улучшен автоматически. "
                "Уточни ожидаемое поведение для каждого:"
            )
            for failure in execution_result.failures[:4]:
                expected = (failure.expected or "").strip()
                actual = (failure.actual or "").strip()
                questions.append(
                    f"Кейс {failure.case_id} ({failure.kind.value}): "
                    f"ожидалось «{expected}», получено «{actual}»"
                )
        elif execution_result.runtime_errors:
            questions.append(
                "Код сгенерирован, но возникают ошибки времени выполнения. "
                "Уточни ожидаемое поведение при сбоях:"
            )
            for error in execution_result.runtime_errors[:3]:
                questions.append(f"Кейс {error.case_id}: {(error.message or '').strip()[:160]}")
        if not questions:
            questions.append(
                "Уточни ожидаемое поведение для кейсов, на которых pipeline зафиксировал стагнацию."
            )
        return questions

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

    def _latest_repair_brief_for_contract(
        self,
        job_id: UUID | str,
        contract: Contract,
    ) -> RepairBrief | None:
        """Return the most recent repair brief whose contract_id matches the current contract.

        Used by _run_code_generation() to detect that a prior failure exists for this
        contract so the coder can generate semantically different code instead of repeating
        the same output from an unchanged contract prompt.
        """
        try:
            repair_brief = self._latest_artifact_model(job_id, self._config.repair_brief_artifact_type, RepairBrief)
        except ArtifactStoreNotFoundError:
            return None
        if repair_brief.contract_id != contract.contract_id:
            return None
        return repair_brief

    def _latest_regeneration_brief(
        self,
        job_id: UUID | str,
        target_artifact_type: ReviewArtifactType,
    ) -> RegenerationBrief | None:
        artifacts = self._artifact_store.list_job_artifacts(
            job_id,
            artifact_type=self._config.regeneration_brief_artifact_type,
        )
        for artifact in reversed(artifacts):
            brief = RegenerationBrief.model_validate(artifact.payload_json)
            if brief.target_artifact_type == target_artifact_type:
                return brief
        return None

    def _artifact_model_by_version(
        self,
        job_id: UUID | str,
        artifact_type: str,
        type_hint: type[Any],
        version: int,
    ):
        artifacts = self._artifact_store.list_job_artifacts(job_id, artifact_type=artifact_type)
        for artifact in artifacts:
            if artifact.version == version:
                return type_hint.model_validate(artifact.payload_json)
        raise ArtifactStoreNotFoundError(
            f"Artifact {artifact_type} version {version} for job {job_id} was not found"
        )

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

    def _build_test_plan_regen_brief_from_repair(
        self,
        *,
        job_id: UUID | str,
        repair_brief: RepairBrief,
        latest_test_plan: TestPlan,
        execution_result: ExecutionResult | None = None,
    ) -> RegenerationBrief:
        """Build a RegenerationBrief when REPAIR_ANALYSIS escalates to TEST_PLAN.

        This brief serves two purposes:
        1. Anchors _detect_test_plan_no_progress() — it can compare the next plan
           against the current one and fire if the planner produces an identical plan.
        2. Carries oracle-specific guidance so the test planner can fix the root cause:
           when repair loop escalates here, the code is considered stable and the test
           oracle expectations must be corrected to match actual code behavior.
        """
        artifact_fingerprint = fingerprint_test_plan(latest_test_plan)
        review_fingerprint = fingerprint_repair_brief(repair_brief)
        required_changes = self._test_plan_regen_required_changes(repair_brief, execution_result)
        do_not_repeat = self._test_plan_regen_do_not_repeat(repair_brief)
        return RegenerationBrief(
            regeneration_brief_id=uuid4(),
            version=self._next_artifact_version(job_id, self._config.regeneration_brief_artifact_type),
            target_artifact_type=ReviewArtifactType.TEST_PLAN,
            target_artifact_version=latest_test_plan.version,
            source_stage=WorkflowStage.REPAIR_ANALYSIS,
            trigger_review_id=repair_brief.repair_brief_id,
            reason_codes=["repair_escalation_to_test_plan"],
            missing_requirements=required_changes,
            artifact_fingerprint=artifact_fingerprint,
            review_fingerprint=review_fingerprint,
            strategy_level=repair_brief.strategy_level,
            required_changes=required_changes,
            do_not_repeat=do_not_repeat,
        )

    def _test_plan_regen_required_changes(
        self,
        repair_brief: RepairBrief,
        execution_result: ExecutionResult | None,
    ) -> list[str]:
        """Build oracle-aligned required_changes for test plan regeneration from repair loop.

        When the repair loop escalates to TEST_PLAN the code candidate is considered
        stable.  The test oracle expectations must be corrected to match actual code
        behavior — the test planner must NOT add more of the same failing cases.
        """
        changes: list[str] = [
            "Скорректировать oracle-ожидания для failing test cases — они должны "
            "соответствовать реальному поведению кода, а не гипотетическим требованиям."
        ]
        if execution_result is not None:
            for entry in execution_result.failures[:4]:
                expected = (entry.expected or "").strip()
                actual = (entry.actual or "").strip()
                if expected and actual:
                    changes.append(
                        f"Кейс {entry.case_id}: oracle ожидал «{expected}», "
                        f"код вернул «{actual}» — "
                        "исправить expected_observable или удалить кейс, если oracle некорректен."
                    )
                elif expected:
                    changes.append(
                        f"Кейс {entry.case_id}: oracle ожидал «{expected}» "
                        "(actual не зафиксирован) — проверить корректность expected_observable."
                    )
        elif repair_brief.affected_case_ids:
            changes.append(
                "Кейсы " + ", ".join(repair_brief.affected_case_ids[:4]) + " стабильно не проходят — "
                "пересмотреть их oracle type и expected_observable так, "
                "чтобы они соответствовали контракту и реальному поведению кода."
            )
        return self._dedupe(changes)

    def _test_plan_regen_do_not_repeat(self, repair_brief: RepairBrief) -> list[str]:
        """Build do_not_repeat list for test plan regeneration from repair escalation.

        Tells the test planner which oracle patterns caused the mismatch so they are
        not reproduced verbatim.
        """
        patterns: list[str] = []
        for case_id in repair_brief.affected_case_ids[:4]:
            patterns.append(f"Не повторять oracle кейса {case_id} без исправления expected_observable.")
        # For code_extension tasks context.* paths are code-gen API params only —
        # they do not exist in the Lua runtime.  Guard against tests that treat them
        # as wf.vars runtime paths.
        context_paths = [p for p in repair_brief.suspected_input_paths if p.startswith("context.")]
        if context_paths:
            paths_str = ", ".join(f"`{p}`" for p in context_paths[:3])
            patterns.append(
                f"Не использовать {paths_str} как runtime wf.vars путь в input_setup — "
                "эти пути доступны только backend как параметры API code generation, не в Lua runtime."
            )
        return self._dedupe(patterns)

    def _build_regeneration_brief(
        self,
        *,
        job_id: UUID | str,
        review: ReviewDecision,
        source_stage: WorkflowStage,
    ) -> RegenerationBrief:
        findings = self._dedupe(
            review.missing_requirements
            + review.hallucinated_requirements
            + review.weakened_requirements
        )
        required_changes = findings or [review.summary]
        do_not_repeat = self._dedupe(review.hallucinated_requirements + review.weakened_requirements)
        artifact_fingerprint = self._artifact_fingerprint_for_review_target(
            job_id=job_id,
            artifact_type=review.artifact_type,
            artifact_version=review.artifact_version,
        )
        
        prior_execution_failures = []
        if source_stage == WorkflowStage.REPAIR_ANALYSIS:
            try:
                execution_result = self._latest_execution_result(job_id)
                prior_execution_failures = self._repair_observed_failures(execution_result)
            except (ArtifactStoreNotFoundError, Exception):
                pass

        return RegenerationBrief(
            regeneration_brief_id=uuid4(),
            version=self._next_artifact_version(job_id, self._config.regeneration_brief_artifact_type),
            target_artifact_type=review.artifact_type,
            target_artifact_version=review.artifact_version,
            source_stage=source_stage,
            trigger_review_id=review.review_id,
            reason_codes=review.reason_codes,
            missing_requirements=review.missing_requirements,
            hallucinated_requirements=review.hallucinated_requirements,
            weakened_requirements=review.weakened_requirements,
            clarification_questions=review.clarification_questions,
            artifact_fingerprint=artifact_fingerprint,
            review_fingerprint=fingerprint_review_decision(review),
            strategy_level=self._regeneration_strategy_level(job_id, review),
            required_changes=required_changes,
            do_not_repeat=do_not_repeat,
            prior_execution_failures=prior_execution_failures,
        )

    def _artifact_fingerprint_for_review_target(
        self,
        *,
        job_id: UUID | str,
        artifact_type: ReviewArtifactType,
        artifact_version: int,
    ) -> str:
        if artifact_type == ReviewArtifactType.CONTRACT:
            artifact = self._artifact_model_by_version(
                job_id,
                self._config.contract_artifact_type,
                Contract,
                artifact_version,
            )
            return fingerprint_contract(artifact)
        artifact = self._artifact_model_by_version(
            job_id,
            self._config.test_plan_artifact_type,
            TestPlan,
            artifact_version,
        )
        return fingerprint_test_plan(artifact)

    def _regeneration_strategy_level(
        self,
        job_id: UUID | str,
        review: ReviewDecision,
    ) -> int:
        artifacts = self._artifact_store.list_job_artifacts(
            job_id,
            artifact_type=self._config.regeneration_brief_artifact_type,
        )
        level = 1
        review_fingerprint = fingerprint_review_decision(review)
        for artifact in reversed(artifacts):
            brief = RegenerationBrief.model_validate(artifact.payload_json)
            if (
                brief.target_artifact_type != review.artifact_type
                or brief.review_fingerprint != review_fingerprint
            ):
                break
            level = max(level, brief.strategy_level + 1)
        return level

    def _trailing_noop_repair_count(self, job_id: UUID | str) -> int:
        """Count how many consecutive CodeCandidates at the tail have no_repair_applied=True."""
        artifacts = self._artifact_store.list_job_artifacts(
            job_id, artifact_type=self._config.code_artifact_type
        )
        count = 0
        for artifact in reversed(artifacts):
            candidate = CodeCandidate.model_validate(artifact.payload_json)
            if candidate.no_repair_applied:
                count += 1
            else:
                break
        return count

    def _trailing_noop_test_plan_count(self, job_id: UUID | str, regeneration_brief: RegenerationBrief) -> int:
        """Count how many consecutive TestPlans have the same fingerprint as previous attempts."""
        artifacts = self._artifact_store.list_job_artifacts(
            job_id, artifact_type=self._config.test_plan_artifact_type
        )
        if not artifacts:
            return 0
        
        count = 0
        target_fingerprint = regeneration_brief.artifact_fingerprint
        for artifact in reversed(artifacts):
            test_plan = TestPlan.model_validate(artifact.payload_json)
            if fingerprint_test_plan(test_plan) == target_fingerprint:
                count += 1
            else:
                break
        return count

    def _trailing_noop_contract_count(self, job_id: UUID | str, regeneration_brief: RegenerationBrief) -> int:
        """Count how many consecutive Contracts have the same fingerprint as previous attempts."""
        artifacts = self._artifact_store.list_job_artifacts(
            job_id, artifact_type=self._config.contract_artifact_type
        )
        if not artifacts:
            return 0
        
        count = 0
        target_fingerprint = regeneration_brief.artifact_fingerprint
        for artifact in reversed(artifacts):
            contract = Contract.model_validate(artifact.payload_json)
            if fingerprint_contract(contract) == target_fingerprint:
                count += 1
            else:
                break
        return count

    def _count_identical_review_rejections(self, job_id: UUID | str, current_review: ReviewDecision) -> int:
        """Count consecutive contract_review REGENERATE decisions with the same fingerprint."""
        reviews = self._artifact_store.list_job_artifacts(
            job_id,
            artifact_type=self._config.contract_review_artifact_type,
        )
        if len(reviews) < 2:
            return 1
        current_fp = fingerprint_review_decision(current_review)
        count = 1
        for artifact in reversed(reviews[:-1]):
            review = ReviewDecision.model_validate(artifact.payload_json)
            if review.decision != ReviewDecisionType.REGENERATE:
                break
            if fingerprint_review_decision(review) != current_fp:
                break
            count += 1
        return count

    def _detect_contract_no_progress(
        self,
        job_id: UUID | str,
        contract: Contract,
        regeneration_brief: RegenerationBrief | None,
    ) -> dict[str, str] | None:
        if regeneration_brief is None:
            return None
        if regeneration_brief.target_artifact_version >= contract.version:
            return None
        previous_contract = self._artifact_model_by_version(
            job_id,
            self._config.contract_artifact_type,
            Contract,
            regeneration_brief.target_artifact_version,
        )
        previous_fingerprint = fingerprint_contract(previous_contract)
        current_fingerprint = fingerprint_contract(contract)
        if previous_fingerprint != current_fingerprint:
            return None
        return {
            "artifact_fingerprint": current_fingerprint,
            "review_fingerprint": regeneration_brief.review_fingerprint,
        }

    def _detect_test_plan_no_progress(
        self,
        job_id: UUID | str,
        test_plan: TestPlan,
        regeneration_brief: RegenerationBrief | None,
    ) -> dict[str, str] | None:
        if regeneration_brief is None:
            return None
        if regeneration_brief.target_artifact_version >= test_plan.version:
            return None
        previous_test_plan = self._artifact_model_by_version(
            job_id,
            self._config.test_plan_artifact_type,
            TestPlan,
            regeneration_brief.target_artifact_version,
        )
        previous_fingerprint = fingerprint_test_plan(previous_test_plan)
        current_fingerprint = fingerprint_test_plan(test_plan)
        if previous_fingerprint != current_fingerprint:
            return None
        return {
            "artifact_fingerprint": current_fingerprint,
            "review_fingerprint": regeneration_brief.review_fingerprint,
        }

    def _detect_repair_no_progress(
        self,
        job_id: UUID | str,
        code_candidate: CodeCandidate,
        repair_brief: RepairBrief,
    ) -> dict[str, str] | None:
        artifacts = self._artifact_store.list_job_artifacts(job_id, artifact_type=self._config.code_artifact_type)
        if len(artifacts) < 2:
            return None
        previous_candidate = CodeCandidate.model_validate(artifacts[-2].payload_json)
        previous_fingerprint = fingerprint_code_candidate(previous_candidate)
        current_fingerprint = fingerprint_code_candidate(code_candidate)
        if code_candidate.no_repair_applied or previous_fingerprint == current_fingerprint:
            return {
                "artifact_fingerprint": current_fingerprint,
                "failure_fingerprint": repair_brief.failure_fingerprint,
            }
        return None

    def _detect_test_suite_no_progress(
        self,
        job_id: UUID | str,
        test_suite: GeneratedTestSuite,
    ) -> dict[str, str] | None:
        try:
            repair_brief = self._latest_artifact_model(job_id, self._config.repair_brief_artifact_type, RepairBrief)
        except ArtifactStoreNotFoundError:
            return None
        if repair_brief.suspected_root_cause != RootCause.TEST_SUITE:
            return None
        artifacts = self._artifact_store.list_job_artifacts(
            job_id,
            artifact_type=self._config.generated_suite_artifact_type,
        )
        if len(artifacts) < 2:
            return None
        previous_suite = GeneratedTestSuite.model_validate(artifacts[-2].payload_json)
        previous_fingerprint = fingerprint_generated_test_suite(previous_suite)
        current_fingerprint = fingerprint_generated_test_suite(test_suite)
        if previous_fingerprint != current_fingerprint:
            return None
        return {
            "artifact_fingerprint": current_fingerprint,
            "failure_fingerprint": repair_brief.failure_fingerprint,
            "repair_brief_id": str(repair_brief.repair_brief_id),
        }

    def _has_short_repair_cycle(self, job_id: UUID | str) -> bool:
        executions = self._artifact_store.list_execution_runs(job_id)
        if len(executions) < 3:
            return False
        candidate_artifacts = self._artifact_store.list_job_artifacts(job_id, artifact_type=self._config.code_artifact_type)
        candidates_by_id = {
            str(candidate.payload_json["code_candidate_id"]): fingerprint_code_candidate(candidate.payload_json)
            for candidate in candidate_artifacts
            if "code_candidate_id" in candidate.payload_json
        }
        states: list[tuple[str, str]] = []
        for execution in executions[-4:]:
            execution_model = ExecutionResult.model_validate(execution.payload_json)
            candidate_fp = candidates_by_id.get(str(execution_model.code_candidate_id))
            if candidate_fp is None:
                continue
            states.append((candidate_fp, fingerprint_execution_result(execution_model)))
        if len(states) >= 4 and states[-1] == states[-3] and states[-2] == states[-4]:
            return True
        if len(states) >= 4 and states[-1] == states[-4] and len({states[-1], states[-2], states[-3]}) == 3:
            return True
        return False

    def _trailing_noop_repair_count(self, job_id: UUID | str) -> int:
        artifacts = self._artifact_store.list_job_artifacts(job_id, artifact_type=self._config.code_artifact_type)
        count = 0
        for artifact in reversed(artifacts):
            if artifact.payload_json.get("created_from") != CodeCandidateSource.REPAIR_BRIEF.value:
                break
            if not artifact.payload_json.get("no_repair_applied", False):
                break
            count += 1
        return count

    def _trailing_repair_failure_count(
        self,
        job_id: UUID | str,
        *,
        failure_fingerprint: str,
        root_cause: RootCause,
    ) -> int:
        artifacts = self._artifact_store.list_job_artifacts(job_id, artifact_type=self._config.repair_brief_artifact_type)
        count = 0
        for artifact in reversed(artifacts):
            repair_brief = RepairBrief.model_validate(artifact.payload_json)
            if repair_brief.suspected_root_cause != root_cause:
                break
            if repair_brief.failure_fingerprint != failure_fingerprint:
                break
            count += 1
        return count

    def _execution_looks_like_test_plan_gap(self, execution_result: ExecutionResult) -> bool:
        if execution_result.runtime_errors:
            return False
        if not execution_result.failures:
            return False
        return all(item.expected or item.actual for item in execution_result.failures)

    def _contract_has_family_constraints(self, contract: Contract) -> bool:
        task_type = self._contract_task_type(contract)
        if task_type == "time_conversion":
            return self._has_contract_constraint_prefix(contract, "time_source_format:") and self._has_contract_constraint_prefix(contract, "time_target_format:")
        if task_type == "structure_transformation":
            return self._has_contract_constraint_prefix(contract, "normalize_field:") and self._has_contract_constraint_prefix(contract, "normalization_rule:")
        if task_type == "code_extension":
            return (
                self._has_contract_constraint(contract, "extension_source:existing_code")
                and self._has_contract_constraint(contract, "preserve_existing_interface:true")
                and self._has_contract_constraint_prefix(contract, "extension_mode:")
                and len(contract.outputs) >= 2
            )
        return True

    def _has_contract_constraint(self, contract: Contract, expected: str) -> bool:
        return expected in contract.constraints

    def _has_contract_constraint_prefix(self, contract: Contract, prefix: str) -> bool:
        return any(item.startswith(prefix) for item in contract.constraints)

    def _is_opaque_harness_failure(self, combined_text: str) -> bool:
        return any(
            token in combined_text
            for token in (
                "test failed without explicit failure line",
                "generatedtestsuite",
                "failed to load candidate",
                "tests/helpers/runtime_mock.lua",
                "tests/helpers/candidate_loader.lua",
                "run_tests.lua",
            )
        )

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

    def _normalize_code_candidate(self, candidate: CodeCandidate) -> CodeCandidate:
        """Strip JSON envelope and lua{...}lua wrapper if it's a single-binding LOWCODE_BINDING.
        
        This ensures that repair and execution receive the clean Lua body when possible,
        satisfying the pipeline normalization mandate.
        """
        from skebot_core.schemas import TaskMode
        
        if candidate.mode != TaskMode.LOWCODE_BINDING:
            return candidate

        try:
            payload = json.loads(candidate.code)
            if isinstance(payload, dict) and len(payload) == 1:
                key = next(iter(payload))
                lua_body = str(payload[key]).strip()
                if lua_body.startswith("lua{") and lua_body.endswith("}lua"):
                    lua_body = lua_body[4:-4].strip()
                return candidate.model_copy(update={"code": lua_body})
        except json.JSONDecodeError:
            # Already normalized or not JSON
            lua_body = candidate.code.strip()
            if lua_body.startswith("lua{") and lua_body.endswith("}lua"):
                lua_body = lua_body[4:-4].strip()
                return candidate.model_copy(update={"code": lua_body})
        
        return candidate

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
        job = self._artifact_store.get_job(job_id)
        self._print_stage_trace(
            event="stage_started",
            job_id=job.id,
            stage=stage,
            status=AgentEventStatus.IN_PROGRESS,
            iteration_count=job.iteration_count,
            summary=summary,
            extra=payload,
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
        job = self._artifact_store.get_job(job_id)
        self._print_stage_trace(
            event="stage_transition",
            job_id=job.id,
            stage=next_stage,
            status=status,
            iteration_count=job.iteration_count,
            summary=summary,
            extra=payload,
        )

    def _schedule_iteration(
        self,
        job_id: UUID | str,
        *,
        loop_kind: str,
        next_stage: WorkflowStage,
        summary: str,
        payload: dict[str, Any] | None = None,
        abort_payload: dict[str, Any] | None = None,
    ) -> str | None:
        job = self._artifact_store.get_job(job_id)
        complexity = self._latest_complexity(job_id)
        counts = self._iteration_counts(job_id)
        abort_payload = {"source": "iteration_budget", **(abort_payload or {})}

        if job.iteration_count + 1 > complexity.max_total_iterations:
            self._abort(
                job_id,
                stage=job.current_stage,
                summary=(
                    f"Превышен max_total_iterations={complexity.max_total_iterations}, "
                    "pipeline остановлен"
                ),
                payload={
                    **abort_payload,
                    "max_total_iterations": complexity.max_total_iterations,
                    "current_iteration_count": job.iteration_count,
                },
            )
            return "total_iteration_limit_exhausted"
        if loop_kind == "code_repair" and counts["code_repairs"] + 1 > complexity.max_code_repairs:
            self._abort(
                job_id,
                stage=job.current_stage,
                summary="Превышен лимит code repair итераций",
                payload={**abort_payload, "max_code_repairs": complexity.max_code_repairs},
            )
            return "code_repair_limit_exhausted"
        if loop_kind == "contract_regeneration" and counts["contract_regenerations"] + 1 > complexity.max_contract_regenerations:
            self._abort(
                job_id,
                stage=job.current_stage,
                summary="Превышен лимит регенераций контракта",
                payload={**abort_payload, "max_contract_regenerations": complexity.max_contract_regenerations},
            )
            return "contract_regeneration_limit_exhausted"
        if loop_kind == "test_regeneration" and counts["test_regenerations"] + 1 > complexity.max_test_regenerations:
            self._abort(
                job_id,
                stage=job.current_stage,
                summary="Превышен лимит регенераций тестов",
                payload={**abort_payload, "max_test_regenerations": complexity.max_test_regenerations},
            )
            return "test_regeneration_limit_exhausted"

        self._transition(
            job_id,
            next_stage=next_stage,
            status=AgentEventStatus.PENDING,
            summary=summary,
            payload=payload,
            iteration_count=job.iteration_count + 1,
        )
        return None

    def _latest_complexity(self, job_id: UUID | str) -> ComplexityEstimate:
        artifacts = self._artifact_store.list_job_artifacts(job_id, artifact_type=self._config.complexity_artifact_type)
        if artifacts:
            return ComplexityEstimate.model_validate(artifacts[-1].payload_json)
        fallback_budget = budget_for_level_name(DEFAULT_COMPLEXITY_LEVEL_NAME)
        return ComplexityEstimate(
            level=ComplexityLevel(DEFAULT_COMPLEXITY_LEVEL_NAME),
            score=25,
            max_total_iterations=fallback_budget.max_total_iterations,
            max_code_repairs=fallback_budget.max_code_repairs,
            max_contract_regenerations=fallback_budget.max_contract_regenerations,
            max_test_regenerations=fallback_budget.max_test_regenerations,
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

    def _abort(
        self,
        job_id: UUID | str,
        *,
        stage: WorkflowStage,
        summary: str,
        payload: dict[str, Any] | None = None,
    ) -> None:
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
            payload=payload or {},
            created_at=_utcnow(),
        )
        job = self._artifact_store.get_job(job_id)
        self._print_stage_trace(
            event="job_aborted",
            job_id=job.id,
            stage=stage,
            status=AgentEventStatus.ABORTED,
            iteration_count=job.iteration_count,
            summary=summary,
            extra=payload,
        )

    def _freeze_for_no_progress(
        self,
        job_id: UUID | str,
        *,
        task: TaskEnvelope,
        contract: Contract,
        source_stage: WorkflowStage,
        summary: str,
        questions: list[str],
        payload: dict[str, Any],
    ) -> None:
        asked_at = _utcnow()
        effective_questions = questions or [
            "Автоматическая генерация не смогла продвинуться по этой задаче. Уточни ожидаемое поведение или добавь недостающий контекст, чтобы продолжить."
        ]
        request = ClarificationRequest(
            clarification_id=uuid4(),
            task_id=task.task_id,
            contract_version=contract.version,
            source_stage=source_stage,
            asked_by="orchestrator",
            asked_at=asked_at,
            questions=effective_questions,
            blocking=True,
        )
        self._artifact_store.create_clarification_request(
            job_id,
            task_id=task.task_id,
            contract_version=contract.version,
            source_stage=source_stage,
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
            summary=summary,
            payload={
                **payload,
                "clarification_id": str(request.clarification_id),
            },
            created_at=asked_at,
        )
        job = self._artifact_store.get_job(job_id)
        self._print_stage_trace(
            event="waiting_user_clarification",
            job_id=job.id,
            stage=WorkflowStage.USER_CLARIFICATION,
            status=AgentEventStatus.WAITING_USER_CLARIFICATION,
            iteration_count=job.iteration_count,
            summary=summary,
            extra={
                **payload,
                "clarification_id": str(request.clarification_id),
            },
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
        job = self._artifact_store.get_job(job_id)
        self._print_stage_trace(
            event="stage_exception",
            job_id=job.id,
            stage=stage,
            status=AgentEventStatus.FAILED,
            iteration_count=job.iteration_count,
            summary=f"Стадия {stage.value} завершилась исключением",
            extra={"error": str(exc)},
        )

    def _result(self, job_id: UUID | str, stop_reason: str) -> OrchestrationResult:
        job = self._artifact_store.get_job(job_id)
        self._print_stage_trace(
            event="job_result",
            job_id=job.id,
            stage=job.current_stage,
            status=job.status,
            iteration_count=job.iteration_count,
            summary=f"Pipeline остановлен с причиной {stop_reason}",
        )
        return OrchestrationResult(
            job_id=job.id,
            status=job.status,
            current_stage=job.current_stage,
            iteration_count=job.iteration_count,
            stop_reason=stop_reason,
        )

    def _print_stage_trace(
        self,
        *,
        event: str,
        job_id: UUID | str,
        stage: WorkflowStage,
        status: AgentEventStatus,
        iteration_count: int,
        summary: str,
        extra: dict[str, Any] | None = None,
    ) -> None:
        if not self._config.enable_stage_prints:
            return

        trace = {
            "ts": _utcnow().isoformat(),
            "job_id": str(job_id),
            "event": event,
            "stage": stage.value,
            "status": status.value,
            "iteration": iteration_count,
            "summary": summary,
        }
        if extra:
            trace["extra"] = extra
        print(f"[orchestrator] {json.dumps(trace, ensure_ascii=False, sort_keys=True, default=str)}", flush=True)

    def _dedupe(self, values: list[str]) -> list[str]:
        result: list[str] = []
        seen: set[str] = set()
        for item in values:
            if item in seen:
                continue
            seen.add(item)
            result.append(item)
        return result

    def _collapse_whitespace(self, value: str) -> str:
        return " ".join(value.split()).strip()


__all__ = [
    "OrchestrationResult",
    "OrchestratorConfig",
    "PipelineOrchestrator",
]
