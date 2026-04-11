from __future__ import annotations

import copy
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from backend_orchestrator.main import app
from skebot_core.artifact_store import ArtifactStoreConfig, SQLiteArtifactStore
from skebot_core.orchestrator import OrchestrationResult
from skebot_core.schemas import (
    AgentEventStatus,
    CODE_CANDIDATE_EXAMPLE,
    COMPLEXITY_ESTIMATE_EXAMPLE,
    CONTRACT_EXAMPLE,
    TASK_ENVELOPE_EXAMPLE,
    CodeCandidate,
    ComplexityLevel,
    Contract,
    TaskEnvelope,
    WorkflowStage,
)


class FakeOrchestrator:
    def __init__(self) -> None:
        self.start_calls: list[TaskEnvelope] = []
        self.next_result: OrchestrationResult | None = None

    def start_job(self, task: TaskEnvelope) -> OrchestrationResult:
        self.start_calls.append(task)
        if self.next_result is not None:
            return self.next_result
        return OrchestrationResult(
            job_id=uuid4(),
            status=AgentEventStatus.COMPLETED,
            current_stage=WorkflowStage.COMPLETED,
            iteration_count=0,
            stop_reason="pipeline_completed",
        )


class BackendOrchestratorApiTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tempdir.cleanup)
        self._store = SQLiteArtifactStore(
            ArtifactStoreConfig(database_path=str(Path(self._tempdir.name) / "artifact-store.sqlite3"))
        )
        self._original_orchestrator = app.state.orchestrator
        self._original_artifact_store = app.state.artifact_store
        self._fake_orchestrator = FakeOrchestrator()
        app.state.orchestrator = self._fake_orchestrator
        app.state.artifact_store = self._store
        self._client = TestClient(app)

    def tearDown(self) -> None:
        self._client.close()
        app.state.orchestrator = self._original_orchestrator
        app.state.artifact_store = self._original_artifact_store

    def test_generate_endpoint_runs_pipeline_and_returns_final_code_and_suggestions(self) -> None:
        payload = self._task_payload()
        job = self._seed_generate_job(payload)
        self._fake_orchestrator.next_result = OrchestrationResult(
            job_id=job.id,
            status=AgentEventStatus.COMPLETED,
            current_stage=WorkflowStage.COMPLETED,
            iteration_count=0,
            stop_reason="pipeline_completed",
        )

        response = self._client.post("/generate", json=payload)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(self._fake_orchestrator.start_calls), 1)
        body = response.json()
        self.assertEqual(body["job_id"], str(job.id))
        self.assertEqual(body["status"], "completed")
        self.assertEqual(body["current_stage"], "completed")
        self.assertEqual(body["stop_reason"], "pipeline_completed")
        self.assertEqual(
            body["code"],
            CODE_CANDIDATE_EXAMPLE["code"],
        )
        self.assertGreaterEqual(len(body["suggestions"]), 2)
        self.assertTrue(any("edge cases" in item for item in body["suggestions"]))
        self.assertTrue(any("output key" in item for item in body["suggestions"]))

    def test_generate_endpoint_returns_null_code_when_pipeline_stops_before_coding(self) -> None:
        payload = self._task_payload()
        job = self._seed_generate_job(payload, include_code_candidate=False, incomplete_contract=True)
        self._fake_orchestrator.next_result = OrchestrationResult(
            job_id=job.id,
            status=AgentEventStatus.WAITING_USER_CLARIFICATION,
            current_stage=WorkflowStage.USER_CLARIFICATION,
            iteration_count=0,
            stop_reason="waiting_user_clarification",
        )

        response = self._client.post("/generate", json=payload)

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["code"], None)
        self.assertEqual(body["status"], "waiting_user_clarification")
        self.assertIn("Какой key нужен в результате?", body["suggestions"])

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

    def _seed_generate_job(
        self,
        payload: dict,
        *,
        include_code_candidate: bool = True,
        incomplete_contract: bool = False,
    ):
        task = TaskEnvelope.model_validate(payload)
        self._store.create_session(task.ui_settings, session_id=task.session_id, created_at=task.created_at)
        job = self._store.create_job(
            task.session_id,
            status=AgentEventStatus.COMPLETED if include_code_candidate else AgentEventStatus.WAITING_USER_CLARIFICATION,
            current_stage=WorkflowStage.COMPLETED if include_code_candidate else WorkflowStage.USER_CLARIFICATION,
            complexity_level=ComplexityLevel(COMPLEXITY_ESTIMATE_EXAMPLE["level"]),
        )
        self._store.save_artifact(job.id, "task_envelope", task, version=1)

        contract_payload = copy.deepcopy(CONTRACT_EXAMPLE)
        contract_payload["task_id"] = str(task.task_id)
        if incomplete_contract:
            contract_payload["incomplete_task"] = True
            contract_payload["missing_information"] = ["Нужно уточнить желаемый output key."]
            contract_payload["clarification_questions"] = ["Какой key нужен в результате?"]
        contract = Contract.model_validate(contract_payload)
        self._store.save_artifact(job.id, "contract", contract, version=1)

        if include_code_candidate:
            candidate = CodeCandidate.model_validate(copy.deepcopy(CODE_CANDIDATE_EXAMPLE))
            self._store.save_artifact(job.id, "code_candidate", candidate, version=1)

        return job

    @staticmethod
    def _task_payload() -> dict:
        payload = copy.deepcopy(TASK_ENVELOPE_EXAMPLE)
        payload["task_id"] = str(uuid4())
        payload["session_id"] = str(uuid4())
        payload["created_at"] = datetime.now(timezone.utc).isoformat()
        return payload


if __name__ == "__main__":
    unittest.main()
