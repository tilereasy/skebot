from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

from skebot_core.artifact_store import ArtifactStoreConfig, SQLiteArtifactStore
from skebot_core.llm_adapter import GenerationSettings, LLMRequestError
from skebot_core.schemas import (
    AgentEventStatus,
    CONTRACT_EXAMPLE,
    TEST_PLAN_EXAMPLE,
    ComplexityLevel,
    Contract,
    ReviewArtifactType,
    ReviewDecisionType,
    TestPlan,
    WorkflowStage,
)
from skebot_core.test_plan_reviewer import TestPlanReviewDraft, TestPlanReviewer
from skebot_core.test_planner import TestPlanner


class FailingLLMAdapter:
    def generate_text(self, prompt: str, settings: GenerationSettings) -> str:
        raise LLMRequestError("offline")

    def generate_json(self, prompt: str, schema, settings: GenerationSettings):
        raise LLMRequestError("offline")

    def generate_code(self, prompt: str, settings: GenerationSettings) -> str:
        raise LLMRequestError("offline")


class RecordingLLMAdapter:
    def __init__(self, draft: TestPlanReviewDraft) -> None:
        self.draft = draft
        self.calls: list[tuple[str, GenerationSettings]] = []

    def generate_text(self, prompt: str, settings: GenerationSettings) -> str:
        raise AssertionError("generate_text should not be used by TestPlanReviewer")

    def generate_json(self, prompt: str, schema, settings: GenerationSettings):
        self.calls.append((prompt, settings))
        return self.draft

    def generate_code(self, prompt: str, settings: GenerationSettings) -> str:
        raise AssertionError("generate_code should not be used by TestPlanReviewer")


def make_contract(**overrides) -> Contract:
    payload = copy.deepcopy(CONTRACT_EXAMPLE)
    payload["constraints"] = [
        "task_type:extraction_value",
        "use_direct_data_access",
        "no_jsonpath",
        "wrap_lua_in_jsonstring",
        "prefer_minimal_solution",
        "respect_lowcode_runtime",
        "json_output_key:lastEmail",
        "lua_shape:return_expression",
        "lua_helpers:none",
    ]
    payload.update(overrides)
    return Contract.model_validate(payload)


def make_test_plan(contract: Contract, **overrides) -> TestPlan:
    payload = copy.deepcopy(TEST_PLAN_EXAMPLE)
    payload["contract_id"] = str(contract.contract_id)
    payload.update(overrides)
    return TestPlan.model_validate(payload)


class TestPlanReviewerTest(unittest.TestCase):
    def test_reviewer_uses_llm_prompt_and_can_approve_precise_plan(self) -> None:
        contract = make_contract()
        test_plan = TestPlanner(FailingLLMAdapter()).build_test_plan(contract)
        adapter = RecordingLLMAdapter(
            TestPlanReviewDraft(
                decision="approve",
                summary="План тестов ок",
            )
        )
        reviewer = TestPlanReviewer(adapter)

        review = reviewer.review_test_plan(contract, test_plan)

        self.assertEqual(review.decision, ReviewDecisionType.APPROVE)
        self.assertEqual(review.artifact_type, ReviewArtifactType.TEST_PLAN)
        self.assertEqual(review.summary, "План тестов ок")
        self.assertEqual(len(adapter.calls), 1)
        self.assertEqual(adapter.calls[0][1].prompt_template_id, "test-plan-reviewer.v1")
        self.assertIn("есть ли test case на основную задачу", adapter.calls[0][0])

    def test_fallback_reviewer_approves_precise_plan(self) -> None:
        contract = make_contract()
        test_plan = TestPlanner(FailingLLMAdapter()).build_test_plan(contract)
        reviewer = TestPlanReviewer(FailingLLMAdapter())

        review = reviewer.review_test_plan(contract, test_plan)

        self.assertEqual(review.decision, ReviewDecisionType.APPROVE)
        self.assertFalse(review.needs_user_clarification)
        self.assertEqual(review.missing_requirements, [])
        self.assertEqual(review.hallucinated_requirements, [])
        self.assertEqual(review.weakened_requirements, [])

    def test_fallback_reviewer_requests_regeneration_for_missing_edge_cases(self) -> None:
        contract = make_contract()
        good_plan = TestPlanner(FailingLLMAdapter()).build_test_plan(contract)
        filtered_cases = [
            case.model_dump(mode="json")
            for case in good_plan.cases
            if case.title != "Пустой массив"
            and case.title != "Поле emails отсутствует"
        ]
        payload = good_plan.model_dump(mode="json")
        payload["cases"] = filtered_cases
        payload["coverage_summary"] = {
            "happy_path": True,
            "edge_cases": True,
            "negative_cases": True,
        }
        bad_plan = TestPlan.model_validate(payload)
        reviewer = TestPlanReviewer(FailingLLMAdapter())

        review = reviewer.review_test_plan(contract, bad_plan)

        self.assertEqual(review.decision, ReviewDecisionType.REGENERATE)
        self.assertGreaterEqual(len(review.reason_codes), 1)
        self.assertGreaterEqual(len(review.missing_requirements), 1)
        self.assertIn("edge case", " ".join(review.missing_requirements).casefold())

    def test_fallback_reviewer_detects_hallucinated_test_requirement(self) -> None:
        contract = make_contract()
        good_plan = TestPlanner(FailingLLMAdapter()).build_test_plan(contract)
        payload = good_plan.model_dump(mode="json")
        payload["cases"][0]["title"] = "Проверить admin only emails"
        payload["cases"][0]["purpose"] = "Проверить фильтрацию только admin email"
        payload["cases"][0]["expected_observable"] = {"output_key": "adminEmails"}
        bad_plan = TestPlan.model_validate(payload)
        reviewer = TestPlanReviewer(FailingLLMAdapter())

        review = reviewer.review_test_plan(contract, bad_plan)

        self.assertEqual(review.decision, ReviewDecisionType.REGENERATE)
        self.assertGreaterEqual(len(review.hallucinated_requirements), 1)
        self.assertIn("output_key", " ".join(review.hallucinated_requirements))

    def test_reviewer_persists_regeneration_decision_without_touching_contract_stage(self) -> None:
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
            current_stage=WorkflowStage.TEST_REVIEW,
            complexity_level=ComplexityLevel.MEDIUM,
        )
        contract = make_contract()
        good_plan = TestPlanner(FailingLLMAdapter()).build_test_plan(contract)
        payload = good_plan.model_dump(mode="json")
        payload["cases"] = [case for case in payload["cases"] if case["kind"] != "negative"]
        payload["coverage_summary"] = {
            "happy_path": True,
            "edge_cases": True,
            "negative_cases": False,
        }
        bad_plan = TestPlan.model_validate(payload)
        reviewer = TestPlanReviewer(FailingLLMAdapter(), artifact_store=store)

        review = reviewer.review_test_plan(contract, bad_plan, job_id=job.id)
        history = store.get_job_history(job.id)
        stored_job = store.get_job(job.id)

        self.assertEqual(review.decision, ReviewDecisionType.REGENERATE)
        self.assertEqual([artifact.artifact_type for artifact in history.artifacts], ["test_plan_review_decision"])
        self.assertEqual(stored_job.current_stage, WorkflowStage.TEST_PLAN_GENERATION)
        self.assertEqual(stored_job.status, AgentEventStatus.PENDING)
        self.assertEqual(len(history.events), 1)
        self.assertEqual(history.events[0].stage, WorkflowStage.TEST_REVIEW)


if __name__ == "__main__":
    unittest.main()
