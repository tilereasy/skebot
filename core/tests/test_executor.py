from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from executor.runtime import ExecuteRequest, ExecutionMode, ExecutorConfig, ExecutorService
from skebot_core.artifact_store import ArtifactStoreConfig, SQLiteArtifactStore
from skebot_core.schemas import (
    AgentEventStatus,
    CODE_CANDIDATE_EXAMPLE,
    COMPLEXITY_ESTIMATE_EXAMPLE,
    CONTRACT_EXAMPLE,
    TEST_PLAN_EXAMPLE,
    CodeCandidate,
    ComplexityLevel,
    Contract,
    ExecutionStatus,
    GeneratedTestFile,
    GeneratedTestFileKind,
    GeneratedTestSuite,
    InterfaceSummary,
    TaskMode,
    TestPlan,
    WorkflowStage,
)
from skebot_core.tester import Tester


def make_contract(**overrides) -> Contract:
    payload = copy.deepcopy(CONTRACT_EXAMPLE)
    payload.update(overrides)
    return Contract.model_validate(payload)


def make_test_plan(contract: Contract, **overrides) -> TestPlan:
    payload = copy.deepcopy(TEST_PLAN_EXAMPLE)
    payload["contract_id"] = str(contract.contract_id)
    payload.update(overrides)
    return TestPlan.model_validate(payload)


def make_interface_summary(**overrides) -> InterfaceSummary:
    payload = copy.deepcopy(CODE_CANDIDATE_EXAMPLE["interface_summary"])
    payload.update(overrides)
    return InterfaceSummary.model_validate(payload)


def make_code_candidate(**overrides) -> CodeCandidate:
    payload = copy.deepcopy(CODE_CANDIDATE_EXAMPLE)
    payload.update(overrides)
    return CodeCandidate.model_validate(payload)


class ExecutorServiceTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tempdir.cleanup)
        self.workdir_root = Path(self._tempdir.name) / "executor-workdir"
        self.config = ExecutorConfig(
            workdir_root=str(self.workdir_root),
            default_timeout_seconds=2,
            default_memory_limit_mb=128,
        )

    def test_executes_lowcode_binding_suite_and_returns_execution_result(self) -> None:
        contract = make_contract()
        test_plan = make_test_plan(contract)
        candidate = make_code_candidate(
            code='{"lastEmail":"lua{return wf.vars.emails[#wf.vars.emails]}lua"}',
        )
        suite = Tester().build_test_suite(contract, test_plan, candidate.interface_summary)
        service = ExecutorService(config=self.config)

        result = service.execute(
            ExecuteRequest(
                code_candidate=candidate,
                test_suite=suite,
            )
        )

        self.assertEqual(result.status, ExecutionStatus.PASSED)
        self.assertEqual(result.tests_total, 2)
        self.assertEqual(result.tests_passed, 2)
        self.assertEqual(result.tests_failed, 0)
        self.assertEqual(result.runtime_errors, [])
        self.assertEqual(result.failures, [])
        self.assertIn("SUMMARY passed=2 failed=0 total=2", result.stdout)

    def test_lowcode_binding_reports_runtime_errors_for_invalid_lua(self) -> None:
        contract = make_contract()
        test_plan = make_test_plan(contract)
        candidate = make_code_candidate(
            code='{"lastEmail":"lua{return wf.vars.emails[}lua"}',
        )
        suite = Tester().build_test_suite(contract, test_plan, candidate.interface_summary)
        service = ExecutorService(config=self.config)

        result = service.execute(
            ExecuteRequest(
                code_candidate=candidate,
                test_suite=suite,
            )
        )

        self.assertEqual(result.status, ExecutionStatus.FAILED)
        self.assertEqual(result.tests_total, 2)
        self.assertEqual(result.tests_passed, 0)
        self.assertEqual(result.tests_failed, 2)
        self.assertTrue(result.runtime_errors)
        self.assertIn("unexpected symbol", result.stderr.casefold())

    def test_executes_plain_lua_mode(self) -> None:
        candidate = make_code_candidate(
            code_candidate_id=str(uuid4()),
            mode=TaskMode.PLAIN_LUA,
            interface_summary={"output_binding_keys": ["result"]},
            code="\n".join(
                [
                    "return function(value)",
                    "  return value + 1",
                    "end",
                ]
            ),
        )
        suite = GeneratedTestSuite(
            test_suite_id=uuid4(),
            test_plan_id=uuid4(),
            version=1,
            runtime="plain_lua_harness",
            entrypoint="run_tests.lua",
            files=[
                GeneratedTestFile(
                    path="run_tests.lua",
                    kind=GeneratedTestFileKind.HELPER,
                    content="\n".join(
                        [
                            'local chunk, load_err = loadfile(arg[1])',
                            'if not chunk then',
                            '  io.stderr:write("FAIL TP-001 plain_lua: " .. tostring(load_err) .. "\\n")',
                            '  io.write("SUMMARY passed=0 failed=1 total=1\\n")',
                            '  os.exit(1)',
                            'end',
                            'local ok, exported = pcall(chunk)',
                            'if not ok then',
                            '  io.stderr:write("FAIL TP-001 plain_lua: " .. tostring(exported) .. "\\n")',
                            '  io.write("SUMMARY passed=0 failed=1 total=1\\n")',
                            '  os.exit(1)',
                            'end',
                            'local result = exported(1)',
                            'if result == 2 then',
                            '  io.write("PASS TP-001 plain_lua\\n")',
                            '  io.write("SUMMARY passed=1 failed=0 total=1\\n")',
                            'else',
                            '  io.stderr:write("FAIL TP-001 plain_lua: expected 2 got " .. tostring(result) .. "\\n")',
                            '  io.write("SUMMARY passed=0 failed=1 total=1\\n")',
                            '  os.exit(1)',
                            'end',
                        ]
                    ),
                )
            ],
        )
        service = ExecutorService(config=self.config)

        result = service.execute(
            ExecuteRequest(
                code_candidate=candidate,
                test_suite=suite,
                mode=ExecutionMode.PLAIN_LUA,
            )
        )

        self.assertEqual(result.status, ExecutionStatus.PASSED)
        self.assertEqual(result.tests_total, 1)
        self.assertEqual(result.tests_passed, 1)
        self.assertEqual(result.tests_failed, 0)
        self.assertIn("PASS TP-001", result.stdout)

    def test_timeout_limits_fail_all_cases(self) -> None:
        contract = make_contract()
        test_plan = make_test_plan(contract)
        candidate = make_code_candidate(
            code='{"lastEmail":"lua{while true do end}lua"}',
        )
        suite = Tester().build_test_suite(contract, test_plan, candidate.interface_summary)
        service = ExecutorService(
            config=self.config.model_copy(update={"default_timeout_seconds": 1})
        )

        result = service.execute(
            ExecuteRequest(
                code_candidate=candidate,
                test_suite=suite,
            )
        )

        self.assertEqual(result.status, ExecutionStatus.FAILED)
        self.assertEqual(result.tests_total, 2)
        self.assertEqual(result.tests_passed, 0)
        self.assertEqual(result.tests_failed, 2)
        self.assertTrue(all("timed out" in item.message.casefold() for item in result.runtime_errors))

    def test_executor_persists_execution_runs_and_events(self) -> None:
        store = SQLiteArtifactStore(
            ArtifactStoreConfig(database_path=str(Path(self._tempdir.name) / "artifact-store.sqlite3"))
        )
        session = store.create_session(
            {
                "show_contract": True,
                "show_test_plan": True,
                "show_stage_summaries": True,
                "auto_execute_tests": True,
                "auto_repair": True,
                "enable_retrieval": True,
                "generate_md_explanation": False,
            }
        )
        job = store.create_job(
            session.id,
            status=AgentEventStatus.IN_PROGRESS,
            current_stage=WorkflowStage.EXECUTION,
            complexity_level=ComplexityLevel(COMPLEXITY_ESTIMATE_EXAMPLE["level"]),
        )
        contract = make_contract(contract_id=str(uuid4()))
        test_plan = make_test_plan(contract, test_plan_id=str(uuid4()))
        candidate = make_code_candidate(contract_id=str(contract.contract_id))
        suite = Tester().build_test_suite(contract, test_plan, candidate.interface_summary)
        service = ExecutorService(
            artifact_store=store,
            config=self.config,
        )

        result = service.execute(
            ExecuteRequest(
                code_candidate=candidate,
                test_suite=suite,
                job_id=job.id,
            )
        )
        history = store.get_job_history(job.id)
        stored_job = store.get_job(job.id)

        self.assertEqual(result.status, ExecutionStatus.PASSED)
        self.assertEqual(len(history.execution_runs), 1)
        self.assertEqual(history.execution_runs[0].execution_id, result.execution_id)
        self.assertEqual(len(history.events), 1)
        self.assertEqual(history.events[0].stage, WorkflowStage.EXECUTION)
        self.assertEqual(stored_job.current_stage, WorkflowStage.EXECUTION)
        self.assertEqual(stored_job.status, AgentEventStatus.COMPLETED)


if __name__ == "__main__":
    unittest.main()
