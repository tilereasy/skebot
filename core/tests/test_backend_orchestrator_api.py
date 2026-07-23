from __future__ import annotations

import copy
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from backend_orchestrator.main import app
from skebot_core.artifact_store import ArtifactStoreConfig, ArtifactStoreNotFoundError, SQLiteArtifactStore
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
    UserSuggestionsArtifact,
    WorkflowStage,
)


class FakeOrchestrator:
    def __init__(self, artifact_store: SQLiteArtifactStore) -> None:
        self._artifact_store = artifact_store
        self.start_calls: list[TaskEnvelope] = []
        self.next_result: OrchestrationResult | None = None

    def _ensure_session(self, task: TaskEnvelope) -> None:
        try:
            self._artifact_store.get_session(task.session_id)
        except ArtifactStoreNotFoundError:
            self._artifact_store.create_session(task.ui_settings, session_id=task.session_id, created_at=task.created_at)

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

    def resume_job(self, job_id: str) -> OrchestrationResult:
        job = self._artifact_store.get_job(job_id)
        return OrchestrationResult(
            job_id=job.id,
            status=job.status,
            current_stage=job.current_stage,
            iteration_count=job.iteration_count,
            stop_reason=job.stop_reason,
        )


class FakeSuggestionGenerator:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def generate_for_job(self, job_id, *, status, current_stage, stop_reason) -> UserSuggestionsArtifact:
        self.calls.append(
            {
                "job_id": job_id,
                "status": status,
                "current_stage": current_stage,
                "stop_reason": stop_reason,
            }
        )
        if status == AgentEventStatus.WAITING_USER_CLARIFICATION:
            return UserSuggestionsArtifact(
                suggestion_id=uuid4(),
                version=1,
                current_stage=current_stage,
                trigger_status=status,
                trigger_stop_reason=stop_reason,
                source="fake",
                summary="Нужны уточнения.",
                needs_user_input=True,
                questions=["Какой key нужен в результате?"],
                suggestions=["Добавьте пример ожидаемого ответа."],
            )
        return UserSuggestionsArtifact(
            suggestion_id=uuid4(),
            version=1,
            current_stage=current_stage,
            trigger_status=status,
            trigger_stop_reason=stop_reason,
            source="fake",
            summary="Можно улучшить результат.",
            needs_user_input=False,
            questions=[],
            suggestions=[
                "Зафиксируйте ожидаемое поведение на edge cases.",
                "Если хотите, можно добавить ещё один output key.",
            ],
        )

    @staticmethod
    def flatten(artifact: UserSuggestionsArtifact) -> list[str]:
        return artifact.questions + artifact.suggestions


class BackendOrchestratorApiTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tempdir.cleanup)
        self._store = SQLiteArtifactStore(
            ArtifactStoreConfig(database_path=str(Path(self._tempdir.name) / "artifact-store.sqlite3"))
        )
        self._original_orchestrator = app.state.orchestrator
        self._original_artifact_store = app.state.artifact_store
        self._original_suggestion_generator = app.state.suggestion_generator
        self._fake_orchestrator = FakeOrchestrator(self._store)
        self._fake_suggestion_generator = FakeSuggestionGenerator()
        app.state.orchestrator = self._fake_orchestrator
        app.state.artifact_store = self._store
        app.state.suggestion_generator = self._fake_suggestion_generator
        self._client = TestClient(app)

    def tearDown(self) -> None:
        self._client.close()
        app.state.orchestrator = self._original_orchestrator
        app.state.artifact_store = self._original_artifact_store
        app.state.suggestion_generator = self._original_suggestion_generator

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
        self.assertEqual(len(self._fake_suggestion_generator.calls), 1)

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
        body = response.json()
        self.assertEqual(body["status"], "pending")
        self.assertEqual(body["current_stage"], "task_intake")
        self.assertEqual(body["iteration_count"], 0)
        self.assertEqual(body["stop_reason"], "")

        history_response = self._client.get(f"/jobs/{body['job_id']}/history")
        self.assertEqual(history_response.status_code, 200)
        job_state = history_response.json()["job"]
        self.assertEqual(body["status"], job_state["status"])
        self.assertEqual(body["current_stage"], job_state["current_stage"])
        self.assertEqual(body["stop_reason"], job_state["stop_reason"])

    def test_jobs_run_alias_keeps_backward_compatibility(self) -> None:
        payload = self._task_payload()

        response = self._client.post("/jobs/run", json=payload)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "pending")
        self.assertEqual(response.json()["current_stage"], "task_intake")
        self.assertEqual(response.json()["stop_reason"], "")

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
            stop_reason="pipeline_completed" if include_code_candidate else "waiting_user_clarification",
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
