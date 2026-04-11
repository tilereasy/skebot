"""Code generation role for producing CodeCandidate artifacts."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from skebot_core.artifact_store import SQLiteArtifactStore
from skebot_core.llm_adapter import GenerationSettings, LLMAdapter, LLMAdapterError
from skebot_core.prompts import (
    build_coder_from_contract_prompt,
    build_coder_from_repair_brief_prompt,
)
from skebot_core.schemas import (
    AgentEventStatus,
    CodeCandidate,
    CodeCandidateSource,
    Contract,
    InterfaceSummary,
    RepairBrief,
    TaskMode,
    WorkflowStage,
)


logger = logging.getLogger(__name__)

PATH_RE = re.compile(r"wf(?:\.[A-Za-z_][A-Za-z0-9_]*)+")
TOKEN_RE = re.compile(r"[A-Za-zА-Яа-я0-9]+")
CAMEL_SPLIT_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
STATEMENT_START_RE = re.compile(r"^(local\b|if\b|for\b|while\b|repeat\b|function\b|do\b)")
ASSIGNMENT_START_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_\\.]*\s*=")


class CoderConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    contract_prompt_template_id: str = "coder_from_contract.v1"
    repair_prompt_template_id: str = "coder_from_repair_brief.v1"
    default_temperature: float = 0.0
    default_json_retries: int = 2
    artifact_type: str = "code_candidate"
    edit_context_artifact_type: str = "code_edit_context"


class CodeEditContext(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    original_code: str = Field(min_length=1)
    allowed_change_areas: list[str] = Field(default_factory=list)


class CodeCandidateDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    code: str = Field(min_length=1)
    interface_summary: InterfaceSummary | None = None
    retrieval_refs: list[str] = Field(default_factory=list)


class Coder:
    """Generates code from Contract or RepairBrief without direct user prompt access."""

    def __init__(
        self,
        llm_adapter: LLMAdapter,
        artifact_store: SQLiteArtifactStore | None = None,
        config: CoderConfig | None = None,
    ) -> None:
        self._llm_adapter = llm_adapter
        self._artifact_store = artifact_store
        self._config = config or CoderConfig()

    def generate_from_contract(
        self,
        contract: Contract,
        *,
        retrieval_hints: list[str] | None = None,
        edit_context: CodeEditContext | None = None,
        job_id: UUID | str | None = None,
    ) -> CodeCandidate:
        retrieval_hints = retrieval_hints or []
        if self._task_type(contract) == "code_extension" and edit_context is None:
            raise ValueError("code_extension contract requires CodeEditContext with original_code")

        prompt = build_coder_from_contract_prompt(
            contract=contract,
            retrieval_hints=retrieval_hints,
            original_code=edit_context.original_code if edit_context else None,
            allowed_change_areas=edit_context.allowed_change_areas if edit_context else [],
        )
        try:
            draft = self._llm_adapter.generate_json(
                prompt,
                CodeCandidateDraft,
                GenerationSettings(
                    prompt_template_id=self._config.contract_prompt_template_id,
                    temperature=self._config.default_temperature,
                    json_retries=self._config.default_json_retries,
                ),
            )
        except LLMAdapterError as exc:
            logger.warning("coder_contract_fallback contract_id=%s error=%s", contract.contract_id, exc)
            draft = CodeCandidateDraft(
                code=self._heuristic_code_from_contract(contract, edit_context),
                interface_summary=InterfaceSummary(output_binding_keys=self._target_output_keys(contract, edit_context)),
                retrieval_refs=retrieval_hints,
            )

        candidate = self._normalize_candidate(
            code=draft.code,
            interface_summary=draft.interface_summary,
            retrieval_refs=draft.retrieval_refs,
            retrieval_hints=retrieval_hints,
            contract_id=contract.contract_id,
            mode=self._mode_from_contract(contract),
            created_from=CodeCandidateSource.CONTRACT,
            target_output_keys=self._target_output_keys(contract, edit_context),
            lua_shape=self._lua_shape(contract),
            job_id=job_id,
        )
        self._persist_candidate(
            candidate,
            job_id=job_id,
            stage=WorkflowStage.CODE_GENERATION,
            summary="Coder сгенерировал CodeCandidate по контракту",
            edit_context=edit_context,
        )
        return candidate

    def generate_from_repair_brief(
        self,
        repair_brief: RepairBrief,
        *,
        retrieval_hints: list[str] | None = None,
        edit_context: CodeEditContext,
        job_id: UUID | str | None = None,
    ) -> CodeCandidate:
        retrieval_hints = retrieval_hints or []
        if not edit_context.original_code.strip():
            raise ValueError("repair flow requires original_code in CodeEditContext")

        prompt = build_coder_from_repair_brief_prompt(
            repair_brief=repair_brief,
            retrieval_hints=retrieval_hints,
            original_code=edit_context.original_code,
            allowed_change_areas=edit_context.allowed_change_areas,
        )
        try:
            draft = self._llm_adapter.generate_json(
                prompt,
                CodeCandidateDraft,
                GenerationSettings(
                    prompt_template_id=self._config.repair_prompt_template_id,
                    temperature=self._config.default_temperature,
                    json_retries=self._config.default_json_retries,
                ),
            )
        except LLMAdapterError as exc:
            logger.warning("coder_repair_fallback repair_brief_id=%s error=%s", repair_brief.repair_brief_id, exc)
            draft = CodeCandidateDraft(
                code=self._heuristic_code_from_repair_brief(repair_brief, edit_context),
                interface_summary=InterfaceSummary(
                    output_binding_keys=self._output_keys_from_original_code(edit_context.original_code) or ["result"]
                ),
                retrieval_refs=retrieval_hints,
            )

        candidate = self._normalize_candidate(
            code=draft.code,
            interface_summary=draft.interface_summary,
            retrieval_refs=draft.retrieval_refs,
            retrieval_hints=retrieval_hints,
            contract_id=repair_brief.contract_id,
            mode=TaskMode.LOWCODE_BINDING,
            created_from=CodeCandidateSource.REPAIR_BRIEF,
            target_output_keys=self._output_keys_from_original_code(edit_context.original_code) or ["result"],
            lua_shape=self._shape_from_original_code(edit_context.original_code),
            job_id=job_id,
        )
        self._persist_candidate(
            candidate,
            job_id=job_id,
            stage=WorkflowStage.REPAIR_GENERATION,
            summary="Coder сгенерировал исправленный CodeCandidate по RepairBrief",
            edit_context=edit_context,
        )
        return candidate

    def _normalize_candidate(
        self,
        *,
        code: str,
        interface_summary: InterfaceSummary | None,
        retrieval_refs: list[str],
        retrieval_hints: list[str],
        contract_id: UUID,
        mode: TaskMode,
        created_from: CodeCandidateSource,
        target_output_keys: list[str],
        lua_shape: Literal["return_expression", "statement_block"],
        job_id: UUID | str | None,
    ) -> CodeCandidate:
        payload_map = self._normalize_code_payload(code, target_output_keys, lua_shape)
        output_keys = list(payload_map.keys())
        retrieval = self._dedupe([item for item in retrieval_refs if item.strip()] + retrieval_hints)

        return CodeCandidate(
            code_candidate_id=uuid4(),
            contract_id=contract_id,
            version=self._resolve_candidate_version(job_id),
            mode=mode,
            interface_summary=InterfaceSummary(
                output_binding_keys=interface_summary.output_binding_keys if interface_summary else output_keys
            ),
            code=json.dumps(payload_map, ensure_ascii=False, separators=(",", ":")),
            retrieval_refs=retrieval,
            created_from=created_from,
        )

    def _persist_candidate(
        self,
        candidate: CodeCandidate,
        *,
        job_id: UUID | str | None,
        stage: WorkflowStage,
        summary: str,
        edit_context: CodeEditContext | None,
    ) -> None:
        if self._artifact_store is None or job_id is None:
            return
        if edit_context is not None:
            self._artifact_store.save_artifact(job_id, self._config.edit_context_artifact_type, edit_context)
        self._artifact_store.save_artifact(
            job_id,
            self._config.artifact_type,
            candidate,
            version=candidate.version,
        )
        self._artifact_store.append_event(
            job_id,
            stage=stage,
            status=AgentEventStatus.COMPLETED,
            summary=summary,
            payload={"code_candidate_id": str(candidate.code_candidate_id), "version": candidate.version},
            created_at=datetime.now(timezone.utc),
        )

    def _normalize_code_payload(
        self,
        code: str,
        target_output_keys: list[str],
        lua_shape: Literal["return_expression", "statement_block"],
    ) -> dict[str, str]:
        stripped = code.strip()
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            parsed = None

        if isinstance(parsed, dict) and parsed:
            payload_map = {str(key): self._ensure_lua_wrapper(str(value), lua_shape) for key, value in parsed.items()}
        else:
            key = target_output_keys[0]
            payload_map = {key: self._ensure_lua_wrapper(stripped, lua_shape)}

        if not payload_map:
            raise ValueError("code payload must not be empty")
        return payload_map

    def _ensure_lua_wrapper(
        self,
        value: str,
        lua_shape: Literal["return_expression", "statement_block"],
    ) -> str:
        stripped = value.strip()
        if stripped.startswith("lua{") and stripped.endswith("}lua"):
            return stripped
        inner = stripped
        effective_shape = "statement_block" if self._looks_like_statement_block(inner) else lua_shape
        if effective_shape == "return_expression":
            if not inner.startswith("return "):
                inner = "return " + inner
        return f"lua{{{inner}}}lua"

    def _looks_like_statement_block(self, code: str) -> bool:
        stripped = code.strip()
        if not stripped or stripped.startswith("return "):
            return False

        lines = [line.strip() for line in stripped.splitlines() if line.strip()]
        if not lines:
            return False

        first_line = lines[0]
        if STATEMENT_START_RE.match(first_line):
            return True
        if ASSIGNMENT_START_RE.match(first_line):
            return True

        if len(lines) > 1:
            if any(line.startswith("return ") for line in lines[1:]):
                return True
            if any(STATEMENT_START_RE.match(line) for line in lines[1:]):
                return True
            if any(ASSIGNMENT_START_RE.match(line) for line in lines[1:]):
                return True

        return False

    def _heuristic_code_from_contract(
        self,
        contract: Contract,
        edit_context: CodeEditContext | None,
    ) -> str:
        task_type = self._task_type(contract)
        lua_shape = self._lua_shape(contract)
        output_key = self._target_output_keys(contract, edit_context)[0]

        if task_type == "code_extension" and edit_context is not None:
            return edit_context.original_code

        if task_type == "filtering":
            return self._render_lowcode_payload(
                output_key,
                self._build_filtering_lua(contract),
                "statement_block",
            )
        if task_type == "structure_transformation":
            return self._render_lowcode_payload(
                output_key,
                self._build_transformation_lua(contract),
                "statement_block",
            )
        if task_type == "time_conversion":
            return self._render_lowcode_payload(
                output_key,
                self._build_time_conversion_lua(contract),
                lua_shape,
            )
        if task_type == "stateful_update":
            return self._render_lowcode_payload(
                output_key,
                self._build_stateful_update_lua(contract),
                "statement_block",
            )
        if task_type == "aggregation":
            return self._render_lowcode_payload(
                output_key,
                self._build_aggregation_lua(contract),
                lua_shape,
            )
        return self._render_lowcode_payload(
            output_key,
            self._build_extraction_lua(contract),
            lua_shape,
        )

    def _heuristic_code_from_repair_brief(
        self,
        repair_brief: RepairBrief,
        edit_context: CodeEditContext,
    ) -> str:
        original = edit_context.original_code
        output_keys = self._output_keys_from_original_code(original) or ["result"]
        primary_path = self._first_runtime_path(original)
        if primary_path is None:
            return original

        lower_targets = " ".join(repair_brief.fix_targets + repair_brief.observed_failures).casefold()
        if any(token in lower_targets for token in ("пуст", "nil", "отсутств", "missing")):
            body = self._guarded_access_body(primary_path, original)
            return self._render_lowcode_payload(output_keys[0], body, self._shape_from_original_code(original))
        return original

    def _build_extraction_lua(self, contract: Contract) -> str:
        input_item = contract.inputs[0]
        path = input_item.path
        output_name = contract.outputs[0].name.casefold()
        goal_text = " ".join([contract.goal, *contract.expected_behavior]).casefold()

        if input_item.type.startswith("array<"):
            if "last" in output_name or "послед" in goal_text:
                return f"return ({path} and #{path} > 0) and {path}[#{path}] or nil"
            if "first" in output_name or "перв" in goal_text:
                return f"return ({path} and #{path} > 0) and {path}[1] or nil"
        return f"return {path}"

    def _build_filtering_lua(self, contract: Contract) -> str:
        input_item = contract.inputs[0]
        source = input_item.path
        return "\n".join(
            [
                f"local source = {source}",
                "if type(source) ~= 'table' then return nil end",
                "local result = _utils.array.new()",
                "for i = 1, #source do",
                "  local item = source[i]",
                "  if item and item.active then",
                "    result[#result + 1] = item",
                "  end",
                "end",
                "_utils.array.markAsArray(result)",
                "return result",
            ]
        )

    def _build_transformation_lua(self, contract: Contract) -> str:
        input_item = contract.inputs[0]
        source = input_item.path
        output_name = contract.outputs[0].name.casefold()
        if "domain" in output_name or "домен" in contract.goal.casefold():
            return "\n".join(
                [
                    f"local source = {source}",
                    "if type(source) ~= 'table' then return nil end",
                    "local result = _utils.array.new()",
                    "for i = 1, #source do",
                    "  local email = source[i]",
                    "  if type(email) == 'string' then",
                    "    local domain = email:match('@(.+)$')",
                    "    result[#result + 1] = domain",
                    "  end",
                    "end",
                    "_utils.array.markAsArray(result)",
                    "return result",
                ]
            )
        return self._build_filtering_lua(contract)

    def _build_time_conversion_lua(self, contract: Contract) -> str:
        input_item = contract.inputs[0]
        path = input_item.path
        output_name = contract.outputs[0].name.casefold()
        goal_text = contract.goal.casefold()
        if "iso" in output_name or "iso" in goal_text:
            return "\n".join(
                [
                    f"local value = {path}",
                    "if type(value) ~= 'number' then return nil end",
                    "return os.date('!%Y-%m-%dT%H:%M:%SZ', value)",
                ]
            )
        return f"return {path}"

    def _build_stateful_update_lua(self, contract: Contract) -> str:
        path = contract.inputs[0].path
        return "\n".join(
            [
                f"local value = {path}",
                "if type(value) ~= 'number' then return nil end",
                "return value + 1",
            ]
        )

    def _build_aggregation_lua(self, contract: Contract) -> str:
        path = contract.inputs[0].path
        output_name = contract.outputs[0].name.casefold()
        if "count" in output_name or "колич" in contract.goal.casefold():
            return f"return {path} and #{path} or 0"
        return f"return {path}"

    def _guarded_access_body(
        self,
        path: str,
        original_code: str,
    ) -> str:
        if f"[#{path}]" in original_code or f"#{path}" in original_code:
            return "\n".join(
                [
                    f"local source = {path}",
                    "if type(source) ~= 'table' or #source == 0 then return nil end",
                    "return source[#source]",
                ]
            )
        if f"{path}[1]" in original_code:
            return "\n".join(
                [
                    f"local source = {path}",
                    "if type(source) ~= 'table' or #source == 0 then return nil end",
                    "return source[1]",
                ]
            )
        return "\n".join(
            [
                f"local value = {path}",
                "if value == nil then return nil end",
                "return value",
            ]
        )

    def _task_type(self, contract: Contract) -> str:
        for constraint in contract.constraints:
            if constraint.startswith("task_type:"):
                return constraint.split(":", 1)[1]
        return "general_lowcode_task"

    def _lua_shape(self, contract: Contract) -> Literal["return_expression", "statement_block"]:
        for constraint in contract.constraints:
            if constraint.startswith("lua_shape:"):
                shape = constraint.split(":", 1)[1]
                if shape in {"return_expression", "statement_block"}:
                    return shape
        return "return_expression"

    def _target_output_keys(
        self,
        contract: Contract,
        edit_context: CodeEditContext | None,
    ) -> list[str]:
        if edit_context is not None:
            existing = self._output_keys_from_original_code(edit_context.original_code)
            if existing:
                return existing
        return [item.name for item in contract.outputs]

    def _output_keys_from_original_code(self, original_code: str) -> list[str]:
        try:
            payload = json.loads(original_code)
        except json.JSONDecodeError:
            return []
        if isinstance(payload, dict) and payload:
            return [str(key) for key in payload.keys()]
        return []

    def _shape_from_original_code(self, original_code: str) -> Literal["return_expression", "statement_block"]:
        try:
            payload = json.loads(original_code)
        except json.JSONDecodeError:
            return "statement_block"
        if not isinstance(payload, dict) or not payload:
            return "statement_block"
        first_value = next(iter(payload.values()))
        if isinstance(first_value, str) and first_value.startswith("lua{return") and first_value.endswith("}lua"):
            return "return_expression"
        return "statement_block"

    def _first_runtime_path(self, text: str) -> str | None:
        matches = PATH_RE.findall(text)
        return matches[0] if matches else None

    def _render_lowcode_payload(
        self,
        output_key: str,
        inner_lua: str,
        lua_shape: Literal["return_expression", "statement_block"],
    ) -> str:
        return json.dumps(
            {output_key: self._ensure_lua_wrapper(inner_lua, lua_shape)},
            ensure_ascii=False,
            separators=(",", ":"),
        )

    def _resolve_candidate_version(self, job_id: UUID | str | None) -> int:
        if self._artifact_store is None or job_id is None:
            return 1
        history = self._artifact_store.list_job_artifacts(job_id, artifact_type=self._config.artifact_type)
        if not history:
            return 1
        return history[-1].version + 1

    def _mode_from_contract(self, contract: Contract) -> TaskMode:
        if any(output.format == "json_lua_binding" for output in contract.outputs):
            return TaskMode.LOWCODE_BINDING
        if any(constraint in contract.constraints for constraint in {"wrap_lua_in_jsonstring", "respect_lowcode_runtime"}):
            return TaskMode.LOWCODE_BINDING
        return TaskMode.LOWCODE_BINDING

    def _tokenize(self, text: str) -> list[str]:
        normalized = CAMEL_SPLIT_RE.sub(" ", text.replace("_", " ").replace("-", " ").replace(".", " "))
        return [token.casefold() for token in TOKEN_RE.findall(normalized)]

    def _dedupe(self, values: list[str]) -> list[str]:
        result: list[str] = []
        seen: set[str] = set()
        for item in values:
            if item in seen:
                continue
            seen.add(item)
            result.append(item)
        return result


__all__ = [
    "CodeCandidateDraft",
    "CodeEditContext",
    "Coder",
    "CoderConfig",
]
