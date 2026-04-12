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
from skebot_core.clarification_workflow import ClarificationWorkflow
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
    def __init__(self) -> None:
        self.start_calls: list[TaskEnvelope] = []
        self.resume_calls: list[str] = []
        self.next_result: OrchestrationResult | None = None
        self.next_resume_result: OrchestrationResult | None = None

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
        self.resume_calls.append(job_id)
        if self.next_resume_result is not None:
            return self.next_resume_result
        return OrchestrationResult(
            job_id=uuid4(),
            status=AgentEventStatus.COMPLETED,
            current_stage=WorkflowStage.COMPLETED,
            iteration_count=1,
            stop_reason="pipeline_completed",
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


class HistoryAwareSuggestionGenerator:
    def __init__(self, store: SQLiteArtifactStore) -> None:
        self._store = store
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
        questions: list[str] = []
        for request in self._store.list_job_clarification_requests(job_id):
            if request.status.value != "pending":
                continue
            for entry in request.entries:
                if entry.answer is None:
                    questions.append(entry.question)
        return UserSuggestionsArtifact(
            suggestion_id=uuid4(),
            version=len(self._store.list_job_artifacts(job_id, artifact_type="user_suggestions")) + 1,
            current_stage=current_stage,
            trigger_status=status,
            trigger_stop_reason=stop_reason,
            source="history-aware",
            summary="Нужны уточнения.",
            needs_user_input=bool(questions),
            questions=questions,
            suggestions=[f"Уточнение: {item}" for item in questions],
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
        self._original_clarification_workflow = app.state.clarification_workflow
        self._original_suggestion_generator = app.state.suggestion_generator
        self._fake_orchestrator = FakeOrchestrator()
        self._fake_suggestion_generator = FakeSuggestionGenerator()
        app.state.orchestrator = self._fake_orchestrator
        app.state.artifact_store = self._store
        app.state.clarification_workflow = ClarificationWorkflow(artifact_store=self._store)
        app.state.suggestion_generator = self._fake_suggestion_generator
        self._client = TestClient(app)

    def tearDown(self) -> None:
        self._client.close()
        app.state.orchestrator = self._original_orchestrator
        app.state.artifact_store = self._original_artifact_store
        app.state.clarification_workflow = self._original_clarification_workflow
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
        self.assertIn("Какой key нужен в результате?", body["questions"])

    def test_generate_endpoint_accepts_frontend_payload_with_null_context_fields(self) -> None:
        task_id = str(uuid4())
        session_id = str(uuid4())
        created_at = datetime.now(timezone.utc).isoformat()
        payload = {
            "prompt": "Добавь переменную с квадратом числа",
            "task_id": task_id,
            "session_id": session_id,
            "created_at": created_at,
            "context": {
                "existing_code": None,
                "runtime_payload": None,
            },
        }
        seeded_payload = self._task_payload()
        seeded_payload["task_id"] = task_id
        seeded_payload["session_id"] = session_id
        seeded_payload["created_at"] = created_at
        seeded_payload["user_prompt"] = payload["prompt"]
        seeded_payload["context"]["existing_code"] = None
        seeded_payload["context"]["runtime_payload"] = None
        job = self._seed_generate_job(seeded_payload)
        self._fake_orchestrator.next_result = OrchestrationResult(
            job_id=job.id,
            status=AgentEventStatus.COMPLETED,
            current_stage=WorkflowStage.COMPLETED,
            iteration_count=0,
            stop_reason="pipeline_completed",
        )

        response = self._client.post("/generate", json=payload)

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["job_id"], str(job.id))
        self.assertEqual(body["session_id"], session_id)
        self.assertEqual(body["questions"], [])
        started_task = self._fake_orchestrator.start_calls[-1]
        self.assertEqual(str(started_task.task_id), task_id)
        self.assertEqual(str(started_task.session_id), session_id)
        self.assertIsNone(started_task.context.existing_code)
        self.assertIsNone(started_task.context.runtime_payload)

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

    def test_get_job_endpoint_returns_frontend_friendly_state(self) -> None:
        payload = self._task_payload()
        job = self._seed_generate_job(payload)

        response = self._client.get(f"/jobs/{job.id}")

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["job_id"], str(job.id))
        self.assertEqual(body["session_id"], payload["session_id"])
        self.assertEqual(body["status"], "completed")
        self.assertEqual(body["stop_reason"], "pipeline_completed")
        self.assertEqual(body["code"], CODE_CANDIDATE_EXAMPLE["code"])
        self.assertEqual(body["questions"], [])

    def test_clarify_endpoint_answers_latest_pending_request_and_resumes_job(self) -> None:
        payload = self._task_payload()
        job = self._seed_generate_job(payload, include_code_candidate=True)
        self._store.update_job(
            job.id,
            status=AgentEventStatus.WAITING_USER_CLARIFICATION,
            current_stage=WorkflowStage.USER_CLARIFICATION,
        )
        clarification = self._store.create_clarification_request(
            job.id,
            task_id=payload["task_id"],
            contract_version=1,
            source_stage=WorkflowStage.CONTRACT_REVIEW,
            questions=["Какой key нужен в результате?"],
            asked_by="reviewer",
        )
        self._fake_orchestrator.next_resume_result = OrchestrationResult(
            job_id=job.id,
            status=AgentEventStatus.COMPLETED,
            current_stage=WorkflowStage.COMPLETED,
            iteration_count=1,
            stop_reason="pipeline_completed",
        )

        response = self._client.post(
            f"/jobs/{job.id}/clarify",
            json={"answers": ["Нужен key lastEmail"]},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["status"], "completed")
        self.assertEqual(body["stop_reason"], "pipeline_completed")
        self.assertEqual(body["questions"], [])
        self.assertEqual(self._fake_orchestrator.resume_calls, [str(job.id)])
        answered = self._store.get_clarification_request(clarification.id)
        self.assertEqual(answered.status.value, "answered")
        self.assertEqual(answered.entries[0].answer, "Нужен key lastEmail")

    def test_sessions_jobs_endpoint_lists_jobs_for_session(self) -> None:
        payload = self._task_payload()
        first_job = self._seed_generate_job(payload)
        second_job = self._store.create_job(
            payload["session_id"],
            status=AgentEventStatus.WAITING_USER_CLARIFICATION,
            current_stage=WorkflowStage.USER_CLARIFICATION,
            complexity_level=ComplexityLevel(COMPLEXITY_ESTIMATE_EXAMPLE["level"]),
        )
        second_task = TaskEnvelope.model_validate(
            {
                **payload,
                "task_id": str(uuid4()),
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        self._store.save_artifact(second_job.id, "task_envelope", second_task, version=1)
        self._store.save_artifact(second_job.id, "contract", Contract.model_validate(copy.deepcopy(CONTRACT_EXAMPLE)), version=1)
        self._store.create_clarification_request(
            second_job.id,
            task_id=second_task.task_id,
            contract_version=1,
            source_stage=WorkflowStage.CONTRACT_REVIEW,
            questions=["Уточните output key"],
            asked_by="reviewer",
        )

        response = self._client.get(f"/sessions/{payload['session_id']}/jobs")

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(len(body), 2)
        self.assertEqual(body[0]["job_id"], str(first_job.id))
        self.assertEqual(body[0]["status"], "completed")
        self.assertEqual(body[1]["job_id"], str(second_job.id))
        self.assertEqual(body[1]["status"], "waiting_user_clarification")
        self.assertIn("Уточните output key", body[1]["questions"])

    def test_get_job_regenerates_stale_suggestions_when_pending_questions_changed(self) -> None:
        payload = self._task_payload()
        job = self._seed_generate_job(payload, include_code_candidate=False, incomplete_contract=True)
        self._store.update_job(
            job.id,
            status=AgentEventStatus.WAITING_USER_CLARIFICATION,
            current_stage=WorkflowStage.USER_CLARIFICATION,
        )
        self._store.save_artifact(
            job.id,
            "user_suggestions",
            UserSuggestionsArtifact(
                suggestion_id=uuid4(),
                version=1,
                current_stage=WorkflowStage.USER_CLARIFICATION,
                trigger_status=AgentEventStatus.WAITING_USER_CLARIFICATION,
                trigger_stop_reason="waiting_user_clarification",
                source="stale",
                summary="Старые уточнения.",
                needs_user_input=True,
                questions=["Старый вопрос"],
                suggestions=["Старый вопрос", "Старый совет"],
            ),
            version=1,
        )
        self._store.create_clarification_request(
            job.id,
            task_id=payload["task_id"],
            contract_version=1,
            source_stage=WorkflowStage.CONTRACT_REVIEW,
            questions=["Новый вопрос"],
            asked_by="reviewer",
        )
        history_aware_generator = HistoryAwareSuggestionGenerator(self._store)
        app.state.suggestion_generator = history_aware_generator

        response = self._client.get(f"/jobs/{job.id}")

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["questions"], ["Новый вопрос"])
        self.assertIn("Новый вопрос", body["suggestions"])
        self.assertNotIn("Старый вопрос", body["suggestions"])
        self.assertEqual(len(history_aware_generator.calls), 1)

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
