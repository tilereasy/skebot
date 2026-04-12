from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

from skebot_core.artifact_store import ArtifactStoreConfig, SQLiteArtifactStore
from skebot_core.contract_reviewer import (
    ComplexityEstimateDraft,
    ContractReviewDraft,
    ContractReviewer,
)
from skebot_core.llm_adapter import GenerationSettings, LLMRequestError
from skebot_core.schemas import (
    AgentEventStatus,
    COMPLEXITY_ESTIMATE_EXAMPLE,
    CONTRACT_EXAMPLE,
    ComplexityLevel,
    Contract,
    ReviewDecisionType,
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
    def __init__(self, draft: ContractReviewDraft) -> None:
        self.draft = draft
        self.calls: list[tuple[str, GenerationSettings]] = []

    def generate_text(self, prompt: str, settings: GenerationSettings) -> str:
        raise AssertionError("generate_text should not be used by ContractReviewer")

    def generate_json(self, prompt: str, schema, settings: GenerationSettings):
        self.calls.append((prompt, settings))
        return self.draft

    def generate_code(self, prompt: str, settings: GenerationSettings) -> str:
        raise AssertionError("generate_code should not be used by ContractReviewer")


def make_task(prompt: str, runtime_payload: dict | None, *, existing_code: str | None = None) -> TaskEnvelope:
    payload = copy.deepcopy(TASK_ENVELOPE_EXAMPLE)
    payload["user_prompt"] = prompt
    payload["context"]["runtime_payload"] = runtime_payload
    payload["context"]["existing_code"] = existing_code
    return TaskEnvelope.model_validate(payload)


def make_contract(task: TaskEnvelope, **overrides) -> Contract:
    payload = copy.deepcopy(CONTRACT_EXAMPLE)
    payload["task_id"] = str(task.task_id)
    payload["constraints"] = [
        "task_type:extraction_value",
        "use_direct_data_access",
        "no_jsonpath",
        "wrap_lua_in_jsonstring",
        "prefer_minimal_solution",
        "respect_lowcode_runtime",
        "json_output_key:lastEmail",
        "lua_shape:return_expression",
        "lua_helpers:none",
    ]
    payload.update(overrides)
    return Contract.model_validate(payload)


class ContractReviewerTest(unittest.TestCase):
    def test_reviewer_rejects_time_conversion_contract_without_compose_from_parts(self) -> None:
        task = make_task(
            "Преобразуй время из формата 'YYYYMMDD' и 'HHMMSS' в строку в формате ISO 8601 с использованием Lua.",
            {"wf": {"vars": {"json": {"IDOC": {"ZCDF_HEAD": {"DATUM": "20231015", "TIME": "153000"}}}}}},
        )
        contract = make_contract(
            task,
            goal="Сконвертировать значение времени и вернуть isoTime",
            expected_behavior=[
                "Считать time из wf.vars.json.IDOC.ZCDF_HEAD.TIME",
                "Вернуть сконвертированное время в ключе isoTime",
            ],
            inputs=[
                {
                    "name": "time",
                    "path": "wf.vars.json.IDOC.ZCDF_HEAD.TIME",
                    "source": "wf.vars.json.IDOC.ZCDF_HEAD",
                    "type": "string",
                    "required": True,
                }
            ],
            outputs=[{"name": "isoTime", "format": "json_lua_binding", "value_type": "string"}],
            constraints=[
                "task_type:time_conversion",
                "time_target_format:iso",
                "time_source_format:time_hhmmss",
                "time_composition:single_input",
                "use_direct_data_access",
                "no_jsonpath",
                "wrap_lua_in_jsonstring",
                "prefer_minimal_solution",
                "respect_lowcode_runtime",
                "json_output_key:isoTime",
                "lua_shape:return_expression",
                "lua_helpers:none",
            ],
        )
        reviewer = ContractReviewer(FailingLLMAdapter())

        review, _ = reviewer.review_contract(task, contract)

        self.assertEqual(review.decision, ReviewDecisionType.REGENERATE)
        self.assertIn("missing_time_part_input", review.reason_codes)
        self.assertIn("missing_time_composition", review.reason_codes)

    def test_reviewer_rejects_wrong_normalize_field_for_array_normalization(self) -> None:
        task = make_task(
            "Как преобразовать структуру данных так, чтобы все элементы items в ZCDF_PACKAGES всегда были представлены в виде массивов",
            {
                "wf": {
                    "vars": {
                        "json": {
                            "IDOC": {
                                "ZCDF_HEAD": {
                                    "ZCDF_PACKAGES": [
                                        {"items": [{"sku": "A"}]},
                                        {"items": {"sku": "B"}},
                                    ]
                                }
                            }
                        }
                    }
                }
            },
        )
        contract = make_contract(
            task,
            goal="Преобразовать данные из wf.vars.json.IDOC.ZCDF_HEAD.ZCDF_PACKAGES и вернуть transformedZcdfPackages",
            expected_behavior=[
                "Считать zcdfPackages из wf.vars.json.IDOC.ZCDF_HEAD.ZCDF_PACKAGES",
                "Вернуть преобразованный результат в ключе transformedZcdfPackages",
            ],
            inputs=[
                {
                    "name": "zcdfPackages",
                    "path": "wf.vars.json.IDOC.ZCDF_HEAD.ZCDF_PACKAGES",
                    "source": "wf.vars.json.IDOC.ZCDF_HEAD",
                    "type": "array<object>",
                    "required": True,
                }
            ],
            outputs=[{"name": "transformedZcdfPackages", "format": "json_lua_binding", "value_type": "array<object>"}],
            constraints=[
                "task_type:structure_transformation",
                "normalize_field:ZCDF_PACKAGES",
                "normalization_rule:ensure_array_at_path:ZCDF_PACKAGES",
                "mutation_mode:return_transformed_copy",
                "output_shape:array<object>",
                "use_direct_data_access",
                "no_jsonpath",
                "wrap_lua_in_jsonstring",
                "prefer_minimal_solution",
                "respect_lowcode_runtime",
                "json_output_key:transformedZcdfPackages",
                "lua_shape:statement_block",
                "lua_helpers:_utils.array.new",
            ],
        )
        reviewer = ContractReviewer(FailingLLMAdapter())

        review, _ = reviewer.review_contract(task, contract)

        self.assertEqual(review.decision, ReviewDecisionType.REGENERATE)
        self.assertIn("wrong_normalize_field", review.reason_codes)

    def test_reviewer_rejects_code_extension_without_inferred_derived_output(self) -> None:
        task = make_task(
            "Добавь переменную с квадратом числа",
            {"wf": {"vars": {}}},
            existing_code='{"num":"lua{return tonumber(\'5\')}lua"}',
        )
        contract = make_contract(
            task,
            goal="Доработать existing_code, сохранив существующие bindings",
            expected_behavior=["Сохранить совместимость по выходному ключу num"],
            inputs=[
                {
                    "name": "existingCode",
                    "path": "context.existing_code",
                    "source": "context",
                    "type": "string",
                    "required": True,
                }
            ],
            outputs=[{"name": "num", "format": "json_lua_binding", "value_type": "number"}],
            constraints=[
                "task_type:code_extension",
                "extension_source:existing_code",
                "preserve_existing_interface:true",
                "extension_mode:augment_bindings",
                "existing_binding_keys:num",
                "use_direct_data_access",
                "no_jsonpath",
                "wrap_lua_in_jsonstring",
                "prefer_minimal_solution",
                "respect_lowcode_runtime",
                "json_output_key:num",
                "lua_shape:return_expression",
                "lua_helpers:none",
                "preserve_existing_code_structure",
            ],
        )
        reviewer = ContractReviewer(FailingLLMAdapter())

        review, _ = reviewer.review_contract(task, contract)

        self.assertEqual(review.decision, ReviewDecisionType.REGENERATE)
        self.assertIn("missing_extension_output", review.reason_codes)

    def test_reviewer_uses_llm_prompt_and_can_approve_precise_contract(self) -> None:
        task = make_task(
            "Из полученного списка email получи последний",
            {"wf": {"vars": {"emails": ["a@example.com", "b@example.com"]}}},
        )
        contract = make_contract(task)
        adapter = RecordingLLMAdapter(
            ContractReviewDraft(
                decision="approve",
                summary="Контракт ок",
                complexity=ComplexityEstimateDraft(level="simple", score=25, notes="Задача локальная."),
            )
        )
        reviewer = ContractReviewer(adapter)

        review, complexity = reviewer.review_contract(task, contract)

        self.assertEqual(review.decision, ReviewDecisionType.APPROVE)
        self.assertEqual(review.summary, "Контракт ок")
        self.assertEqual(complexity.level, ComplexityLevel.SIMPLE)
        self.assertEqual(len(adapter.calls), 1)
        self.assertEqual(adapter.calls[0][1].prompt_template_id, "contract-reviewer.v1")
        self.assertIn("wf.vars.emails :: array<string>", adapter.calls[0][0])
        self.assertIn("missing_requirements", adapter.calls[0][0])

    def test_fallback_reviewer_approves_precise_contract(self) -> None:
        task = make_task(
            "Из полученного списка email получи последний",
            {"wf": {"vars": {"emails": ["a@example.com", "b@example.com"]}}},
        )
        contract = make_contract(task)
        reviewer = ContractReviewer(FailingLLMAdapter())

        review, complexity = reviewer.review_contract(task, contract)

        self.assertEqual(review.decision, ReviewDecisionType.APPROVE)
        self.assertFalse(review.needs_user_clarification)
        self.assertEqual(review.missing_requirements, [])
        self.assertEqual(review.hallucinated_requirements, [])
        self.assertEqual(review.weakened_requirements, [])
        self.assertEqual(complexity.level, ComplexityLevel.SIMPLE)
        self.assertLessEqual(complexity.score, 30)

    def test_fallback_reviewer_requests_regeneration_for_bad_contract(self) -> None:
        task = make_task(
            "Из полученного списка email получи последний",
            {"wf": {"vars": {"emails": ["a@example.com", "b@example.com"]}}},
        )
        payload = copy.deepcopy(CONTRACT_EXAMPLE)
        payload["task_id"] = str(task.task_id)
        payload["goal"] = "Обработать данные"
        payload["expected_behavior"] = ["Обработать данные"]
        payload["inputs"][0]["name"] = "data"
        payload["inputs"][0]["path"] = "wf.vars.mail"
        payload["outputs"][0]["name"] = "result"
        payload["outputs"][0]["format"] = "json"
        payload["constraints"] = []
        payload["edge_cases"] = []
        contract = Contract.model_validate(payload)
        reviewer = ContractReviewer(FailingLLMAdapter())

        review, complexity = reviewer.review_contract(task, contract)

        self.assertEqual(review.decision, ReviewDecisionType.REGENERATE)
        self.assertGreaterEqual(len(review.reason_codes), 1)
        self.assertGreaterEqual(len(review.hallucinated_requirements), 1)
        self.assertGreaterEqual(len(review.weakened_requirements), 1)
        self.assertIn("последний элемент", " ".join(review.missing_requirements).casefold())
        self.assertEqual(complexity.level, ComplexityLevel.MEDIUM)
        self.assertGreaterEqual(complexity.score, 26)

    def test_fallback_reviewer_requests_user_clarification_for_incomplete_task(self) -> None:
        task = make_task(
            "Сконвертируй createdAt в нужный формат",
            {"wf": {"vars": {"createdAt": 1710000000}}},
        )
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
        contract = Contract.model_validate(payload)
        reviewer = ContractReviewer(FailingLLMAdapter())

        review, complexity = reviewer.review_contract(task, contract)

        self.assertEqual(review.decision, ReviewDecisionType.CLARIFY_USER)
        self.assertTrue(review.needs_user_clarification)
        self.assertGreaterEqual(len(review.clarification_questions), 1)
        self.assertIn("в какой формат", review.clarification_questions[0].casefold())
        self.assertEqual(complexity.level, ComplexityLevel.MEDIUM)
        self.assertEqual(complexity.max_total_iterations, COMPLEXITY_ESTIMATE_EXAMPLE["max_total_iterations"])

    def test_reviewer_approves_field_projection_contract_with_selection_fields(self) -> None:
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
        contract = make_contract(
            task,
            goal="Очистить структуру из wf.vars.RESTbody.result, сохранив только поля ID, ENTITY_ID, CALL, и вернуть restbodyResult",
            expected_behavior=[
                "Считать restbodyResult из wf.vars.RESTbody.result",
                "Вернуть результат в ключе restbodyResult, сохранив в каждом объекте только поля ID, ENTITY_ID, CALL",
            ],
            inputs=[
                {
                    "name": "restbodyResult",
                    "path": "wf.vars.RESTbody.result",
                    "source": "wf.vars.RESTbody",
                    "type": "array<object>",
                    "required": True,
                }
            ],
            outputs=[
                {
                    "name": "restbodyResult",
                    "format": "json_lua_binding",
                    "value_type": "array<object>",
                }
            ],
            constraints=[
                "task_type:field_projection",
                "selection_fields:ID|ENTITY_ID|CALL",
                "projection_mode:allowlist",
                "use_direct_data_access",
                "no_jsonpath",
                "wrap_lua_in_jsonstring",
                "prefer_minimal_solution",
                "respect_lowcode_runtime",
                "json_output_key:restbodyResult",
                "lua_shape:statement_block",
                "lua_helpers:_utils.array.new",
            ],
            edge_cases=[
                "Пустой массив по пути wf.vars.RESTbody.result",
                "Поле wf.vars.RESTbody.result отсутствует",
                "Значение по пути wf.vars.RESTbody.result не соответствует типу array<object>",
            ],
        )
        reviewer = ContractReviewer(FailingLLMAdapter())

        review, _complexity = reviewer.review_contract(task, contract)

        self.assertEqual(review.decision, ReviewDecisionType.APPROVE)

    def test_reviewer_persists_clarification_request_when_user_input_is_required(self) -> None:
        tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(tempdir.cleanup)
        store = SQLiteArtifactStore(
            ArtifactStoreConfig(database_path=str(Path(tempdir.name) / "artifact-store.sqlite3"))
        )
        session = store.create_session(TASK_ENVELOPE_EXAMPLE["ui_settings"])
        job = store.create_job(
            session.id,
            status=AgentEventStatus.IN_PROGRESS,
            current_stage=WorkflowStage.CONTRACT_REVIEW,
            complexity_level=ComplexityLevel.SIMPLE,
        )
        task = make_task(
            "Сконвертируй createdAt в нужный формат",
            {"wf": {"vars": {"createdAt": 1710000000}}},
        )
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
        contract = Contract.model_validate(payload)
        reviewer = ContractReviewer(FailingLLMAdapter(), artifact_store=store)

        review, _ = reviewer.review_contract(task, contract, job_id=job.id)
        stored_job = store.get_job(job.id)
        clarifications = store.list_job_clarification_requests(job.id)
        task_history = store.list_job_artifacts(job.id, artifact_type="task_envelope")

        self.assertEqual(review.decision, ReviewDecisionType.CLARIFY_USER)
        self.assertEqual(stored_job.status, AgentEventStatus.WAITING_USER_CLARIFICATION)
        self.assertEqual(stored_job.current_stage, WorkflowStage.USER_CLARIFICATION)
        self.assertEqual(len(clarifications), 1)
        self.assertEqual(clarifications[0].contract_version, contract.version)
        self.assertEqual(
            clarifications[0].entries[0].question,
            "В какой формат нужно конвертировать время: ISO 8601, unix timestamp или другой?",
        )
        self.assertEqual([artifact.version for artifact in task_history], [1])

    def test_reviewer_persists_review_and_complexity_artifacts(self) -> None:
        tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(tempdir.cleanup)
        store = SQLiteArtifactStore(
            ArtifactStoreConfig(database_path=str(Path(tempdir.name) / "artifact-store.sqlite3"))
        )
        session = store.create_session(TASK_ENVELOPE_EXAMPLE["ui_settings"])
        job = store.create_job(
            session.id,
            status=AgentEventStatus.IN_PROGRESS,
            current_stage=WorkflowStage.CONTRACT_REVIEW,
            complexity_level=ComplexityLevel.SIMPLE,
        )
        task = make_task(
            "Из полученного списка email получи последний",
            {"wf": {"vars": {"emails": ["a@example.com", "b@example.com"]}}},
        )
        contract = make_contract(task)
        reviewer = ContractReviewer(FailingLLMAdapter(), artifact_store=store)

        review, complexity = reviewer.review_contract(task, contract, job_id=job.id)
        history = store.get_job_history(job.id)
        stored_job = store.get_job(job.id)

        self.assertEqual(review.decision, ReviewDecisionType.APPROVE)
        self.assertEqual(
            [artifact.artifact_type for artifact in history.artifacts],
            ["complexity_estimate", "contract_review_decision", "task_envelope"],
        )
        self.assertEqual([artifact.version for artifact in history.artifacts], [1, 1, 1])
        self.assertEqual(len(history.events), 1)
        self.assertEqual(stored_job.complexity_level, complexity.level)
        self.assertEqual(stored_job.current_stage, WorkflowStage.CONTRACT_REVIEW)


if __name__ == "__main__":
    unittest.main()
