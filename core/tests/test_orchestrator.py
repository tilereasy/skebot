from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from executor.runtime import ExecuteRequest, ExecutorConfig, ExecutorService
from skebot_core.artifact_store import ArtifactStoreConfig, SQLiteArtifactStore
from skebot_core.coder import Coder
from skebot_core.contract_builder import ContractBuilder
from skebot_core.contract_reviewer import ContractReviewer
from skebot_core.llm_adapter import GenerationSettings, LLMRequestError
from skebot_core.orchestrator import PipelineOrchestrator
from skebot_core.schemas import (
    AgentEventStatus,
    CODE_CANDIDATE_EXAMPLE,
    COMPLEXITY_ESTIMATE_EXAMPLE,
    CONTRACT_EXAMPLE,
    REVIEW_DECISION_EXAMPLE,
    TASK_ENVELOPE_EXAMPLE,
    TEST_PLAN_EXAMPLE,
    CodeCandidate,
    CodeCandidateSource,
    ComplexityEstimate,
    ComplexityLevel,
    Contract,
    ExecutionResult,
    ExecutionStatus,
    FailureKind,
    InterfaceSummary,
    RepairBrief,
    ReviewArtifactType,
    ReviewDecision,
    ReviewDecisionType,
    RootCause,
    RuntimeErrorEntry,
    TaskEnvelope,
    TestPlan,
    WorkflowStage,
)
from skebot_core.test_plan_reviewer import TestPlanReviewer
from skebot_core.test_planner import TestPlanner
from skebot_core.tester import Tester


class FailingLLMAdapter:
    def generate_text(self, prompt: str, settings: GenerationSettings) -> str:
        raise LLMRequestError("offline")

    def generate_json(self, prompt: str, schema, settings: GenerationSettings):
        raise LLMRequestError("offline")

    def generate_code(self, prompt: str, settings: GenerationSettings) -> str:
        raise LLMRequestError("offline")


class LocalExecutorClient:
    def __init__(self, store: SQLiteArtifactStore, workdir_root: str) -> None:
        self._service = ExecutorService(
            artifact_store=store,
            config=ExecutorConfig(
                workdir_root=workdir_root,
                default_timeout_seconds=5,
                default_memory_limit_mb=256,
            ),
        )

    def execute(self, request_payload: ExecuteRequest) -> ExecutionResult:
        return self._service.execute(request_payload)


class FakeContractReviewer:
    def __init__(self, store: SQLiteArtifactStore, decisions: list[ReviewDecisionType]) -> None:
        self._store = store
        self._decisions = decisions
        self._calls = 0

    def review_contract(self, task: TaskEnvelope, contract: Contract, *, job_id=None):
        decision = self._decisions[min(self._calls, len(self._decisions) - 1)]
        self._calls += 1
        review = ReviewDecision(
            review_id=uuid4(),
            artifact_type=ReviewArtifactType.CONTRACT,
            artifact_version=contract.version,
            decision=decision,
            reason_codes=["forced_regeneration"] if decision == ReviewDecisionType.REGENERATE else [],
            missing_requirements=[],
            hallucinated_requirements=[],
            weakened_requirements=["Пересобери контракт."] if decision == ReviewDecisionType.REGENERATE else [],
            needs_user_clarification=False,
            clarification_questions=[],
            summary=(
                "Контракт нужно пересобрать."
                if decision == ReviewDecisionType.REGENERATE
                else "Контракт утвержден."
            ),
        )
        complexity = ComplexityEstimate(
            level=ComplexityLevel.SIMPLE,
            score=25,
            max_total_iterations=2,
            max_code_repairs=1,
            max_contract_regenerations=1,
            max_test_regenerations=1,
            notes="Fake complexity for orchestrator transition test.",
        )
        if job_id is not None:
            self._store.save_artifact(job_id, "contract_review_decision", review, version=contract.version)
            self._store.save_artifact(job_id, "complexity_estimate", complexity, version=contract.version)
        return review, complexity


