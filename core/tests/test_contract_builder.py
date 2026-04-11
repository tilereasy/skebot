from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

from skebot_core.artifact_store import ArtifactStoreConfig, SQLiteArtifactStore
from skebot_core.contract_builder import ContractBuilder, ContractBuilderDraft, DraftInput, DraftOutput
from skebot_core.llm_adapter import GenerationSettings, LLMRequestError
from skebot_core.schemas import (
    AgentEventStatus,
    ComplexityLevel,
    TASK_ENVELOPE_EXAMPLE,
    TaskEnvelope,
    WorkflowStage,
)


class FailingLLMAdapter:
    def generate_text(self, prompt: str, settings: GenerationSettings) -> str:
        raise LLMRequestError("offline")

    def generate_json(self, prompt: str, schema, settings: GenerationSettings):
        raise LLMRequestError("offline")

    def generate_code(self, prompt: str, settings: GenerationSettings) -> str:
        raise LLMRequestError("offline")


class RecordingLLMAdapter:
    def __init__(self, draft: ContractBuilderDraft) -> None:
        self.draft = draft
        self.calls: list[tuple[str, GenerationSettings]] = []

    def generate_text(self, prompt: str, settings: GenerationSettings) -> str:
        raise AssertionError("generate_text should not be used by ContractBuilder")

    def generate_json(self, prompt: str, schema, settings: GenerationSettings):
        self.calls.append((prompt, settings))
        return self.draft

    def generate_code(self, prompt: str, settings: GenerationSettings) -> str:
        raise AssertionError("generate_code should not be used by ContractBuilder")


def make_task(
    prompt: str,
    runtime_payload: dict | None,
    *,
    existing_code: str | None = None,
) -> TaskEnvelope:
    payload = copy.deepcopy(TASK_ENVELOPE_EXAMPLE)
    payload["user_prompt"] = prompt
    payload["context"]["runtime_payload"] = runtime_payload
    payload["context"]["existing_code"] = existing_code
    return TaskEnvelope.model_validate(payload)


