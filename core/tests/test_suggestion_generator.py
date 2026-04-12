from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from skebot_core.artifact_store import ArtifactStoreConfig, SQLiteArtifactStore
from skebot_core.llm_adapter import LLMRequestError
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
    UserSuggestionsDraft,
    WorkflowStage,
)
from skebot_core.suggestion_generator import SuggestionGenerator


class FakeSuggestionLLM:
    def __init__(self, draft: UserSuggestionsDraft | None = None, *, raise_error: bool = False) -> None:
        self.draft = draft
        self.raise_error = raise_error
        self.prompts: list[str] = []

    def generate_json(self, prompt: str, schema, settings):
        self.prompts.append(prompt)
        if self.raise_error:
            raise LLMRequestError("offline")
        if self.draft is None:
            raise AssertionError("draft must be provided when raise_error=False")
        return self.draft


class SuggestionGeneratorTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tempdir.cleanup)
        self.store = SQLiteArtifactStore(
            ArtifactStoreConfig(database_path=str(Path(self._tempdir.name) / "artifact-store.sqlite3"))
        )

    def test_persists_llm_generated_suggestions_artifact(self) -> None:
        task, job = self._seed_job()
        llm = FakeSuggestionLLM(
            UserSuggestionsDraft(
                summary="Можно улучшить результат.",
                needs_user_input=False,
                questions=[],
                suggestions=[
                    "Если хотите, можно добавить дополнительные edge cases.",
                    "Если хотите, можно расширить обработку типов.",
                ],
            )
        )
        generator = SuggestionGenerator(llm_adapter=llm, artifact_store=self.store)

        artifact = generator.generate_for_job(
            job.id,
            status=AgentEventStatus.COMPLETED,
            current_stage=WorkflowStage.COMPLETED,
            stop_reason="pipeline_completed",
        )

        self.assertEqual(artifact.source, "llm")
        self.assertEqual(artifact.current_stage, WorkflowStage.COMPLETED)
        self.assertEqual(
            generator.flatten(artifact),
            [
                "Если хотите, можно добавить дополнительные edge cases.",
                "Если хотите, можно расширить обработку типов.",
            ],
        )
        stored = self.store.list_job_artifacts(job.id, artifact_type="user_suggestions")
        self.assertEqual(len(stored), 1)
        self.assertEqual(stored[0].payload_json["summary"], "Можно улучшить результат.")

    def test_fallback_uses_contract_questions_when_llm_is_unavailable(self) -> None:
        _, job = self._seed_job(incomplete_contract=True)
        llm = FakeSuggestionLLM(raise_error=True)
        generator = SuggestionGenerator(llm_adapter=llm, artifact_store=self.store)

        artifact = generator.generate_for_job(
            job.id,
            status=AgentEventStatus.WAITING_USER_CLARIFICATION,
            current_stage=WorkflowStage.USER_CLARIFICATION,
            stop_reason="waiting_user_clarification",
        )

        self.assertEqual(artifact.source, "fallback")
        self.assertTrue(artifact.needs_user_input)
        self.assertIn("Какой key нужен в результате?", artifact.questions)
        self.assertGreaterEqual(len(generator.flatten(artifact)), 1)

    def test_success_fallback_adds_optional_improvement_prompt(self) -> None:
        _, job = self._seed_job()
        llm = FakeSuggestionLLM(raise_error=True)
        generator = SuggestionGenerator(llm_adapter=llm, artifact_store=self.store)

        artifact = generator.generate_for_job(
            job.id,
            status=AgentEventStatus.COMPLETED,
            current_stage=WorkflowStage.COMPLETED,
            stop_reason="pipeline_completed",
        )

        self.assertFalse(artifact.needs_user_input)
        self.assertTrue(any("Если хотите" in item for item in artifact.suggestions))

    def _seed_job(self, *, incomplete_contract: bool = False):
        payload = copy.deepcopy(TASK_ENVELOPE_EXAMPLE)
        payload["task_id"] = str(uuid4())
        payload["session_id"] = str(uuid4())
        task = TaskEnvelope.model_validate(payload)
        self.store.create_session(task.ui_settings, session_id=task.session_id, created_at=task.created_at)
        job = self.store.create_job(
            task.session_id,
            status=AgentEventStatus.COMPLETED if not incomplete_contract else AgentEventStatus.WAITING_USER_CLARIFICATION,
            current_stage=WorkflowStage.COMPLETED if not incomplete_contract else WorkflowStage.USER_CLARIFICATION,
            complexity_level=ComplexityLevel(COMPLEXITY_ESTIMATE_EXAMPLE["level"]),
        )
        self.store.save_artifact(job.id, "task_envelope", task, version=1)

        contract_payload = copy.deepcopy(CONTRACT_EXAMPLE)
        contract_payload["task_id"] = str(task.task_id)
        if incomplete_contract:
            contract_payload["incomplete_task"] = True
            contract_payload["missing_information"] = ["Нужно уточнить желаемый output key."]
            contract_payload["clarification_questions"] = ["Какой key нужен в результате?"]
        contract = Contract.model_validate(contract_payload)
        self.store.save_artifact(job.id, "contract", contract, version=1)

        candidate = CodeCandidate.model_validate(copy.deepcopy(CODE_CANDIDATE_EXAMPLE))
        self.store.save_artifact(job.id, "code_candidate", candidate, version=1)
        return task, job


if __name__ == "__main__":
    unittest.main()
