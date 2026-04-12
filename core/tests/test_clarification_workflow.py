from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

from skebot_core.artifact_store import ArtifactStoreConfig, SQLiteArtifactStore
from skebot_core.clarification_workflow import (
    ClarificationAnswerSubmission,
    ClarificationWorkflow,
)
from skebot_core.schemas import (
    AgentEventStatus,
    CONTRACT_EXAMPLE,
    REVIEW_DECISION_EXAMPLE,
    ComplexityLevel,
    Contract,
    ReviewDecision,
    TASK_ENVELOPE_EXAMPLE,
    TaskEnvelope,
    WorkflowStage,
)


def make_task(prompt: str, runtime_payload: dict | None) -> TaskEnvelope:
    payload = copy.deepcopy(TASK_ENVELOPE_EXAMPLE)
    payload["user_prompt"] = prompt
    payload["context"]["runtime_payload"] = runtime_payload
    return TaskEnvelope.model_validate(payload)


def make_contract(task: TaskEnvelope) -> Contract:
    payload = copy.deepcopy(CONTRACT_EXAMPLE)
    payload["task_id"] = str(task.task_id)
    payload["goal"] = "Сконвертировать createdAt и вернуть convertedTime"
    payload["expected_behavior"] = [
        "Считать createdAt из wf.vars.createdAt",
        "Вернуть сконвертированное время в ключе convertedTime",
    ]
    payload["inputs"] = [
        {
            "name": "createdAt",
            "path": "wf.vars.createdAt",
            "source": "wf.vars",
            "type": "number",
            "required": True,
        }
    ]
    payload["outputs"] = [
        {
            "name": "convertedTime",
            "format": "json_lua_binding",
            "value_type": "string",
        }
    ]
    payload["constraints"] = [
        "task_type:time_conversion",
        "use_direct_data_access",
        "no_jsonpath",
        "wrap_lua_in_jsonstring",
        "prefer_minimal_solution",
        "respect_lowcode_runtime",
        "json_output_key:convertedTime",
        "lua_shape:return_expression",
        "lua_helpers:none",
    ]
    payload["missing_information"] = ["Не указан целевой формат времени."]
    payload["clarification_questions"] = [
        "В какой формат нужно конвертировать время: ISO 8601, unix timestamp или другой?"
    ]
    payload["incomplete_task"] = True
    return Contract.model_validate(payload)


def make_review(contract: Contract) -> ReviewDecision:
    payload = copy.deepcopy(REVIEW_DECISION_EXAMPLE)
    payload["artifact_version"] = contract.version
    payload["decision"] = "clarify_user"
    payload["reason_codes"] = ["task_incomplete"]
    payload["needs_user_clarification"] = True
    payload["clarification_questions"] = [
        "В какой формат нужно конвертировать время: ISO 8601, unix timestamp или другой?"
    ]
    payload["summary"] = "Нужно уточнить целевой формат времени."
    return ReviewDecision.model_validate(payload)


class ClarificationWorkflowTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tempdir.cleanup)
        self.store = SQLiteArtifactStore(
            ArtifactStoreConfig(database_path=str(Path(self._tempdir.name) / "artifact-store.sqlite3"))
        )
        self.session = self.store.create_session(TASK_ENVELOPE_EXAMPLE["ui_settings"])
        self.job = self.store.create_job(
            self.session.id,
            status=AgentEventStatus.IN_PROGRESS,
            current_stage=WorkflowStage.CONTRACT_REVIEW,
            complexity_level=ComplexityLevel.MEDIUM,
        )
        self.workflow = ClarificationWorkflow(self.store)

    def test_open_and_answer_clarification_restarts_job_with_new_task_version(self) -> None:
        task = make_task(
            "Сконвертируй createdAt в нужный формат",
            {"wf": {"vars": {"createdAt": 1710000000}}},
        )
        contract = make_contract(task)
        review = make_review(contract)

        request = self.workflow.open_from_review(task, contract, review, job_id=self.job.id)
        frozen_job = self.store.get_job(self.job.id)

        self.assertEqual(frozen_job.status, AgentEventStatus.WAITING_USER_CLARIFICATION)
        self.assertEqual(frozen_job.current_stage, WorkflowStage.USER_CLARIFICATION)
        self.assertEqual(request.contract_version, contract.version)
        self.assertEqual(len(self.store.list_job_artifacts(self.job.id, artifact_type="task_envelope")), 1)

        updated_task = self.workflow.submit_answers(
            task,
            request.clarification_id,
            ClarificationAnswerSubmission(answers=["Нужен ISO 8601."]),
            job_id=self.job.id,
        )
        resumed_job = self.store.get_job(self.job.id)
        history = self.store.get_job_history(self.job.id)
        task_versions = self.store.list_job_artifacts(self.job.id, artifact_type="task_envelope")
        stored_request = self.store.get_clarification_request(request.clarification_id)

        self.assertEqual(resumed_job.status, AgentEventStatus.PENDING)
        self.assertEqual(resumed_job.current_stage, WorkflowStage.CONTRACT_BUILD)
        self.assertEqual(resumed_job.iteration_count, 1)
        self.assertEqual([artifact.version for artifact in task_versions], [1, 2])
        self.assertEqual(len(updated_task.context.clarification_history), 1)
        self.assertEqual(updated_task.context.clarification_history[0].answer, "Нужен ISO 8601.")
        self.assertEqual(stored_request.entries[0].answered_by, "user")
        self.assertEqual(stored_request.entries[0].answer, "Нужен ISO 8601.")
        self.assertEqual(len(history.clarifications), 1)
        self.assertEqual(history.events[-1].stage, WorkflowStage.CONTRACT_BUILD)


if __name__ == "__main__":
    unittest.main()
