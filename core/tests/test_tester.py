from __future__ import annotations

import copy
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from skebot_core.artifact_store import ArtifactStoreConfig, SQLiteArtifactStore
from skebot_core.schemas import (
    AgentEventStatus,
    CODE_CANDIDATE_EXAMPLE,
    COMPLEXITY_ESTIMATE_EXAMPLE,
    CONTRACT_EXAMPLE,
    TEST_PLAN_EXAMPLE,
    ComplexityLevel,
    Contract,
    InterfaceSummary,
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


class TesterTest(unittest.TestCase):
    def test_build_test_suite_contains_entrypoint_runtime_helpers_and_cases(self) -> None:
        contract = make_contract()
        test_plan = make_test_plan(contract)
        interface_summary = make_interface_summary()
        tester = Tester()

        suite = tester.build_test_suite(contract, test_plan, interface_summary)
        files_by_path = {item.path: item for item in suite.files}

        self.assertEqual(suite.runtime, "lua_lowcode_harness")
        self.assertEqual(suite.entrypoint, "run_tests.lua")
        self.assertIn("run_tests.lua", files_by_path)
        self.assertIn("tests/helpers/runtime_mock.lua", files_by_path)
        self.assertIn("tests/helpers/candidate_loader.lua", files_by_path)
        self.assertIn("tests/cases.lua", files_by_path)
        self.assertIn("tests/interface_summary.lua", files_by_path)
        self.assertIn("wf.initVariables", files_by_path["tests/helpers/runtime_mock.lua"].content)
        self.assertIn("new = function()", files_by_path["tests/helpers/runtime_mock.lua"].content)
        self.assertIn("markAsArray", files_by_path["tests/helpers/runtime_mock.lua"].content)
        self.assertIn("deep_equal", files_by_path["tests/helpers/runtime_mock.lua"].content)
        self.assertIn("normalize_nil_empty", files_by_path["tests/helpers/runtime_mock.lua"].content)
        self.assertIn('"TP-001"', files_by_path["tests/cases.lua"].content)
        self.assertIn("__skebot_nil__", files_by_path["tests/cases.lua"].content)

    def test_materialize_test_suite_and_run_with_single_lua_command(self) -> None:
        contract = make_contract()
        test_plan = make_test_plan(contract)
        interface_summary = make_interface_summary()
        tester = Tester()
        suite = tester.build_test_suite(contract, test_plan, interface_summary)

        tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(tempdir.cleanup)
        entrypoint = tester.materialize_test_suite(suite, tempdir.name)
        candidate_path = Path(tempdir.name) / "candidate.json"
        candidate_path.write_text(
            json.dumps(
                {
                    "lastEmail": (
                        "lua{local emails = wf.vars.emails\n"
                        "if type(emails) ~= 'table' or #emails == 0 then return nil end\n"
                        "return emails[#emails]}lua"
                    )
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        completed = subprocess.run(
            ["lua", str(entrypoint.name), candidate_path.name],
            cwd=tempdir.name,
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(completed.returncode, 0, msg=completed.stderr)
        self.assertIn("PASS TP-001", completed.stdout)
        self.assertIn("PASS TP-002", completed.stdout)
        self.assertIn("SUMMARY passed=2 failed=0 total=2", completed.stdout)

    def test_tester_persists_versioned_generated_test_suites(self) -> None:
        tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(tempdir.cleanup)
        store = SQLiteArtifactStore(
            ArtifactStoreConfig(database_path=str(Path(tempdir.name) / "artifact-store.sqlite3"))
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
            current_stage=WorkflowStage.TEST_GENERATION,
            complexity_level=ComplexityLevel(COMPLEXITY_ESTIMATE_EXAMPLE["level"]),
        )
        contract_payload = copy.deepcopy(CONTRACT_EXAMPLE)
        contract_payload["contract_id"] = str(uuid4())
        contract = Contract.model_validate(contract_payload)
        test_plan = make_test_plan(contract, test_plan_id=str(uuid4()))
        interface_summary = make_interface_summary()
        tester = Tester(artifact_store=store)

        suite_v1 = tester.build_test_suite(contract, test_plan, interface_summary, job_id=job.id)
        suite_v2 = tester.build_test_suite(contract, test_plan, interface_summary, job_id=job.id)
        history = store.get_job_history(job.id)

        self.assertEqual(suite_v1.version, 1)
        self.assertEqual(suite_v2.version, 2)
        self.assertEqual([artifact.version for artifact in history.artifacts], [1, 2])
        self.assertEqual(
            [artifact.artifact_type for artifact in history.artifacts],
            ["generated_test_suite", "generated_test_suite"],
        )
        self.assertEqual(len(history.events), 2)
        self.assertEqual(history.events[0].stage, WorkflowStage.TEST_GENERATION)

    def test_tester_rejects_mismatched_contract_and_test_plan(self) -> None:
        contract = make_contract()
        other_contract = make_contract(contract_id=str(uuid4()))
        test_plan = make_test_plan(other_contract)
        interface_summary = make_interface_summary()
        tester = Tester()

        with self.assertRaises(ValueError):
            tester.build_test_suite(contract, test_plan, interface_summary)


if __name__ == "__main__":
    unittest.main()
