from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from skebot_core.artifact_store import ArtifactStoreConfig, SQLiteArtifactStore
from skebot_core.llm_adapter import GenerationSettings, LLMRequestError
from skebot_core.schemas import (
    AgentEventStatus,
    COMPLEXITY_ESTIMATE_EXAMPLE,
    CONTRACT_EXAMPLE,
    ComplexityLevel,
    Contract,
    Priority,
    TestCaseKind,
    WorkflowStage,
)
from skebot_core.test_planner import DraftPlanCase, TestPlanDraft, TestPlanner


class FailingLLMAdapter:
    def generate_text(self, prompt: str, settings: GenerationSettings) -> str:
        raise LLMRequestError("offline")

    def generate_json(self, prompt: str, schema, settings: GenerationSettings):
        raise LLMRequestError("offline")

    def generate_code(self, prompt: str, settings: GenerationSettings) -> str:
        raise LLMRequestError("offline")


class RecordingLLMAdapter:
    def __init__(self, draft: TestPlanDraft) -> None:
        self.draft = draft
        self.calls: list[tuple[str, GenerationSettings]] = []

    def generate_text(self, prompt: str, settings: GenerationSettings) -> str:
        raise AssertionError("generate_text should not be used by TestPlanner")

    def generate_json(self, prompt: str, schema, settings: GenerationSettings):
        self.calls.append((prompt, settings))
        return self.draft

    def generate_code(self, prompt: str, settings: GenerationSettings) -> str:
        raise AssertionError("generate_code should not be used by TestPlanner")


def make_contract(**overrides) -> Contract:
    payload = copy.deepcopy(CONTRACT_EXAMPLE)
    payload.update(overrides)
    return Contract.model_validate(payload)


class TestPlannerTest(unittest.TestCase):
    def test_planner_uses_llm_prompt_and_supplements_missing_required_groups(self) -> None:
        contract = make_contract()
        adapter = RecordingLLMAdapter(
            TestPlanDraft(
                cases=[
                    DraftPlanCase(
                        title="LLM happy path",
                        kind="happy",
                        purpose="Проверить основной сценарий",
                        input_setup={"wf": {"vars": {"emails": ["a@example.com", "b@example.com"]}}},
                        expected_observable={"result": "b@example.com"},
                        oracle_type="exact_match",
                        priority="high",
                    )
                ]
            )
        )
        planner = TestPlanner(adapter)

        test_plan = planner.build_test_plan(contract)

        self.assertEqual(len(adapter.calls), 1)
        self.assertEqual(adapter.calls[0][1].prompt_template_id, "test-planner.v1")
        self.assertIn("для каждого пункта из contract.edge_cases", adapter.calls[0][0])
        self.assertTrue(any(case.kind == TestCaseKind.HAPPY for case in test_plan.cases))
        self.assertTrue(any(case.kind == TestCaseKind.EDGE for case in test_plan.cases))
        self.assertTrue(any(case.kind == TestCaseKind.NEGATIVE for case in test_plan.cases))
        self.assertTrue(any(case.oracle_type == "format_validation" for case in test_plan.cases))
        self.assertTrue(any(case.oracle_type == "idempotency_check" for case in test_plan.cases))
        for edge_case in contract.edge_cases:
            self.assertTrue(
                any(edge_case in case.title or edge_case in case.purpose for case in test_plan.cases),
                msg=edge_case,
            )

    def test_fallback_planner_covers_every_edge_case_and_builds_exact_happy_path(self) -> None:
        contract = make_contract()
        planner = TestPlanner(FailingLLMAdapter())

        test_plan = planner.build_test_plan(contract)

        self.assertEqual(test_plan.coverage_summary.happy_path, True)
        self.assertEqual(test_plan.coverage_summary.edge_cases, True)
        self.assertEqual(test_plan.coverage_summary.negative_cases, True)
        self.assertEqual(test_plan.cases[0].case_id, "TP-001")
        happy_case = next(case for case in test_plan.cases if case.kind == TestCaseKind.HAPPY)
        self.assertEqual(happy_case.oracle_type, "exact_match")
        self.assertEqual(happy_case.expected_observable["result"], "b@example.com")
        self.assertEqual(happy_case.priority, Priority.HIGH)
        for edge_case in contract.edge_cases:
            self.assertTrue(
                any(edge_case == case.title for case in test_plan.cases),
                msg=edge_case,
            )

    def test_planner_adds_compatibility_case_when_contract_requires_existing_code_structure(self) -> None:
        contract = make_contract(
            constraints=[
                "task_type:code_extension",
                "use_direct_data_access",
                "wrap_lua_in_jsonstring",
                "json_output_key:lastEmail",
                "lua_shape:return_expression",
                "lua_helpers:none",
                "preserve_existing_code_structure",
            ],
            inputs=[
                {
                    "name": "existingCode",
                    "path": "context.existing_code",
                    "source": "context",
                    "type": "string",
                    "required": True,
                }
            ],
            edge_cases=["existing_code отсутствует", "existing_code не соответствует типу string"],
        )
        planner = TestPlanner(FailingLLMAdapter())

        test_plan = planner.build_test_plan(contract)

        self.assertTrue(any(case.oracle_type == "compatibility_validation" for case in test_plan.cases))
        self.assertTrue(any(case.title == "existing_code отсутствует" for case in test_plan.cases))

    def test_planner_persists_versioned_test_plans_to_artifact_store(self) -> None:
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
            current_stage=WorkflowStage.TEST_PLAN_GENERATION,
            complexity_level=ComplexityLevel(COMPLEXITY_ESTIMATE_EXAMPLE["level"]),
        )
        contract_payload = copy.deepcopy(CONTRACT_EXAMPLE)
        contract_payload["contract_id"] = str(uuid4())
        contract = Contract.model_validate(contract_payload)
        planner = TestPlanner(FailingLLMAdapter(), artifact_store=store)

        plan_v1 = planner.build_test_plan(contract, job_id=job.id)
        plan_v2 = planner.build_test_plan(contract, job_id=job.id)
        history = store.get_job_history(job.id)

        self.assertEqual(plan_v1.version, 1)
        self.assertEqual(plan_v2.version, 2)
        self.assertEqual([artifact.version for artifact in history.artifacts], [1, 2])
        self.assertEqual([artifact.artifact_type for artifact in history.artifacts], ["test_plan", "test_plan"])
        self.assertEqual(len(history.events), 2)


if __name__ == "__main__":
    unittest.main()