class ContractBuilderTest(unittest.TestCase):
    def test_builder_uses_llm_prompt_and_normalizes_vague_draft_fields(self) -> None:
        task = make_task(
            "Из полученного списка email получи последний",
            {"wf": {"vars": {"emails": ["a@example.com", "b@example.com"]}}},
        )
        adapter = RecordingLLMAdapter(
            ContractBuilderDraft(
                task_type="extraction_value",
                goal="Получить результат",
                inputs=[DraftInput(name="some data", path="some data")],
                outputs=[DraftOutput(name="result", value_type="string")],
                constraints=["use direct data access"],
            )
        )
        builder = ContractBuilder(adapter)

        contract = builder.build_contract(task)

        self.assertEqual(contract.inputs[0].path, "wf.vars.emails")
        self.assertEqual(contract.outputs[0].name, "lastEmail")
        self.assertIn("task_type:extraction_value", contract.constraints)
        self.assertIn("lua_shape:return_expression", contract.constraints)
        self.assertEqual(len(adapter.calls), 1)
        self.assertEqual(adapter.calls[0][1].prompt_template_id, "contract-builder.v1")
        self.assertIn("wf.vars.emails :: array<string>", adapter.calls[0][0])
        self.assertIn("не используй vague-поля", adapter.calls[0][0])

    def test_fallback_builder_produces_stable_contracts_for_typical_tasks(self) -> None:
        builder = ContractBuilder(FailingLLMAdapter())
        cases = [
            (
                make_task(
                    "Из полученного списка email получи последний",
                    {"wf": {"vars": {"emails": ["a@example.com", "b@example.com"]}}},
                ),
                "wf.vars.emails",
                "lastEmail",
                "task_type:extraction_value",
                "lua_shape:return_expression",
                False,
            ),
            (
                make_task(
                    "Возьми первого user из users",
                    {"wf": {"vars": {"users": [{"id": 1}, {"id": 2}]}}},
                ),
                "wf.vars.users",
                "firstUser",
                "task_type:extraction_value",
                "lua_shape:return_expression",
                False,
            ),
            (
                make_task(
                    "Отфильтруй только active users",
                    {"wf": {"vars": {"users": [{"id": 1, "active": True}, {"id": 2, "active": False}]}}},
                ),
                "wf.vars.users",
                "activeUsers",
                "task_type:filtering",
                "lua_shape:statement_block",
                False,
            ),
            (
                make_task(
                    "Преобразуй emails в список domain",
                    {"wf": {"vars": {"emails": ["a@example.com", "b@example.com"]}}},
                ),
                "wf.vars.emails",
                "emailDomains",
                "task_type:structure_transformation",
                "lua_shape:statement_block",
                False,
            ),
            (
                make_task(
                    "Сконвертируй createdAt timestamp в ISO",
                    {"wf": {"vars": {"createdAt": 1710000000}}},
                ),
                "wf.vars.createdAt",
                "isoTime",
                "task_type:time_conversion",
                "lua_shape:return_expression",
                False,
            ),
            (
                make_task(
                    "Увеличь counter в state на 1",
                    {"wf": {"state": {"counter": 3}}},
                ),
                "wf.state.counter",
                "updatedCounter",
                "task_type:stateful_update",
                "lua_shape:statement_block",
                False,
            ),
            (
                make_task(
                    "Дополни existing code проверкой на nil",
                    {"wf": {"vars": {"emails": ["a@example.com"]}}},
                    existing_code='{"lastEmail":"lua{return wf.vars.emails[#wf.vars.emails]}lua"}',
                ),
                "context.existing_code",
                "lastEmail",
                "task_type:code_extension",
                "lua_shape:return_expression",
                False,
            ),
            (
                make_task(
                    "Возьми phone из user profile",
                    {"wf": {"vars": {"user": {"profile": {"phone": "+79990000000"}}}}},
                ),
                "wf.vars.user.profile.phone",
                "phone",
                "task_type:extraction_value",
                "lua_shape:return_expression",
                False,
            ),
            (
                make_task(
                    "Сконвертируй createdAt в нужный формат",
                    {"wf": {"vars": {"createdAt": 1710000000}}},
                ),
                "wf.vars.createdAt",
                "convertedTime",
                "task_type:time_conversion",
                "lua_shape:return_expression",
                True,
            ),
        ]

        for task, expected_path, expected_output, task_type_constraint, shape_constraint, is_incomplete in cases:
            with self.subTest(prompt=task.user_prompt):
                contract = builder.build_contract(task)
                self.assertEqual(contract.inputs[0].path, expected_path)
                self.assertEqual(contract.outputs[0].name, expected_output)
                self.assertIn(task_type_constraint, contract.constraints)
                self.assertIn(shape_constraint, contract.constraints)
                self.assertFalse(any(item.path in {"some data", "input"} for item in contract.inputs))
                self.assertTrue(all(item.path.count(".") >= 1 for item in contract.inputs))
                self.assertEqual(contract.incomplete_task, is_incomplete)
                if is_incomplete:
                    self.assertGreaterEqual(len(contract.clarification_questions), 1)
                if expected_output == "activeUsers":
                    self.assertIn("lua_helpers:_utils.array.new", contract.constraints)

    def test_builder_persists_contract_versions_to_artifact_store(self) -> None:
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
            current_stage=WorkflowStage.CONTRACT_BUILD,
            complexity_level=ComplexityLevel.SIMPLE,
        )
        builder = ContractBuilder(FailingLLMAdapter(), artifact_store=store)
        task = make_task(
            "Из полученного списка email получи последний",
            {"wf": {"vars": {"emails": ["a@example.com", "b@example.com"]}}},
        )

        contract_v1 = builder.build_contract(task, job_id=job.id)
        contract_v2 = builder.build_contract(task, job_id=job.id)
        history = store.get_job_history(job.id)

        self.assertEqual(contract_v1.version, 1)
        self.assertEqual(contract_v2.version, 2)
        self.assertEqual([item.version for item in history.artifacts], [1, 2])
        self.assertEqual(len(history.events), 2)


if __name__ == "__main__":
    unittest.main()