class FakeCoder:
    def __init__(self, store: SQLiteArtifactStore) -> None:
        self._store = store

    def generate_from_contract(self, contract: Contract, *, retrieval_hints=None, edit_context=None, job_id=None):
        candidate = CodeCandidate(
            code_candidate_id=uuid4(),
            contract_id=contract.contract_id,
            version=self._next_version(job_id),
            mode="lowcode_binding",
            interface_summary=InterfaceSummary(output_binding_keys=["lastEmail"]),
            code='{"lastEmail":"lua{return wf.vars.emails[1].missing.value}lua"}',
            retrieval_refs=[],
            created_from=CodeCandidateSource.CONTRACT,
        )
        if job_id is not None:
            self._store.save_artifact(job_id, "code_candidate", candidate, version=candidate.version)
        return candidate

    def generate_from_repair_brief(self, repair_brief: RepairBrief, *, retrieval_hints=None, edit_context, job_id=None):
        candidate = CodeCandidate(
            code_candidate_id=uuid4(),
            contract_id=repair_brief.contract_id,
            version=self._next_version(job_id),
            mode="lowcode_binding",
            interface_summary=InterfaceSummary(output_binding_keys=["lastEmail"]),
            code='{"lastEmail":"lua{return (wf.vars.emails and #wf.vars.emails > 0) and wf.vars.emails[#wf.vars.emails] or nil}lua"}',
            retrieval_refs=[],
            created_from=CodeCandidateSource.REPAIR_BRIEF,
        )
        if job_id is not None:
            self._store.save_artifact(job_id, "code_candidate", candidate, version=candidate.version)
        return candidate

    def _next_version(self, job_id) -> int:
        if job_id is None:
            return 1
        artifacts = self._store.list_job_artifacts(job_id, artifact_type="code_candidate")
        if not artifacts:
            return 1
        return artifacts[-1].version + 1


class RobustCoder(FakeCoder):
    def generate_from_contract(self, contract: Contract, *, retrieval_hints=None, edit_context=None, job_id=None):
        candidate = CodeCandidate(
            code_candidate_id=uuid4(),
            contract_id=contract.contract_id,
            version=self._next_version(job_id),
            mode="lowcode_binding",
            interface_summary=InterfaceSummary(output_binding_keys=["lastEmail"]),
            code='{"lastEmail":"lua{local source = wf.vars.emails if type(source) ~= \'table\' or #source == 0 then return nil end return source[#source]}lua"}',
            retrieval_refs=[],
            created_from=CodeCandidateSource.CONTRACT,
        )
        if job_id is not None:
            self._store.save_artifact(job_id, "code_candidate", candidate, version=candidate.version)
        return candidate


class FakeExecutorClient:
    def __init__(self, store: SQLiteArtifactStore) -> None:
        self._store = store
        self._calls = 0

    def execute(self, request_payload: ExecuteRequest) -> ExecutionResult:
        self._calls += 1
        if self._calls == 1:
            result = ExecutionResult(
                execution_id=uuid4(),
                code_candidate_id=request_payload.code_candidate.code_candidate_id,
                test_suite_id=request_payload.test_suite.test_suite_id,
                status=ExecutionStatus.FAILED,
                tests_total=2,
                tests_passed=1,
                tests_failed=1,
                runtime_errors=[
                    RuntimeErrorEntry(
                        case_id="TP-001",
                        message="attempt to index a nil value",
                        stderr_excerpt="attempt to index a nil value",
                    )
                ],
                failures=[],
                stdout="PASS TP-002 Пустой массив\nSUMMARY passed=1 failed=1 total=2",
                stderr="FAIL TP-001 Базовый happy path: attempt to index a nil value",
                duration_ms=14,
            )
            status = AgentEventStatus.FAILED
        else:
            result = ExecutionResult(
                execution_id=uuid4(),
                code_candidate_id=request_payload.code_candidate.code_candidate_id,
                test_suite_id=request_payload.test_suite.test_suite_id,
                status=ExecutionStatus.PASSED,
                tests_total=2,
                tests_passed=2,
                tests_failed=0,
                runtime_errors=[],
                failures=[],
                stdout="PASS TP-001 Базовый happy path\nPASS TP-002 Пустой массив\nSUMMARY passed=2 failed=0 total=2",
                stderr="",
                duration_ms=11,
            )
            status = AgentEventStatus.COMPLETED

        if request_payload.job_id is not None:
            self._store.save_execution_run(request_payload.job_id, result)
            self._store.append_event(
                request_payload.job_id,
                stage=WorkflowStage.EXECUTION,
                status=status,
                summary="Fake executor completed call",
                payload={"execution_id": str(result.execution_id), "status": result.status.value},
            )
            self._store.update_job(
                request_payload.job_id,
                status=status,
                current_stage=WorkflowStage.EXECUTION,
            )
        return result


