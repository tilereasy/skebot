from __future__ import annotations

import copy
import sqlite3
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from skebot_core.artifact_store import ArtifactStoreConfig, SQLiteArtifactStore
from skebot_core.schemas import (
    AgentEventStatus,
    CODE_CANDIDATE_EXAMPLE,
    CONTRACT_EXAMPLE,
    EXECUTION_RESULT_EXAMPLE,
    CodeCandidate,
    ComplexityLevel,
    Contract,
    ExecutionResult,
    WorkflowStage,
)


class SQLiteArtifactStoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tempdir.cleanup)
        self.database_path = Path(self._tempdir.name) / "artifact-store.sqlite3"
        self.store = SQLiteArtifactStore(ArtifactStoreConfig(database_path=str(self.database_path)))

    def test_initializes_required_and_optional_tables(self) -> None:
        with sqlite3.connect(self.database_path) as connection:
            rows = connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()

        table_names = {row[0] for row in rows}
        self.assertTrue(
            {
                "sessions",
                "jobs",
                "artifacts",
                "events",
                "execution_runs",
                "retrieval_hits",
                "clarification_threads",
                "clarification_entries",
            }.issubset(table_names)
        )

    def test_persists_versioned_artifacts_and_rebuilds_job_history(self) -> None:
        session = self.store.create_session(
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
        job = self.store.create_job(
            session.id,
            status=AgentEventStatus.IN_PROGRESS,
            current_stage=WorkflowStage.CONTRACT_BUILD,
            complexity_level=ComplexityLevel.MEDIUM,
        )

        contract_v1 = Contract.model_validate(CONTRACT_EXAMPLE)
        contract_v2_payload = copy.deepcopy(CONTRACT_EXAMPLE)
        contract_v2_payload["contract_id"] = str(uuid4())
        contract_v2_payload["version"] = 2
        contract_v2_payload["goal"] = "Уточненная версия контракта"
        contract_v2 = Contract.model_validate(contract_v2_payload)
        code_candidate = CodeCandidate.model_validate(CODE_CANDIDATE_EXAMPLE)
        execution_result = ExecutionResult.model_validate(EXECUTION_RESULT_EXAMPLE)

        artifact_v1 = self.store.save_artifact(job.id, "contract", contract_v1)
        artifact_v2 = self.store.save_artifact(job.id, "contract", contract_v2)
        code_artifact = self.store.save_artifact(job.id, "code_candidate", code_candidate)

        self.store.append_event(
            job.id,
            stage=WorkflowStage.CONTRACT_REVIEW,
            status=AgentEventStatus.COMPLETED,
            summary="Контракт подтвержден Reviewer",
            payload={"artifact_ref": "contract:v2"},
        )
        self.store.save_execution_run(job.id, execution_result)
        self.store.save_retrieval_hit(
            job.id,
            {"template_id": "last-array-element"},
            source_ref="template:last-array-element",
            score=0.92,
        )
        clarification = self.store.create_clarification_request(
            job.id,
            task_id=contract_v2.task_id,
            contract_version=contract_v2.version,
            source_stage=WorkflowStage.CONTRACT_REVIEW,
            questions=["Что делать с пустым массивом emails?"],
            asked_by="reviewer",
        )
        self.store.answer_clarification_request(
            clarification.id,
            answers=["Вернуть nil."],
            answered_by="user",
        )
        updated_job = self.store.update_job(
            job.id,
            status=AgentEventStatus.COMPLETED,
            current_stage=WorkflowStage.COMPLETED,
            iteration_count=2,
        )

        history = self.store.get_job_history(job.id)
        contract_history = self.store.list_job_artifacts(job.id, artifact_type="contract")

        self.assertEqual(artifact_v1.version, 1)
        self.assertEqual(artifact_v2.version, 2)
        self.assertEqual(code_artifact.version, 1)
        self.assertEqual(updated_job.iteration_count, 2)
        self.assertEqual(updated_job.status, AgentEventStatus.COMPLETED)

        self.assertEqual(history.session.id, session.id)
        self.assertEqual(history.job.id, job.id)
        self.assertEqual(history.job.current_stage, WorkflowStage.COMPLETED)
        self.assertEqual([item.version for item in contract_history], [1, 2])
        self.assertEqual(contract_history[1].payload_json["goal"], "Уточненная версия контракта")
        self.assertEqual(len(history.events), 1)
        self.assertEqual(history.events[0].summary, "Контракт подтвержден Reviewer")
        self.assertEqual(len(history.execution_runs), 1)
        self.assertEqual(history.execution_runs[0].execution_id, execution_result.execution_id)
        self.assertEqual(len(history.retrieval_hits), 1)
        self.assertEqual(history.retrieval_hits[0].source_ref, "template:last-array-element")
        self.assertEqual(len(history.clarifications), 1)
        self.assertEqual(history.clarifications[0].contract_version, 2)
        self.assertEqual(history.clarifications[0].entries[0].answer, "Вернуть nil.")


if __name__ == "__main__":
    unittest.main()
