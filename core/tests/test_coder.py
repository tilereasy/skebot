from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from skebot_core.artifact_store import ArtifactStoreConfig, SQLiteArtifactStore
from skebot_core.coder import CodeCandidateDraft, CodeEditContext, Coder
from skebot_core.llm_adapter import GenerationSettings, LLMRequestError
from skebot_core.schemas import (
    AgentEventStatus,
    CODE_CANDIDATE_EXAMPLE,
    CONTRACT_EXAMPLE,
    REPAIR_BRIEF_EXAMPLE,
    CodeCandidateSource,
    ComplexityLevel,
    Contract,
    RepairBrief,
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
    def __init__(self, draft: CodeCandidateDraft) -> None:
        self.draft = draft
        self.calls: list[tuple[str, GenerationSettings]] = []

    def generate_text(self, prompt: str, settings: GenerationSettings) -> str:
        raise AssertionError("generate_text should not be used by Coder")

    def generate_json(self, prompt: str, schema, settings: GenerationSettings):
        self.calls.append((prompt, settings))
        return self.draft

    def generate_code(self, prompt: str, settings: GenerationSettings) -> str:
        raise AssertionError("generate_code should not be used by Coder")


def make_contract(**overrides) -> Contract:
    payload = copy.deepcopy(CONTRACT_EXAMPLE)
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


def make_repair_brief(**overrides) -> RepairBrief:
    payload = copy.deepcopy(REPAIR_BRIEF_EXAMPLE)
    payload.update(overrides)
    return RepairBrief.model_validate(payload)


class CoderTest(unittest.TestCase):
    def test_generate_from_contract_uses_separate_prompt_and_wraps_lowcode_payload(self) -> None:
        contract = make_contract()
        adapter = RecordingLLMAdapter(
            CodeCandidateDraft(
                code="wf.vars.emails[#wf.vars.emails]",
                retrieval_refs=["template:last-array-element"],
            )
        )
        coder = Coder(adapter)

        candidate = coder.generate_from_contract(contract, retrieval_hints=["template:last-array-element"])
        code_payload = json.loads(candidate.code)

        self.assertEqual(candidate.created_from, CodeCandidateSource.CONTRACT)
        self.assertEqual(candidate.interface_summary.output_binding_keys, ["lastEmail"])
        self.assertEqual(list(code_payload.keys()), ["lastEmail"])
        self.assertEqual(code_payload["lastEmail"], "lua{return wf.vars.emails[#wf.vars.emails]}lua")
        self.assertEqual(candidate.retrieval_refs, ["template:last-array-element"])
        self.assertEqual(len(adapter.calls), 1)
        self.assertEqual(adapter.calls[0][1].prompt_template_id, "coder_from_contract.v1")
        self.assertIn("allowed_change_areas", adapter.calls[0][0])

    def test_fallback_generate_from_contract_builds_code_candidate_artifact(self) -> None:
        contract = make_contract()
        coder = Coder(FailingLLMAdapter())

        candidate = coder.generate_from_contract(contract, retrieval_hints=["template:last-array-element"])
        code_payload = json.loads(candidate.code)

        self.assertEqual(candidate.created_from, CodeCandidateSource.CONTRACT)
        self.assertEqual(candidate.mode.value, "lowcode_binding")
        self.assertEqual(candidate.interface_summary.output_binding_keys, ["lastEmail"])
        self.assertEqual(list(code_payload.keys()), ["lastEmail"])
        self.assertIn("lua{return", code_payload["lastEmail"])
        self.assertEqual(candidate.retrieval_refs, ["template:last-array-element"])

    def test_fallback_generate_from_contract_builds_field_projection_code(self) -> None:
        contract = make_contract(
            goal="Очистить структуру из wf.vars.RESTbody.result, сохранив только поля ID, ENTITY_ID, CALL",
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
        )
        coder = Coder(FailingLLMAdapter())

        candidate = coder.generate_from_contract(contract)
        code_payload = json.loads(candidate.code)

        self.assertIn("projected['ID']", code_payload["restbodyResult"])
        self.assertIn("projected['ENTITY_ID']", code_payload["restbodyResult"])
        self.assertIn("projected['CALL']", code_payload["restbodyResult"])

    def test_generate_from_contract_requires_edit_context_for_code_extension(self) -> None:
        contract = make_contract(
            constraints=[
                "task_type:code_extension",
                "use_direct_data_access",
                "wrap_lua_in_jsonstring",
                "json_output_key:lastEmail",
                "lua_shape:return_expression",
                "lua_helpers:none",
                "preserve_existing_code_structure",
            ],
            inputs=[
                {
                    "name": "existingCode",
                    "path": "context.existing_code",
                    "source": "context",
                    "type": "string",
                    "required": True,
                }
            ],
        )
        coder = Coder(FailingLLMAdapter())

        with self.assertRaises(ValueError):
            coder.generate_from_contract(contract)

    def test_fallback_generate_from_contract_builds_time_conversion_from_parts(self) -> None:
        contract = make_contract(
            goal="Сконвертировать значения из wf.vars.json.IDOC.ZCDF_HEAD.DATUM и wf.vars.json.IDOC.ZCDF_HEAD.TIME и вернуть isoTime",
            expected_behavior=[
                "Считать datum из wf.vars.json.IDOC.ZCDF_HEAD.DATUM",
                "Считать time из wf.vars.json.IDOC.ZCDF_HEAD.TIME",
                "Вернуть сконвертированное время в ключе isoTime",
            ],
            inputs=[
                {
                    "name": "datum",
                    "path": "wf.vars.json.IDOC.ZCDF_HEAD.DATUM",
                    "source": "wf.vars.json.IDOC.ZCDF_HEAD",
                    "type": "string",
                    "required": True,
                },
                {
                    "name": "time",
                    "path": "wf.vars.json.IDOC.ZCDF_HEAD.TIME",
                    "source": "wf.vars.json.IDOC.ZCDF_HEAD",
                    "type": "string",
                    "required": True,
                },
            ],
            outputs=[{"name": "isoTime", "format": "json_lua_binding", "value_type": "string"}],
            constraints=[
                "task_type:time_conversion",
                "time_target_format:iso",
                "time_source_format:date_plus_time_parts",
                "time_secondary_source_format:time_hhmmss",
                "time_composition:compose_from_parts",
                "use_direct_data_access",
                "no_jsonpath",
                "wrap_lua_in_jsonstring",
                "prefer_minimal_solution",
                "respect_lowcode_runtime",
                "json_output_key:isoTime",
                "lua_shape:statement_block",
                "lua_helpers:none",
            ],
        )
        coder = Coder(FailingLLMAdapter())

        candidate = coder.generate_from_contract(contract)
        code_payload = json.loads(candidate.code)

        self.assertIn("local date_value = wf.vars.json.IDOC.ZCDF_HEAD.DATUM", code_payload["isoTime"])
        self.assertIn("local time_value = wf.vars.json.IDOC.ZCDF_HEAD.TIME", code_payload["isoTime"])
        self.assertIn("string.format('%s-%s-%sT%s:%s:%s.00000Z'", code_payload["isoTime"])

    def test_fallback_generate_from_contract_adds_semantic_code_extension_binding(self) -> None:
        contract = make_contract(
            goal="Доработать existing_code, сохранив существующие bindings и добавив squared",
            expected_behavior=[
                "Сохранить существующие binding keys и вернуть расширенный binding map с ключами num, squared"
            ],
            inputs=[
                {
                    "name": "existingCode",
                    "path": "context.existing_code",
                    "source": "context",
                    "type": "string",
                    "required": True,
                }
            ],
            outputs=[
                {"name": "num", "format": "json_lua_binding", "value_type": "number"},
                {"name": "squared", "format": "json_lua_binding", "value_type": "number"},
            ],
            constraints=[
                "task_type:code_extension",
                "extension_source:existing_code",
                "preserve_existing_interface:true",
                "extension_mode:add_derived_binding",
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
        coder = Coder(FailingLLMAdapter())
        edit_context = CodeEditContext(
            original_code='{"num":"lua{return tonumber(\'5\')}lua"}',
            allowed_change_areas=["binding map"],
        )

        candidate = coder.generate_from_contract(contract, edit_context=edit_context)
        code_payload = json.loads(candidate.code)

        self.assertEqual(sorted(code_payload.keys()), ["num", "squared"])
        self.assertIn("return value * value", code_payload["squared"])
        self.assertNotIn("None", code_payload["squared"])

    def test_invalid_python_sentinel_from_llm_falls_back_to_heuristic_code(self) -> None:
        contract = make_contract()
        adapter = RecordingLLMAdapter(
            CodeCandidateDraft(
                code='{"lastEmail":"lua{local value = None\\nif value == nil then return nil end\\nreturn value}lua"}'
            )
        )
        coder = Coder(adapter)

        candidate = coder.generate_from_contract(contract)
        code_payload = json.loads(candidate.code)

        self.assertNotIn("None", code_payload["lastEmail"])
        self.assertIn("lua{return", code_payload["lastEmail"])

    def test_generate_from_repair_brief_uses_separate_prompt_and_persists_edit_context(self) -> None:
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
            current_stage=WorkflowStage.REPAIR_GENERATION,
            complexity_level=ComplexityLevel.MEDIUM,
        )
        original_code = CODE_CANDIDATE_EXAMPLE["code"]
        brief = make_repair_brief(contract_id=str(uuid4()))
        adapter = RecordingLLMAdapter(
            CodeCandidateDraft(
                code='{"lastEmail":"lua{return nil}lua"}',
                retrieval_refs=["template:guard-nil"],
            )
        )
        coder = Coder(adapter, artifact_store=store)
        edit_context = CodeEditContext(
            original_code=original_code,
            allowed_change_areas=["lua body for key lastEmail"],
        )

        candidate = coder.generate_from_repair_brief(
            brief,
            retrieval_hints=["template:guard-nil"],
            edit_context=edit_context,
            job_id=job.id,
        )
        history = store.get_job_history(job.id)
        stored_job = store.get_job(job.id)

        self.assertEqual(candidate.created_from, CodeCandidateSource.REPAIR_BRIEF)
        self.assertEqual(candidate.interface_summary.output_binding_keys, ["lastEmail"])
        self.assertEqual(adapter.calls[0][1].prompt_template_id, "coder_from_repair_brief.v1")
        self.assertIn("fix_targets", adapter.calls[0][0])
        self.assertEqual(
            [artifact.artifact_type for artifact in history.artifacts],
            ["code_candidate", "code_edit_context"],
        )
        self.assertEqual(stored_job.current_stage, WorkflowStage.REPAIR_GENERATION)
        self.assertEqual(len(history.events), 1)
        self.assertEqual(history.events[0].stage, WorkflowStage.REPAIR_GENERATION)

    def test_generate_from_repair_brief_keeps_statement_block_without_invalid_return_prefix(self) -> None:
        original_code = CODE_CANDIDATE_EXAMPLE["code"]
        brief = make_repair_brief(contract_id=str(uuid4()))
        adapter = RecordingLLMAdapter(
            CodeCandidateDraft(
                code="\n".join(
                    [
                        "local source = wf.vars.emails",
                        "if type(source) ~= 'table' or #source == 0 then return nil end",
                        "return source[#source]",
                    ]
                )
            )
        )
        coder = Coder(adapter)
        edit_context = CodeEditContext(
            original_code=original_code,
            allowed_change_areas=["lua body for key lastEmail"],
        )

        candidate = coder.generate_from_repair_brief(
            brief,
            retrieval_hints=[],
            edit_context=edit_context,
        )
        code_payload = json.loads(candidate.code)

        self.assertEqual(
            code_payload["lastEmail"],
            "lua{local source = wf.vars.emails\nif type(source) ~= 'table' or #source == 0 then return nil end\nreturn source[#source]}lua",
        )
        self.assertNotIn("lua{return local", code_payload["lastEmail"])

    def test_generate_from_repair_brief_marks_noop_repairs(self) -> None:
        original_code = CODE_CANDIDATE_EXAMPLE["code"]
        brief = make_repair_brief(contract_id=str(uuid4()))
        adapter = RecordingLLMAdapter(CodeCandidateDraft(code=original_code))
        coder = Coder(adapter)
        edit_context = CodeEditContext(
            original_code=original_code,
            allowed_change_areas=["lua body for key lastEmail"],
        )

        candidate = coder.generate_from_repair_brief(
            brief,
            retrieval_hints=[],
            edit_context=edit_context,
        )

        self.assertTrue(candidate.no_repair_applied)

    def test_fallback_generate_from_repair_brief_repairs_existing_code_shape(self) -> None:
        original_code = CODE_CANDIDATE_EXAMPLE["code"]
        brief = make_repair_brief()
        coder = Coder(FailingLLMAdapter())
        edit_context = CodeEditContext(
            original_code=original_code,
            allowed_change_areas=["lua body for key lastEmail"],
        )

        candidate = coder.generate_from_repair_brief(
            brief,
            retrieval_hints=["template:guard-nil"],
            edit_context=edit_context,
        )
        code_payload = json.loads(candidate.code)

        self.assertEqual(candidate.created_from, CodeCandidateSource.REPAIR_BRIEF)
        self.assertEqual(list(code_payload.keys()), ["lastEmail"])
        self.assertIn("lua{", code_payload["lastEmail"])
        self.assertNotIn("lua{return local", code_payload["lastEmail"])

    def test_repair_fallback_stays_syntax_safe_for_projection_tasks_without_llm(self) -> None:
        original_code = '{"restbodyResult":"lua{return wf.vars.RESTbody.result}lua"}'
        brief = make_repair_brief(
            affected_output_keys=["restbodyResult"],
            suggested_strategy="project_selected_fields",
        )
        contract = make_contract(
            goal="Очистить структуру из wf.vars.RESTbody.result, сохранив только поля ID, ENTITY_ID, CALL",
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
        )
        coder = Coder(FailingLLMAdapter())
        edit_context = CodeEditContext(
            original_code=original_code,
            allowed_change_areas=["lua body for key restbodyResult"],
        )

        candidate = coder.generate_from_repair_brief(
            brief,
            contract=contract,
            retrieval_hints=[],
            edit_context=edit_context,
        )
        code_payload = json.loads(candidate.code)

        self.assertTrue(candidate.no_repair_applied)
        self.assertEqual(code_payload["restbodyResult"], json.loads(original_code)["restbodyResult"])


if __name__ == "__main__":
    unittest.main()
