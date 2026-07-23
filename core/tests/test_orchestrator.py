from __future__ import annotations

import copy
import shutil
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


class NoopLuaValidator:
    class Result:
        syntax_ok = True
        errors: list[str] = []

    def validate(self, code: str):
        return self.Result()


class LocalExecutorClient:
    def __init__(self, store: SQLiteArtifactStore, workdir_root: str, *, lua_binary: str, luac_binary: str) -> None:
        self._service = ExecutorService(
            artifact_store=store,
            config=ExecutorConfig(
                workdir_root=workdir_root,
                default_timeout_seconds=5,
                default_memory_limit_mb=256,
                lua_binary=lua_binary,
                luac_binary=luac_binary,
                expected_lua_version_prefix="Lua 5.5",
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

    def generate_from_repair_brief(
        self,
        repair_brief: RepairBrief,
        *,
        contract=None,
        retrieval_hints=None,
        edit_context,
        temperature=None,
        job_id=None,
    ):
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


class NoopRepairCoder(FakeCoder):
    def generate_from_repair_brief(
        self,
        repair_brief: RepairBrief,
        *,
        contract=None,
        retrieval_hints=None,
        edit_context,
        temperature=None,
        job_id=None,
    ):
        candidate = CodeCandidate(
            code_candidate_id=uuid4(),
            contract_id=repair_brief.contract_id,
            version=self._next_version(job_id),
            mode="lowcode_binding",
            interface_summary=InterfaceSummary(output_binding_keys=["lastEmail"]),
            code=edit_context.original_code,
            retrieval_refs=[],
            created_from=CodeCandidateSource.REPAIR_BRIEF,
            no_repair_applied=True,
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


class AlwaysFailExecutorClient(FakeExecutorClient):
    def execute(self, request_payload: ExecuteRequest) -> ExecutionResult:
        self._calls += 1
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
        if request_payload.job_id is not None:
            self._store.save_execution_run(request_payload.job_id, result)
            self._store.append_event(
                request_payload.job_id,
                stage=WorkflowStage.EXECUTION,
                status=AgentEventStatus.FAILED,
                summary="Fake executor completed call",
                payload={"execution_id": str(result.execution_id), "status": result.status.value},
            )
            self._store.update_job(
                request_payload.job_id,
                status=AgentEventStatus.FAILED,
                current_stage=WorkflowStage.EXECUTION,
            )
        return result


class FakeRuntimeMismatchExecutorClient:
    def __init__(self, store: SQLiteArtifactStore) -> None:
        self._store = store

    def execute(self, request_payload: ExecuteRequest) -> ExecutionResult:
        excerpt = (
            "lua: tests/helpers/runtime_mock.lua:164: bad argument #1 to 'load' "
            "(function expected, got string)\nstack traceback:"
        )
        result = ExecutionResult(
            execution_id=uuid4(),
            code_candidate_id=request_payload.code_candidate.code_candidate_id,
            test_suite_id=request_payload.test_suite.test_suite_id,
            status=ExecutionStatus.FAILED,
            tests_total=2,
            tests_passed=0,
            tests_failed=2,
            runtime_errors=[
                RuntimeErrorEntry(
                    case_id="TP-001",
                    message="Test failed without explicit failure line",
                    stderr_excerpt=excerpt,
                ),
                RuntimeErrorEntry(
                    case_id="TP-002",
                    message="Test failed without explicit failure line",
                    stderr_excerpt=excerpt,
                ),
            ],
            failures=[],
            stdout="",
            stderr=excerpt,
            duration_ms=11,
        )
        if request_payload.job_id is not None:
            self._store.save_execution_run(request_payload.job_id, result)
            self._store.append_event(
                request_payload.job_id,
                stage=WorkflowStage.EXECUTION,
                status=AgentEventStatus.FAILED,
                summary="Fake executor completed call",
                payload={
                    "execution_id": str(result.execution_id),
                    "status": result.status.value,
                    "source": "executor",
                    "failure_signature": excerpt,
                },
            )
            self._store.update_job(
                request_payload.job_id,
                status=AgentEventStatus.FAILED,
                current_stage=WorkflowStage.EXECUTION,
            )
        return result


class FakeLintFailureExecutorClient:
    def __init__(self, store: SQLiteArtifactStore) -> None:
        self._store = store

    def execute(self, request_payload: ExecuteRequest) -> ExecutionResult:
        result = ExecutionResult(
            execution_id=uuid4(),
            code_candidate_id=request_payload.code_candidate.code_candidate_id,
            test_suite_id=uuid4(),
            status=ExecutionStatus.FAILED,
            tests_total=1,
            tests_passed=0,
            tests_failed=1,
            runtime_errors=[
                RuntimeErrorEntry(
                    case_id="lint",
                    message="luac failed",
                    stderr_excerpt="syntax error near '}'",
                )
            ],
            failures=[],
            stdout="",
            stderr="syntax error near '}'",
            duration_ms=3,
        )
        if request_payload.job_id is not None:
            self._store.save_execution_run(request_payload.job_id, result)
        return result


class RaisingCoder(FakeCoder):
    def generate_from_contract(self, contract: Contract, *, retrieval_hints=None, edit_context=None, job_id=None):
        raise RuntimeError("coder exploded")


class SimpleTestPlanner:
    def __init__(self, store: SQLiteArtifactStore) -> None:
        self._store = store

    def build_test_plan(self, contract: Contract, *, regeneration_brief=None, job_id=None, temperature=None) -> TestPlan:
        _ = regeneration_brief
        _ = temperature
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
    payload["ui_settings"]["fast_mode"] = False
    payload.update(overrides)
    return TaskEnvelope.model_validate(payload)


def make_contract(**overrides) -> Contract:
    payload = copy.deepcopy(CONTRACT_EXAMPLE)
    payload.update(overrides)
    return Contract.model_validate(payload)


def make_time_clarification_task() -> TaskEnvelope:
    payload = copy.deepcopy(TASK_ENVELOPE_EXAMPLE)
    payload["task_id"] = str(uuid4())
    payload["session_id"] = str(uuid4())
    payload["ui_settings"]["fast_mode"] = False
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
        self._invocation_log = Path(self._tempdir.name) / "executor-binaries.log"
        self.lua_binary, self.luac_binary = self._make_fake_lua55_binaries()

    def assertTerminalStateMatches(self, result, *, expected_status, expected_stage, expected_stop_reason) -> None:
        history = self.store.get_job_history(result.job_id)
        self.assertEqual(result.status, expected_status)
        self.assertEqual(result.current_stage, expected_stage)
        self.assertEqual(result.stop_reason, expected_stop_reason)
        self.assertEqual(history.job.status, expected_status)
        self.assertEqual(history.job.current_stage, expected_stage)
        self.assertEqual(history.job.stop_reason, expected_stop_reason)
        self.assertEqual(history.events[-1].status, expected_status)
        self.assertEqual(history.events[-1].stage, expected_stage)
        self.assertEqual(history.events[-1].payload_json["stop_reason"], expected_stop_reason)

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
            executor_client=LocalExecutorClient(
                self.store,
                self.workdir_root,
                lua_binary=str(self.lua_binary),
                luac_binary=str(self.luac_binary),
            ),
            lua_validator=NoopLuaValidator(),
        )
        task = make_task()

        result = orchestrator.start_job(task)
        history = self.store.get_job_history(result.job_id)

        self.assertEqual(result.current_stage, WorkflowStage.COMPLETED)
        self.assertEqual(result.status, AgentEventStatus.COMPLETED)
        self.assertTerminalStateMatches(
            result,
            expected_status=AgentEventStatus.COMPLETED,
            expected_stage=WorkflowStage.COMPLETED,
            expected_stop_reason="pipeline_completed",
        )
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
            executor_client=LocalExecutorClient(
                self.store,
                self.workdir_root,
                lua_binary=str(self.lua_binary),
                luac_binary=str(self.luac_binary),
            ),
            lua_validator=NoopLuaValidator(),
        )
        task = make_time_clarification_task()

        result = orchestrator.start_job(task)
        history = self.store.get_job_history(result.job_id)

        self.assertEqual(result.current_stage, WorkflowStage.USER_CLARIFICATION)
        self.assertEqual(result.status, AgentEventStatus.WAITING_USER_CLARIFICATION)
        self.assertTerminalStateMatches(
            result,
            expected_status=AgentEventStatus.WAITING_USER_CLARIFICATION,
            expected_stage=WorkflowStage.USER_CLARIFICATION,
            expected_stop_reason="waiting_user_clarification",
        )
        self.assertEqual(len(history.clarifications), 1)
        self.assertIn("В какой формат нужно конвертировать время", history.clarifications[0].entries[0].question)

    def test_contract_review_regeneration_no_progress_does_not_early_clarify(self) -> None:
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
            executor_client=LocalExecutorClient(
                self.store,
                self.workdir_root,
                lua_binary=str(self.lua_binary),
                luac_binary=str(self.luac_binary),
            ),
            lua_validator=NoopLuaValidator(),
        )
        task = make_task()

        result = orchestrator.start_job(task)
        contract_history = self.store.list_job_artifacts(result.job_id, artifact_type="contract")
        history = self.store.get_job_history(result.job_id)

        self.assertEqual(result.current_stage, WorkflowStage.COMPLETED)
        self.assertEqual(result.status, AgentEventStatus.COMPLETED)
        self.assertEqual(result.iteration_count, 1)
        self.assertEqual([artifact.version for artifact in contract_history], [1, 2])
        no_progress_events = [
            event
            for event in history.events
            if event.payload_json.get("source") == "no_progress_guard"
        ]
        self.assertTrue(no_progress_events)
        self.assertTrue(no_progress_events[0].payload_json["no_progress"])
        self.assertFalse(history.clarifications)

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
            lua_validator=NoopLuaValidator(),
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

    def test_runtime_mock_load_failure_aborts_as_executor_runtime_mismatch(self) -> None:
        adapter = FailingLLMAdapter()
        orchestrator = PipelineOrchestrator(
            artifact_store=self.store,
            contract_builder=ContractBuilder(adapter, artifact_store=self.store),
            contract_reviewer=ContractReviewer(adapter, artifact_store=self.store),
            test_planner=TestPlanner(adapter, artifact_store=self.store),
            test_plan_reviewer=TestPlanReviewer(adapter, artifact_store=self.store),
            coder=RobustCoder(self.store),
            tester=Tester(artifact_store=self.store),
            executor_client=FakeRuntimeMismatchExecutorClient(self.store),
            lua_validator=NoopLuaValidator(),
        )
        task = make_task()

        result = orchestrator.start_job(task)
        history = self.store.get_job_history(result.job_id)
        code_candidates = self.store.list_job_artifacts(result.job_id, artifact_type="code_candidate")
        repair_briefs = self.store.list_job_artifacts(result.job_id, artifact_type="repair_brief")

        self.assertEqual(result.status, AgentEventStatus.ABORTED)
        self.assertEqual(result.current_stage, WorkflowStage.REPAIR_ANALYSIS)
        self.assertEqual(result.stop_reason, "executor_runtime_mismatch")
        self.assertTerminalStateMatches(
            result,
            expected_status=AgentEventStatus.ABORTED,
            expected_stage=WorkflowStage.REPAIR_ANALYSIS,
            expected_stop_reason="executor_runtime_mismatch",
        )
        self.assertEqual(len(code_candidates), 1)
        self.assertEqual(repair_briefs[-1].payload_json["suspected_root_cause"], RootCause.EXECUTOR.value)
        self.assertEqual(history.events[-1].payload_json["source"], "runtime_diagnostics")
        self.assertIn("bad argument #1 to 'load'", history.events[-1].payload_json["failure_signature"])

    def test_build_repair_brief_uses_loop_guard_for_repeated_opaque_failures(self) -> None:
        orchestrator = PipelineOrchestrator(
            artifact_store=self.store,
            contract_builder=ContractBuilder(FailingLLMAdapter(), artifact_store=self.store),
            contract_reviewer=ContractReviewer(FailingLLMAdapter(), artifact_store=self.store),
            test_planner=SimpleTestPlanner(self.store),
            test_plan_reviewer=ApprovingTestPlanReviewer(self.store),
            coder=FakeCoder(self.store),
            tester=Tester(artifact_store=self.store),
            executor_client=FakeExecutorClient(self.store),
            lua_validator=NoopLuaValidator(),
        )
        task = make_task()
        session = self.store.create_session(task.ui_settings, session_id=task.session_id, created_at=task.created_at)
        job = self.store.create_job(
            session.id,
            status=AgentEventStatus.FAILED,
            current_stage=WorkflowStage.REPAIR_ANALYSIS,
            complexity_level=ComplexityLevel.SIMPLE,
            iteration_count=1,
        )
        contract = make_contract(task_id=str(task.task_id))
        self.store.save_artifact(job.id, "contract", contract, version=1)
        candidate_v1 = CodeCandidate(
            code_candidate_id=uuid4(),
            contract_id=contract.contract_id,
            version=1,
            mode="lowcode_binding",
            interface_summary=InterfaceSummary(output_binding_keys=["lastEmail"]),
            code='{"lastEmail":"lua{return wf.vars.emails[#wf.vars.emails]}lua"}',
            retrieval_refs=[],
            created_from=CodeCandidateSource.CONTRACT,
        )
        candidate_v2 = CodeCandidate(
            code_candidate_id=uuid4(),
            contract_id=contract.contract_id,
            version=2,
            mode="lowcode_binding",
            interface_summary=InterfaceSummary(output_binding_keys=["lastEmail"]),
            code=candidate_v1.code,
            retrieval_refs=[],
            created_from=CodeCandidateSource.REPAIR_BRIEF,
        )
        self.store.save_artifact(job.id, "code_candidate", candidate_v1, version=1)
        self.store.save_artifact(job.id, "code_candidate", candidate_v2, version=2)

        previous_execution = ExecutionResult(
            execution_id=uuid4(),
            code_candidate_id=candidate_v1.code_candidate_id,
            test_suite_id=uuid4(),
            status=ExecutionStatus.FAILED,
            tests_total=1,
            tests_passed=0,
            tests_failed=1,
            runtime_errors=[
                RuntimeErrorEntry(
                    case_id="TP-001",
                    message="Test failed without explicit failure line",
                    stderr_excerpt="opaque harness crash signature",
                )
            ],
            failures=[],
            stdout="",
            stderr="opaque harness crash signature",
            duration_ms=9,
        )
        current_execution = ExecutionResult(
            execution_id=uuid4(),
            code_candidate_id=candidate_v2.code_candidate_id,
            test_suite_id=uuid4(),
            status=ExecutionStatus.FAILED,
            tests_total=1,
            tests_passed=0,
            tests_failed=1,
            runtime_errors=[
                RuntimeErrorEntry(
                    case_id="TP-001",
                    message="Test failed without explicit failure line",
                    stderr_excerpt="opaque harness crash signature",
                )
            ],
            failures=[],
            stdout="",
            stderr="opaque harness crash signature",
            duration_ms=8,
        )
        self.store.save_execution_run(job.id, previous_execution)
        self.store.save_execution_run(job.id, current_execution)

        repair_brief, analysis = orchestrator._build_repair_brief(
            job_id=job.id,
            contract=contract,
            code_candidate=candidate_v2,
            execution_result=current_execution,
        )

        self.assertEqual(repair_brief.suspected_root_cause, RootCause.TEST_SUITE)
        self.assertEqual(analysis["source"], "repair_loop_guard")

    def test_noop_repair_candidate_exhausts_budget_without_early_clarification(self) -> None:
        adapter = FailingLLMAdapter()
        orchestrator = PipelineOrchestrator(
            artifact_store=self.store,
            contract_builder=ContractBuilder(adapter, artifact_store=self.store),
            contract_reviewer=FakeContractReviewer(
                self.store,
                decisions=[ReviewDecisionType.APPROVE],
            ),
            test_planner=TestPlanner(adapter, artifact_store=self.store),
            test_plan_reviewer=ApprovingTestPlanReviewer(self.store),
            coder=NoopRepairCoder(self.store),
            tester=Tester(artifact_store=self.store),
            executor_client=AlwaysFailExecutorClient(self.store),
            lua_validator=NoopLuaValidator(),
        )
        task = make_task()

        result = orchestrator.start_job(task)
        history = self.store.get_job_history(result.job_id)

        self.assertEqual(result.current_stage, WorkflowStage.REPAIR_ANALYSIS)
        self.assertEqual(result.status, AgentEventStatus.ABORTED)
        self.assertEqual(result.stop_reason, "code_repair_limit_exhausted")
        self.assertTerminalStateMatches(
            result,
            expected_status=AgentEventStatus.ABORTED,
            expected_stage=WorkflowStage.REPAIR_ANALYSIS,
            expected_stop_reason="code_repair_limit_exhausted",
        )
        self.assertEqual(len(history.execution_runs), 2)
        self.assertEqual(history.events[-1].payload_json["source"], "runtime_diagnostics")
        self.assertIn("failure_fingerprint", history.events[-1].payload_json)
        self.assertFalse(history.clarifications)

    def test_auto_repair_disabled_persists_failed_terminal_state(self) -> None:
        adapter = FailingLLMAdapter()
        orchestrator = PipelineOrchestrator(
            artifact_store=self.store,
            contract_builder=ContractBuilder(adapter, artifact_store=self.store),
            contract_reviewer=FakeContractReviewer(self.store, decisions=[ReviewDecisionType.APPROVE]),
            test_planner=TestPlanner(adapter, artifact_store=self.store),
            test_plan_reviewer=ApprovingTestPlanReviewer(self.store),
            coder=FakeCoder(self.store),
            tester=Tester(artifact_store=self.store),
            executor_client=FakeExecutorClient(self.store),
            lua_validator=NoopLuaValidator(),
        )
        task = make_task(ui_settings={**TASK_ENVELOPE_EXAMPLE["ui_settings"], "auto_repair": False, "fast_mode": False})

        result = orchestrator.start_job(task)

        self.assertTerminalStateMatches(
            result,
            expected_status=AgentEventStatus.FAILED,
            expected_stage=WorkflowStage.EXECUTION,
            expected_stop_reason="auto_repair_disabled",
        )

    def test_fast_lint_warning_persists_warning_terminal_state(self) -> None:
        adapter = FailingLLMAdapter()
        orchestrator = PipelineOrchestrator(
            artifact_store=self.store,
            contract_builder=ContractBuilder(adapter, artifact_store=self.store),
            contract_reviewer=FakeContractReviewer(self.store, decisions=[ReviewDecisionType.APPROVE]),
            test_planner=TestPlanner(adapter, artifact_store=self.store),
            test_plan_reviewer=ApprovingTestPlanReviewer(self.store),
            coder=FakeCoder(self.store),
            tester=Tester(artifact_store=self.store),
            executor_client=FakeLintFailureExecutorClient(self.store),
            lua_validator=NoopLuaValidator(),
        )
        task = make_task(ui_settings={**TASK_ENVELOPE_EXAMPLE["ui_settings"], "auto_repair": False, "fast_mode": True})

        result = orchestrator.start_job(task)

        self.assertTerminalStateMatches(
            result,
            expected_status=AgentEventStatus.WARNING,
            expected_stage=WorkflowStage.COMPLETED,
            expected_stop_reason="fast_mode_lint_warn",
        )

    def test_stage_exception_persists_failed_terminal_state(self) -> None:
        adapter = FailingLLMAdapter()
        orchestrator = PipelineOrchestrator(
            artifact_store=self.store,
            contract_builder=ContractBuilder(adapter, artifact_store=self.store),
            contract_reviewer=FakeContractReviewer(self.store, decisions=[ReviewDecisionType.APPROVE]),
            test_planner=TestPlanner(adapter, artifact_store=self.store),
            test_plan_reviewer=ApprovingTestPlanReviewer(self.store),
            coder=RaisingCoder(self.store),
            tester=Tester(artifact_store=self.store),
            executor_client=FakeExecutorClient(self.store),
            lua_validator=NoopLuaValidator(),
        )
        task = make_task(ui_settings={**TASK_ENVELOPE_EXAMPLE["ui_settings"], "fast_mode": True})

        result = orchestrator.start_job(task)

        self.assertTerminalStateMatches(
            result,
            expected_status=AgentEventStatus.FAILED,
            expected_stage=WorkflowStage.CODE_GENERATION,
            expected_stop_reason="stage_exception",
        )

    def _make_fake_lua55_binaries(self, *, version: str = "Lua 5.5.0") -> tuple[Path, Path]:
        real_lua = shutil.which("lua")
        real_luac = shutil.which("luac") or shutil.which("luac5.4") or shutil.which("luac5.1")
        if real_lua is None or real_luac is None:
            self.skipTest("local lua/luac binaries are required for orchestrator tests")

        suffix = version.replace(" ", "-").replace(".", "_")
        lua_wrapper = Path(self._tempdir.name) / f"lua-wrapper-{suffix}"
        luac_wrapper = Path(self._tempdir.name) / f"luac-wrapper-{suffix}"
        self._write_binary_wrapper(lua_wrapper, binary_name="lua5.5", real_binary=real_lua, version=version)
        self._write_binary_wrapper(luac_wrapper, binary_name="luac5.5", real_binary=real_luac, version=version)
        return lua_wrapper, luac_wrapper

    def _write_binary_wrapper(self, path: Path, *, binary_name: str, real_binary: str, version: str) -> None:
        path.write_text(
            "\n".join(
                [
                    "#!/usr/bin/env python3",
                    "import os",
                    "import sys",
                    f"LOG_PATH = {str(self._invocation_log)!r}",
                    f"REAL_BINARY = {real_binary!r}",
                    f"BINARY_NAME = {binary_name!r}",
                    f"VERSION = {version!r}",
                    "if len(sys.argv) > 1 and sys.argv[1] == '-v':",
                    "    sys.stderr.write(VERSION + '\\n')",
                    "    raise SystemExit(0)",
                    "with open(LOG_PATH, 'a', encoding='utf-8') as handle:",
                    "    handle.write(BINARY_NAME + ' ' + ' '.join(sys.argv[1:]) + '\\n')",
                    "os.execv(REAL_BINARY, [REAL_BINARY, *sys.argv[1:]])",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        path.chmod(0o755)


if __name__ == "__main__":
    unittest.main()
