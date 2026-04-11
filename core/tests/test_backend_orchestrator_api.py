from __future__ import annotations

import copy
import unittest
from uuid import uuid4

from fastapi.testclient import TestClient

from backend_orchestrator.main import app
from skebot_core.orchestrator import OrchestrationResult
from skebot_core.schemas import (
    AgentEventStatus,
    TASK_ENVELOPE_EXAMPLE,
    TaskEnvelope,
    WorkflowStage,
)


class FakeOrchestrator:
    def __init__(self) -> None:
        self.start_calls: list[TaskEnvelope] = []

    def start_job(self, task: TaskEnvelope) -> OrchestrationResult:
        self.start_calls.append(task)
        return OrchestrationResult(
            job_id=uuid4(),
            status=AgentEventStatus.COMPLETED,
            current_stage=WorkflowStage.COMPLETED,
            iteration_count=0,
            stop_reason="pipeline_completed",
        )


class BackendOrchestratorApiTest(unittest.TestCase):
    def setUp(self) -> None:
        self._original_orchestrator = app.state.orchestrator
        self._fake_orchestrator = FakeOrchestrator()
        app.state.orchestrator = self._fake_orchestrator
        self._client = TestClient(app)

    def tearDown(self) -> None:
        self._client.close()
        app.state.orchestrator = self._original_orchestrator

    def test_pipeline_run_endpoint_starts_full_agent_pipeline(self) -> None:
        payload = self._task_payload()

        response = self._client.post("/pipeline/run", json=payload)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(self._fake_orchestrator.start_calls), 1)
        self.assertEqual(self._fake_orchestrator.start_calls[0].task_id, TaskEnvelope.model_validate(payload).task_id)
        self.assertEqual(
            response.json(),
            {
                "job_id": response.json()["job_id"],
                "status": "completed",
                "current_stage": "completed",
                "iteration_count": 0,
                "stop_reason": "pipeline_completed",
            },
        )

    def test_jobs_run_alias_keeps_backward_compatibility(self) -> None:
        payload = self._task_payload()

        response = self._client.post("/jobs/run", json=payload)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "completed")
        self.assertEqual(response.json()["current_stage"], "completed")
        self.assertEqual(len(self._fake_orchestrator.start_calls), 1)

    @staticmethod
    def _task_payload() -> dict:
        payload = copy.deepcopy(TASK_ENVELOPE_EXAMPLE)
        payload["task_id"] = str(uuid4())
        payload["session_id"] = str(uuid4())
        return payload


if __name__ == "__main__":
    unittest.main()
