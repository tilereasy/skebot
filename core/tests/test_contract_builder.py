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
    RegenerationBrief,
    ReviewArtifactType,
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
    def test_time_conversion_from_date_and_time_parts_uses_two_inputs_and_compose_constraint(self) -> None:
        task = make_task(
            "Преобразуй время из формата 'YYYYMMDD' и 'HHMMSS' в строку в формате ISO 8601 с использованием Lua.",
            {"wf": {"vars": {"json": {"IDOC": {"ZCDF_HEAD": {"DATUM": "20231015", "TIME": "153000"}}}}}},
        )
        builder = ContractBuilder(FailingLLMAdapter())

        contract = builder.build_contract(task)

        self.assertEqual(
            [item.path for item in contract.inputs],
            ["wf.vars.json.IDOC.ZCDF_HEAD.DATUM", "wf.vars.json.IDOC.ZCDF_HEAD.TIME"],
        )
        self.assertIn("time_source_format:date_plus_time_parts", contract.constraints)
        self.assertIn("time_secondary_source_format:time_hhmmss", contract.constraints)
        self.assertIn("time_composition:compose_from_parts", contract.constraints)

    def test_structure_transformation_prefers_nested_normalize_field_from_runtime_keys(self) -> None:
        task = make_task(
            "Как преобразовать структуру данных так, чтобы все элементы items в ZCDF_PACKAGES всегда были представлены в виде массивов, даже если они изначально не являются массивами",
            {
                "wf": {
                    "vars": {
                        "json": {
                            "IDOC": {
                                "ZCDF_HEAD": {
                                    "ZCDF_PACKAGES": [
                                        {"items": [{"sku": "A"}, {"sku": "B"}]},
                                        {"items": {"sku": "C"}},
                                    ]
                                }
                            }
                        }
                    }
                }
            },
        )
        builder = ContractBuilder(FailingLLMAdapter())

        contract = builder.build_contract(task)

        self.assertIn("normalize_field:items", contract.constraints)
        self.assertIn("normalization_rule:ensure_array_at_path:items", contract.constraints)

    def test_code_extension_infers_semantic_output_key_for_derived_binding(self) -> None:
        task = make_task(
            "Добавь переменную с квадратом числа",
            {"wf": {"vars": {}}},
            existing_code='{"num":"lua{return tonumber(\'5\')}lua"}',
        )
        builder = ContractBuilder(FailingLLMAdapter())

        contract = builder.build_contract(task)

        self.assertEqual([item.name for item in contract.outputs], ["num", "squared"])
        self.assertIn("extension_mode:add_derived_binding", contract.constraints)

    def test_regeneration_brief_rewrites_vague_input_name_to_path_alias(self) -> None:
        task = make_task(
            "Возьми данные из точного runtime path и верни результат",
            {"wf": {"vars": {"RESTbody": {"result": [{"id": 1}]}}}},
        )
        adapter = RecordingLLMAdapter(
            ContractBuilderDraft(
                task_type="extraction_value",
                goal="Получить result",
                inputs=[DraftInput(name="result", path="wf.vars.RESTbody.result", type="array<object>")],
                outputs=[DraftOutput(name="result", value_type="array<object>")],
                constraints=["use direct data access"],
            )
        )
        regeneration_brief = RegenerationBrief(
            regeneration_brief_id="3f9f8fdf-4e57-43fe-8d6e-d4e5a5a4c2bc",
            version=1,
            target_artifact_type=ReviewArtifactType.CONTRACT,
            target_artifact_version=1,
            source_stage=WorkflowStage.CONTRACT_REVIEW,
            trigger_review_id="3539d4ef-64eb-4e80-b9ba-a3314f77b00d",
            reason_codes=["vague_input_name"],
            missing_requirements=[],
            hallucinated_requirements=[],
            weakened_requirements=["Input использует vague name."],
            clarification_questions=[],
            artifact_fingerprint="contract:result",
            review_fingerprint="contract:regenerate:vague_input_name",
            strategy_level=1,
            required_changes=["Заменить vague input.name на alias из path."],
            do_not_repeat=["Не использовать result/value/data для inputs."],
        )
        builder = ContractBuilder(adapter)

        contract = builder.build_contract(task, regeneration_brief=regeneration_brief)

        self.assertEqual(contract.inputs[0].path, "wf.vars.RESTbody.result")
        self.assertEqual(contract.inputs[0].name, "restbodyResult")
        self.assertIn("regeneration_brief", adapter.calls[0][0])
        self.assertIn("vague_input_name", adapter.calls[0][0])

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

    def test_field_projection_prompt_adds_selection_fields_and_specific_behavior(self) -> None:
        task = make_task(
            "Для полученных данных очисти значения переменных ID, ENTITY_ID, CALL",
            {
                "wf": {
                    "vars": {
                        "RESTbody": {
                            "result": [
                                {"ID": 1, "ENTITY_ID": 2, "CALL": "x", "OTHER": "drop"},
                            ]
                        }
                    }
                }
            },
        )
        builder = ContractBuilder(FailingLLMAdapter())

        contract = builder.build_contract(task)

        self.assertEqual(contract.inputs[0].path, "wf.vars.RESTbody.result")
        self.assertIn("task_type:field_projection", contract.constraints)
        self.assertIn("selection_fields:ID|ENTITY_ID|CALL", contract.constraints)
        self.assertTrue(any("ID, ENTITY_ID, CALL" in line for line in contract.expected_behavior))
        self.assertIn("ID, ENTITY_ID, CALL", contract.goal)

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
                    "Очисти поля ID, ENTITY_ID, CALL в ответе",
                    {
                        "wf": {
                            "vars": {
                                "RESTbody": {
                                    "result": [
                                        {"ID": 1, "ENTITY_ID": 2, "CALL": "x", "OTHER": "drop"}
                                    ]
                                }
                            }
                        }
                    },
                ),
                "wf.vars.RESTbody.result",
                "restbodyResult",
                "task_type:field_projection",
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