class SimpleTestPlanner:
    def __init__(self, store: SQLiteArtifactStore) -> None:
        self._store = store

    def build_test_plan(self, contract: Contract, *, job_id=None) -> TestPlan:
        payload = copy.deepcopy(TEST_PLAN_EXAMPLE)
        payload["contract_id"] = str(contract.contract_id)
        payload["test_plan_id"] = str(uuid4())
        artifacts = self._store.list_job_artifacts(job_id, artifact_type="test_plan") if job_id is not None else []
        payload["version"] = artifacts[-1].version + 1 if artifacts else 1
        test_plan = TestPlan.model_validate(payload)
        if job_id is not None:
            self._store.save_artifact(job_id, "test_plan", test_plan, version=test_plan.version)
        return test_plan


class ApprovingTestPlanReviewer:
    def __init__(self, store: SQLiteArtifactStore) -> None:
        self._store = store

    def review_test_plan(self, contract: Contract, test_plan: TestPlan, *, job_id=None) -> ReviewDecision:
        review = ReviewDecision(
            review_id=uuid4(),
            artifact_type=ReviewArtifactType.TEST_PLAN,
            artifact_version=test_plan.version,
            decision=ReviewDecisionType.APPROVE,
            reason_codes=[],
            missing_requirements=[],
            hallucinated_requirements=[],
            weakened_requirements=[],
            needs_user_clarification=False,
            clarification_questions=[],
            summary="План тестов утвержден.",
        )
        if job_id is not None:
            self._store.save_artifact(job_id, "test_plan_review_decision", review, version=test_plan.version)
        return review


def make_task(**overrides) -> TaskEnvelope:
    payload = copy.deepcopy(TASK_ENVELOPE_EXAMPLE)
    payload["task_id"] = str(uuid4())
    payload["session_id"] = str(uuid4())
    payload.update(overrides)
    return TaskEnvelope.model_validate(payload)


def make_time_clarification_task() -> TaskEnvelope:
    payload = copy.deepcopy(TASK_ENVELOPE_EXAMPLE)
    payload["task_id"] = str(uuid4())
    payload["session_id"] = str(uuid4())
    payload["user_prompt"] = "Сконвертируй время createdAt"
    payload["context"]["runtime_payload"] = {"wf": {"vars": {"createdAt": 1710000000}}}
    return TaskEnvelope.model_validate(payload)


class PipelineOrchestratorTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tempdir.cleanup)
        self.store = SQLiteArtifactStore(
            ArtifactStoreConfig(database_path=str(Path(self._tempdir.name) / "artifact-store.sqlite3"))
        )
        self.workdir_root = str(Path(self._tempdir.name) / "executor-workdir")

    def test_runs_full_pipeline_to_completion_with_real_roles(self) -> None:
        adapter = FailingLLMAdapter()
        orchestrator = PipelineOrchestrator(
            artifact_store=self.store,
            contract_builder=ContractBuilder(adapter, artifact_store=self.store),
            contract_reviewer=ContractReviewer(adapter, artifact_store=self.store),
            test_planner=SimpleTestPlanner(self.store),
            test_plan_reviewer=ApprovingTestPlanReviewer(self.store),
            coder=RobustCoder(self.store),
            tester=Tester(artifact_store=self.store),
            executor_client=LocalExecutorClient(self.store, self.workdir_root),
        )
        task = make_task()

        result = orchestrator.start_job(task)
        history = self.store.get_job_history(result.job_id)

        self.assertEqual(result.current_stage, WorkflowStage.COMPLETED)
        self.assertEqual(result.status, AgentEventStatus.COMPLETED)
        self.assertEqual(history.job.current_stage, WorkflowStage.COMPLETED)
        self.assertEqual(len(history.execution_runs), 1)
        self.assertEqual(history.execution_runs[0].status, ExecutionStatus.PASSED)
        artifact_types = [artifact.artifact_type for artifact in history.artifacts]
        self.assertIn("task_envelope", artifact_types)
        self.assertIn("contract", artifact_types)
        self.assertIn("contract_review_decision", artifact_types)
        self.assertIn("complexity_estimate", artifact_types)
        self.assertIn("test_plan", artifact_types)
        self.assertIn("test_plan_review_decision", artifact_types)
        self.assertIn("code_candidate", artifact_types)
        self.assertIn("generated_test_suite", artifact_types)

    def test_stops_for_user_clarification_and_persists_questions(self) -> None:
        adapter = FailingLLMAdapter()
        orchestrator = PipelineOrchestrator(
            artifact_store=self.store,
            contract_builder=ContractBuilder(adapter, artifact_store=self.store),
            contract_reviewer=ContractReviewer(adapter, artifact_store=self.store),
            test_planner=TestPlanner(adapter, artifact_store=self.store),
            test_plan_reviewer=TestPlanReviewer(adapter, artifact_store=self.store),
            coder=Coder(adapter, artifact_store=self.store),
            tester=Tester(artifact_store=self.store),
            executor_client=LocalExecutorClient(self.store, self.workdir_root),
        )
        task = make_time_clarification_task()

        result = orchestrator.start_job(task)
        history = self.store.get_job_history(result.job_id)

        self.assertEqual(result.current_stage, WorkflowStage.USER_CLARIFICATION)
        self.assertEqual(result.status, AgentEventStatus.WAITING_USER_CLARIFICATION)
        self.assertEqual(len(history.clarifications), 1)
        self.assertIn("В какой формат нужно конвертировать время", history.clarifications[0].entries[0].question)

    def test_contract_review_regeneration_restarts_contract_loop_and_increments_iteration(self) -> None:
        adapter = FailingLLMAdapter()
        orchestrator = PipelineOrchestrator(
            artifact_store=self.store,
            contract_builder=ContractBuilder(adapter, artifact_store=self.store),
            contract_reviewer=FakeContractReviewer(
                self.store,
                decisions=[ReviewDecisionType.REGENERATE, ReviewDecisionType.APPROVE],
            ),
            test_planner=SimpleTestPlanner(self.store),
            test_plan_reviewer=ApprovingTestPlanReviewer(self.store),
            coder=RobustCoder(self.store),
            tester=Tester(artifact_store=self.store),
            executor_client=LocalExecutorClient(self.store, self.workdir_root),
        )
        task = make_task()

        result = orchestrator.start_job(task)
        contract_history = self.store.list_job_artifacts(result.job_id, artifact_type="contract")

        self.assertEqual(result.current_stage, WorkflowStage.COMPLETED)
        self.assertEqual(result.iteration_count, 1)
        self.assertEqual([artifact.version for artifact in contract_history], [1, 2])

    def test_failed_execution_triggers_repair_brief_and_repair_coding(self) -> None:
        adapter = FailingLLMAdapter()
        orchestrator = PipelineOrchestrator(
            artifact_store=self.store,
            contract_builder=ContractBuilder(adapter, artifact_store=self.store),
            contract_reviewer=ContractReviewer(adapter, artifact_store=self.store),
            test_planner=TestPlanner(adapter, artifact_store=self.store),
            test_plan_reviewer=TestPlanReviewer(adapter, artifact_store=self.store),
            coder=FakeCoder(self.store),
            tester=Tester(artifact_store=self.store),
            executor_client=FakeExecutorClient(self.store),
        )
        task = make_task()

        result = orchestrator.start_job(task)
        history = self.store.get_job_history(result.job_id)
        repair_briefs = self.store.list_job_artifacts(result.job_id, artifact_type="repair_brief")
        code_candidates = self.store.list_job_artifacts(result.job_id, artifact_type="code_candidate")

        self.assertEqual(result.current_stage, WorkflowStage.COMPLETED)
        self.assertEqual(result.status, AgentEventStatus.COMPLETED)
        self.assertEqual(result.iteration_count, 1)
        self.assertEqual(len(history.execution_runs), 2)
        self.assertEqual(len(repair_briefs), 1)
        self.assertEqual(repair_briefs[0].payload_json["suspected_root_cause"], RootCause.CODE.value)
        self.assertEqual(
            [artifact.payload_json["created_from"] for artifact in code_candidates],
            [CodeCandidateSource.CONTRACT.value, CodeCandidateSource.REPAIR_BRIEF.value],
        )


if __name__ == "__main__":
    unittest.main()
