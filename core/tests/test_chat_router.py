from __future__ import annotations

import unittest
import asyncio
import tempfile
from pathlib import Path
from types import SimpleNamespace

from fastapi import BackgroundTasks
from pydantic import ValidationError

import backend_orchestrator.chat_router as chat_router
from backend_orchestrator.chat_router import (
    ChatRequest,
    MAX_CHAT_CONTEXT_BYTES,
    chat,
    create_task_envelope_from_chat,
    merge_chat_runtime_context,
)
from skebot_core.artifact_store import ArtifactStoreConfig, SQLiteArtifactStore
from skebot_core.schemas import TaskEnvelope


class ChatRouterTest(unittest.TestCase):
    def test_chat_api_stores_existing_code_in_task_envelope_for_background_pipeline(self) -> None:
        existing_code = '{"total":"lua{return wf.vars.amount + 1}lua"}'
        request_payload = ChatRequest(
            message="измени этот код: добавь проверку на nil",
            code=existing_code,
            wf_context={"vars": {"amount": 41}},
            fast_mode=False,
        )
        with tempfile.TemporaryDirectory() as tempdir:
            store = SQLiteArtifactStore(
                ArtifactStoreConfig(database_path=str(Path(tempdir) / "artifact-store.sqlite3"))
            )
            fake_request = SimpleNamespace(
                app=SimpleNamespace(
                    state=SimpleNamespace(
                        orchestrator=SimpleNamespace(resume_job=lambda job_id: None),
                        artifact_store=store,
                    )
                )
            )
            original_is_available = chat_router._llm.is_available
            chat_router._llm.is_available = lambda: True
            try:
                response = asyncio.run(chat(request_payload, fake_request, BackgroundTasks()))
            finally:
                chat_router._llm.is_available = original_is_available

            artifacts = store.list_job_artifacts(response["job_id"], artifact_type="task_envelope")
            self.assertEqual(len(artifacts), 1)
            task = TaskEnvelope.model_validate(artifacts[0].payload_json)
            self.assertEqual(task.context.existing_code, existing_code)
            self.assertEqual(task.context.runtime_payload["wf"]["vars"]["amount"], 41)

    def test_chat_code_is_mapped_to_existing_code_for_script_changes(self) -> None:
        existing_code = '{"lastEmail":"lua{return wf.vars.emails[#wf.vars.emails]}lua"}'

        task = create_task_envelope_from_chat(
            "измени этот код: добавь fallback",
            code=existing_code,
            wf_context={"vars": {"emails": ["a@example.com", "b@example.com"]}},
            fast_mode=False,
        )

        self.assertEqual(task.context.existing_code, existing_code)
        self.assertEqual(task.context.runtime_payload["wf"]["vars"]["emails"], ["a@example.com", "b@example.com"])
        self.assertFalse(task.ui_settings.fast_mode)

    def test_wf_context_is_runtime_payload_wf_shorthand(self) -> None:
        payload = merge_chat_runtime_context(
            runtime_payload={
                "wf": {"vars": {"emails": ["runtime@example.com"]}, "meta": {"run_id": "r-1"}},
                "event": {"id": 42},
            },
            wf_context={"vars": {"emails": ["wf@example.com"], "name": "Alice"}, "account": {"id": "a-1"}},
        )

        self.assertEqual(payload["event"]["id"], 42)
        self.assertEqual(payload["wf"]["vars"]["emails"], ["runtime@example.com"])
        self.assertEqual(payload["wf"]["vars"]["name"], "Alice")
        self.assertEqual(payload["wf"]["account"]["id"], "a-1")
        self.assertEqual(payload["wf"]["meta"]["run_id"], "r-1")

    def test_chat_request_validates_merged_context_size(self) -> None:
        oversized_value = "x" * MAX_CHAT_CONTEXT_BYTES

        with self.assertRaises(ValidationError):
            ChatRequest(message="измени код", wf_context={"vars": {"blob": oversized_value}})

    def test_empty_chat_code_is_not_treated_as_existing_code(self) -> None:
        request = ChatRequest(message="создай код", code="   ", runtime_payload={"wf": {"vars": {}}})

        task = create_task_envelope_from_chat(
            request.message,
            code=request.normalized_code(),
            runtime_payload=request.runtime_payload,
        )

        self.assertIsNone(task.context.existing_code)


if __name__ == "__main__":
    unittest.main()
