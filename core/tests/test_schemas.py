from __future__ import annotations

import copy
import unittest

from pydantic import ValidationError

from skebot_core.schemas import (
    AGENT_EVENT_EXAMPLE,
    ARTIFACT_EXAMPLES,
    CLARIFICATION_TURN_EXAMPLE,
    CONTRACT_EXAMPLE,
    COMPLEXITY_ESTIMATE_EXAMPLE,
    EXECUTION_RESULT_EXAMPLE,
    REPAIR_BRIEF_EXAMPLE,
    REVIEW_DECISION_EXAMPLE,
    TEST_PLAN_EXAMPLE,
    AgentEvent,
    ClarificationTurn,
    ComplexityEstimate,
    Contract,
    ExecutionResult,
    RepairBrief,
    ReviewDecision,
    TestPlan,
)


class SchemaExamplesTest(unittest.TestCase):
    def test_examples_round_trip(self) -> None:
        for model_cls, example in ARTIFACT_EXAMPLES.items():
            with self.subTest(model=model_cls.__name__):
                model = model_cls.model_validate(example)
                reloaded = model_cls.model_validate_json(model.model_dump_json())
                self.assertEqual(
                    reloaded.model_dump(mode="json"),
                    model.model_dump(mode="json"),
                )

    def test_examples_are_exposed_in_json_schema(self) -> None:
        for model_cls, example in ARTIFACT_EXAMPLES.items():
            with self.subTest(model=model_cls.__name__):
                schema_examples = model_cls.model_json_schema().get("examples")
                self.assertIsInstance(schema_examples, list)
                self.assertGreaterEqual(len(schema_examples), 1)
                self.assertEqual(schema_examples[0], example)


class ContractValidationTest(unittest.TestCase):
    def test_incomplete_contract_requires_questions_or_missing_information(self) -> None:
        payload = copy.deepcopy(CONTRACT_EXAMPLE)
        payload["incomplete_task"] = True

        with self.assertRaises(ValidationError):
            Contract.model_validate(payload)

    def test_incomplete_contract_allows_empty_inputs(self) -> None:
        payload = copy.deepcopy(CONTRACT_EXAMPLE)
        payload["inputs"] = []
        payload["incomplete_task"] = True
        payload["missing_information"] = ["Нужен входной источник данных."]
        payload["clarification_questions"] = ["Откуда брать входные данные?"]

        contract = Contract.model_validate(payload)

        self.assertEqual(contract.inputs, [])

    def test_complete_contract_still_requires_inputs(self) -> None:
        payload = copy.deepcopy(CONTRACT_EXAMPLE)
        payload["inputs"] = []

        with self.assertRaises(ValidationError):
            Contract.model_validate(payload)


class ReviewDecisionValidationTest(unittest.TestCase):
    def test_clarify_user_requires_questions(self) -> None:
        payload = copy.deepcopy(REVIEW_DECISION_EXAMPLE)
        payload["decision"] = "clarify_user"
        payload["needs_user_clarification"] = True

        with self.assertRaises(ValidationError):
            ReviewDecision.model_validate(payload)


class ComplexityValidationTest(unittest.TestCase):
    def test_medium_complexity_cannot_exceed_iteration_cap(self) -> None:
        payload = copy.deepcopy(COMPLEXITY_ESTIMATE_EXAMPLE)
        payload["max_total_iterations"] = 151

        with self.assertRaises(ValidationError):
            ComplexityEstimate.model_validate(payload)


class TestPlanValidationTest(unittest.TestCase):
    def test_coverage_summary_must_match_actual_cases(self) -> None:
        payload = copy.deepcopy(TEST_PLAN_EXAMPLE)
        payload["coverage_summary"]["negative_cases"] = True

        with self.assertRaises(ValidationError):
            TestPlan.model_validate(payload)


class ExecutionValidationTest(unittest.TestCase):
    def test_failed_execution_requires_consistent_counts(self) -> None:
        payload = copy.deepcopy(EXECUTION_RESULT_EXAMPLE)
        payload["tests_total"] = 7

        with self.assertRaises(ValidationError):
            ExecutionResult.model_validate(payload)


class RepairBriefValidationTest(unittest.TestCase):
    def test_user_required_repair_brief_must_include_questions(self) -> None:
        payload = copy.deepcopy(REPAIR_BRIEF_EXAMPLE)
        payload["can_be_solved_without_user"] = False

        with self.assertRaises(ValidationError):
            RepairBrief.model_validate(payload)


class AgentEventValidationTest(unittest.TestCase):
    def test_completed_event_must_report_full_progress(self) -> None:
        payload = copy.deepcopy(AGENT_EVENT_EXAMPLE)
        payload["status"] = "completed"

        with self.assertRaises(ValidationError):
            AgentEvent.model_validate(payload)


class ClarificationTurnValidationTest(unittest.TestCase):
    def test_answer_metadata_must_be_consistent(self) -> None:
        payload = copy.deepcopy(CLARIFICATION_TURN_EXAMPLE)
        payload["answer"] = "ISO 8601"
        payload["answered_by"] = None

        with self.assertRaises(ValidationError):
            ClarificationTurn.model_validate(payload)


if __name__ == "__main__":
    unittest.main()
