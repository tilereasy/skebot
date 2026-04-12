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
    RegenerationBrief,
    ReviewArtifactType,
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
    def test_planner_includes_regeneration_brief_in_prompt(self) -> None:
        contract = make_contract()
        adapter = RecordingLLMAdapter(TestPlanDraft(cases=[]))
        planner = TestPlanner(adapter)
        regeneration_brief = RegenerationBrief(
            regeneration_brief_id="3f9f8fdf-4e57-43fe-8d6e-d4e5a5a4c2bc",
            version=1,
            target_artifact_type=ReviewArtifactType.TEST_PLAN,
            target_artifact_version=1,
            source_stage=WorkflowStage.TEST_REVIEW,
            trigger_review_id="3539d4ef-64eb-4e80-b9ba-a3314f77b00d",
            reason_codes=["missing_edge_cases"],
            missing_requirements=["Не хватает edge cases."],
            hallucinated_requirements=[],
            weakened_requirements=[],
            clarification_questions=[],
            artifact_fingerprint="test-plan:baseline",
            review_fingerprint="test-plan:regenerate:missing_edge_cases",
            strategy_level=1,
            required_changes=["Добавить cases на все edge cases из контракта."],
            do_not_repeat=["Не пропускать edge cases."],
        )

        planner.build_test_plan(contract, regeneration_brief=regeneration_brief)

        self.assertEqual(len(adapter.calls), 1)
        self.assertIn("regeneration_brief", adapter.calls[0][0])
        self.assertIn("missing_edge_cases", adapter.calls[0][0])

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

    def test_field_projection_happy_path_checks_projected_objects_exactly(self) -> None:
        contract = make_contract(
            goal="Очистить структуру из wf.vars.RESTbody.result, сохранив только поля ID, ENTITY_ID, CALL",
            expected_behavior=[
                "Считать restbodyResult из wf.vars.RESTbody.result",
                "Вернуть результат в ключе restbodyResult, сохранив в каждом объекте только поля ID, ENTITY_ID, CALL",
            ],
            inputs=[
                {
                    "name": "restbodyResult",
                    "path": "wf.vars.RESTbody.result",
                    "source": "wf.vars.RESTbody",
                    "type": "array<object>",
                    "required": True,
                }
            ],
            outputs=[
                {
                    "name": "restbodyResult",
                    "format": "json_lua_binding",
                    "value_type": "array<object>",
                }
            ],
            constraints=[
                "task_type:field_projection",
                "selection_fields:ID|ENTITY_ID|CALL",
                "projection_mode:allowlist",
                "use_direct_data_access",
                "no_jsonpath",
                "wrap_lua_in_jsonstring",
                "prefer_minimal_solution",
                "respect_lowcode_runtime",
                "json_output_key:restbodyResult",
                "lua_shape:statement_block",
                "lua_helpers:_utils.array.new",
            ],
            edge_cases=[
                "Пустой массив по пути wf.vars.RESTbody.result",
                "Поле wf.vars.RESTbody.result отсутствует",
                "Значение по пути wf.vars.RESTbody.result не соответствует типу array<object>",
            ],
        )
        planner = TestPlanner(FailingLLMAdapter())

        test_plan = planner.build_test_plan(contract)
        happy_case = next(case for case in test_plan.cases if case.kind == TestCaseKind.HAPPY)
        empty_case = next(case for case in test_plan.cases if "Пустой массив" in case.title)

        self.assertEqual(happy_case.oracle_type, "exact_match")
        self.assertEqual(
            happy_case.expected_observable["result"],
            [
                {"ID": 1, "ENTITY_ID": 2, "CALL": 3},
                {"ID": 11, "ENTITY_ID": 12, "CALL": 13},
            ],
        )
        self.assertEqual(empty_case.expected_observable["allowed"], [[]])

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
