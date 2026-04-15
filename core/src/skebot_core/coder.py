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
INVALID_LUA_SENTINEL_RE = re.compile(r"\bNone\b")


class CoderConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    contract_prompt_template_id: str = "coder_from_contract.v1"
    repair_prompt_template_id: str = "coder_from_repair_brief.v1"
    default_temperature: float = 0.4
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
        temperature: float | None = None,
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
                    temperature=temperature or self._config.default_temperature,
                    json_retries=self._config.default_json_retries,
                    num_predict=1024,
                ),
            )
            if self._task_type(contract) == "code_extension" and self._contains_forbidden_runtime_context(draft.code):
                raise ValueError("code_extension candidate must not reference context.* inside runtime Lua")
            if self._contains_invalid_lua_sentinels(draft.code):
                raise ValueError("candidate contains non-Lua sentinel values")
        except LLMAdapterError as exc:
            logger.warning("coder_contract_fallback contract_id=%s error=%s", contract.contract_id, exc)
            draft = CodeCandidateDraft(
                code=self._heuristic_code_from_contract(contract, edit_context),
                interface_summary=InterfaceSummary(output_binding_keys=self._target_output_keys(contract, edit_context)),
                retrieval_refs=retrieval_hints,
            )
        except ValueError as exc:
            logger.warning("coder_contract_runtime_guard contract_id=%s error=%s", contract.contract_id, exc)
            draft = CodeCandidateDraft(
                code=self._heuristic_code_from_contract(contract, edit_context),
                interface_summary=InterfaceSummary(output_binding_keys=self._target_output_keys(contract, edit_context)),
                retrieval_refs=retrieval_hints,
            )

        # Post-LLM validation: detect hallucinated field patterns and fall back to heuristic
        if self._code_has_hallucinated_fields(draft.code, contract):
            logger.warning(
                "coder_hallucination_guard contract_id=%s: LLM code uses fields not in data, falling back to heuristic",
                contract.contract_id,
            )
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
        contract: Contract | None = None,
        retrieval_hints: list[str] | None = None,
        edit_context: CodeEditContext,
        job_id: UUID | str | None = None,
        temperature: float | None = None,
    ) -> CodeCandidate:
        retrieval_hints = retrieval_hints or []
        if not edit_context.original_code.strip():
            raise ValueError("repair flow requires original_code in CodeEditContext")

        prompt = build_coder_from_repair_brief_prompt(
            repair_brief=repair_brief,
            contract=contract,
            retrieval_hints=retrieval_hints,
            original_code=self._extract_lua_body_for_repair_prompt(edit_context.original_code),
            allowed_change_areas=edit_context.allowed_change_areas,
            prior_execution_summaries=repair_brief.observed_failures,
        )
        try:
            draft = self._llm_adapter.generate_json(
                prompt,
                CodeCandidateDraft,
                GenerationSettings(
                    prompt_template_id=self._config.repair_prompt_template_id,
                    temperature=temperature or self._config.default_temperature,
                    json_retries=self._config.default_json_retries,
                    num_predict=1024,
                ),
            )
            if contract is not None and self._task_type(contract) == "code_extension" and self._contains_forbidden_runtime_context(draft.code):
                raise ValueError("repair candidate must not reference context.* inside runtime Lua")
            if self._contains_invalid_lua_sentinels(draft.code):
                raise ValueError("repair candidate contains non-Lua sentinel values")
        except LLMAdapterError as exc:
            logger.warning("coder_repair_fallback repair_brief_id=%s error=%s", repair_brief.repair_brief_id, exc)
            draft = CodeCandidateDraft(
                code=self._syntax_safe_repair_fallback(repair_brief, edit_context, contract),
                interface_summary=InterfaceSummary(
                    output_binding_keys=self._target_output_keys(contract, edit_context)
                    if contract is not None
                    else (self._output_keys_from_original_code(edit_context.original_code) or ["result"])
                ),
                retrieval_refs=retrieval_hints,
            )
        except ValueError as exc:
            logger.warning("coder_repair_runtime_guard repair_brief_id=%s error=%s", repair_brief.repair_brief_id, exc)
            draft = CodeCandidateDraft(
                code=self._syntax_safe_repair_fallback(repair_brief, edit_context, contract),
                interface_summary=InterfaceSummary(
                    output_binding_keys=self._target_output_keys(contract, edit_context)
                    if contract is not None
                    else (self._output_keys_from_original_code(edit_context.original_code) or ["result"])
                ),
                retrieval_refs=retrieval_hints,
            )

        # Post-LLM validation for repair: detect hallucinated fields
        if contract is not None and self._code_has_hallucinated_fields(draft.code, contract):
            logger.warning(
                "coder_repair_hallucination_guard repair_brief_id=%s: falling back to heuristic",
                repair_brief.repair_brief_id,
            )
            draft = CodeCandidateDraft(
                code=self._heuristic_code_from_contract(contract, edit_context),
                interface_summary=InterfaceSummary(
                    output_binding_keys=self._target_output_keys(contract, edit_context)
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
            target_output_keys=(
                self._target_output_keys(contract, edit_context)
                if contract is not None
                else (self._output_keys_from_original_code(edit_context.original_code) or ["result"])
            ),
            lua_shape=self._shape_from_original_code(edit_context.original_code),
            job_id=job_id,
        )
        candidate = candidate.model_copy(
            update={
                "no_repair_applied": self._is_noop_repair(
                    candidate.code,
                    edit_context.original_code,
                    candidate.interface_summary.output_binding_keys,
                    self._shape_from_original_code(edit_context.original_code),
                )
            }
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
        retrieval = self._dedupe([item for item in retrieval_refs if item.strip()] + retrieval_hints)
        
        # Normalize: if single binding, store only the Lua body (without JSON and without lua{...}lua)
        if len(payload_map) == 1:
            key = next(iter(payload_map))
            normalized_code = payload_map[key]
            if normalized_code.startswith("lua{") and normalized_code.endswith("}lua"):
                normalized_code = normalized_code[4:-4].strip()
            output_keys = [key]
        else:
            normalized_code = json.dumps(payload_map, ensure_ascii=False, separators=(",", ":"))
            output_keys = list(payload_map.keys())

        resolved_output_keys = output_keys
        if interface_summary is not None:
            candidate_keys = list(interface_summary.output_binding_keys)
            if sorted(candidate_keys) == sorted(output_keys):
                resolved_output_keys = candidate_keys

        return CodeCandidate(
            code_candidate_id=uuid4(),
            contract_id=contract_id,
            version=self._resolve_candidate_version(job_id),
            mode=mode,
            interface_summary=InterfaceSummary(output_binding_keys=resolved_output_keys),
            code=normalized_code,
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
        # Handle existing lua{...}lua wrappers by stripping them
        if stripped.startswith("lua{") and stripped.endswith("}lua"):
            inner = stripped[4:-4].strip()
        elif stripped.startswith("lua{"):
            inner = stripped[4:].strip()
            if inner.endswith("}lua"):
                inner = inner[:-4].strip()
            elif inner.endswith("}"):
                inner = inner[:-1].strip()
        else:
            inner = stripped

        effective_shape = lua_shape
        if effective_shape == "return_expression":
            if not inner.startswith("return "):
                inner = "return " + inner
        
        # Return clean Lua body without any wrappers
        return inner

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
        target_output_keys = self._target_output_keys(contract, edit_context)
        output_key = target_output_keys[0]

        if task_type == "field_projection":
            return self._render_lowcode_payload(
                output_key,
                self._build_field_projection_lua(contract),
                "statement_block",
            )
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
                "statement_block",
            )
        if task_type == "stateful_update":
            return self._render_lowcode_payload(
                output_key,
                self._build_stateful_update_lua(contract),
                "statement_block",
            )
        if task_type == "code_extension" and edit_context is not None:
            return self._render_lowcode_payload_map(self._build_code_extension_payload(contract, edit_context))
        if task_type == "aggregation":
            return self._render_lowcode_payload(
                output_key,
                self._build_aggregation_lua(contract),
                self._lua_shape(contract),
            )
        if task_type == "grouping":
            return self._render_lowcode_payload(
                output_key,
                self._build_grouping_lua(contract),
                "statement_block",
            )
        if task_type == "merge_dedup":
            return self._render_lowcode_payload(
                output_key,
                self._build_merge_dedup_lua(contract),
                "statement_block",
            )
        if task_type == "string_split":
            return self._render_lowcode_payload(
                output_key,
                self._build_string_split_lua(contract),
                "statement_block",
            )
        if task_type == "boolean_comparison":
            return self._render_lowcode_payload(
                output_key,
                self._build_boolean_comparison_lua(contract),
                "return_expression",
            )
        return self._render_lowcode_payload(
            output_key,
            self._build_extraction_lua(contract),
            self._lua_shape(contract),
        )

    def _heuristic_code_from_repair_brief(
        self,
        repair_brief: RepairBrief,
        edit_context: CodeEditContext,
        contract: Contract | None,
    ) -> str:
        original = edit_context.original_code
        output_keys = self._output_keys_from_original_code(original) or ["result"]
        primary_path = self._first_runtime_path(original)
        if primary_path is None and contract is None:
            return original

        lower_targets = " ".join(repair_brief.fix_targets + repair_brief.observed_failures).casefold()
        if contract is not None and (
            repair_brief.suggested_strategy in {
                "deterministic_rebuild_from_contract",
                "project_selected_fields",
                "adjust_transformation_logic",
                "repair_code_logic",
                "normalize_output_shape",
                "rebuild_from_contract",
            }
            or self._task_type(contract) in {"field_projection", "time_conversion", "structure_transformation", "filtering"}
        ):
            body, shape = self._heuristic_body_from_contract(contract)
            return self._render_lowcode_payload(output_keys[0], body, shape)
        if repair_brief.suggested_strategy == "guard_missing_input" or any(
            token in lower_targets for token in ("пуст", "nil", "отсутств", "missing")
        ):
            if contract is not None and self._task_type(contract) in {"field_projection", "time_conversion", "structure_transformation", "filtering"}:
                body, shape = self._heuristic_body_from_contract(contract)
                return self._render_lowcode_payload(output_keys[0], body, shape)
            body = self._guarded_access_body(primary_path, original)
            return self._render_lowcode_payload(output_keys[0], body, self._shape_from_original_code(original))
        return original

    def _syntax_safe_repair_fallback(
        self,
        repair_brief: RepairBrief,
        edit_context: CodeEditContext,
        contract: Contract | None,
    ) -> str:
        _ = repair_brief
        target_output_keys = (
            self._target_output_keys(contract, edit_context)
            if contract is not None
            else (self._output_keys_from_original_code(edit_context.original_code) or ["result"])
        )
        lua_shape = (
            self._lua_shape(contract)
            if contract is not None
            else self._shape_from_original_code(edit_context.original_code)
        )
        sanitized = edit_context.original_code.replace("None", "nil")
        payload = self._normalize_code_payload(sanitized, target_output_keys, lua_shape)
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))

    def _is_noop_repair(
        self,
        candidate_code: str,
        original_code: str,
        target_output_keys: list[str],
        lua_shape: Literal["return_expression", "statement_block"],
    ) -> bool:
        try:
            candidate_payload = self._normalize_code_payload(candidate_code, target_output_keys, lua_shape)
            original_payload = self._normalize_code_payload(original_code, target_output_keys, lua_shape)
        except Exception:
            return candidate_code.strip() == original_code.strip()
        return candidate_payload == original_payload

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
        # Extract filter_field from constraints to generate correct condition
        filter_fields = self._constraint_value(contract, "filter_field:")
        if filter_fields:
            fields = [f.strip() for f in filter_fields.split("|") if f.strip()]
            if len(fields) == 1:
                condition = f"item['{fields[0]}']"
            else:
                # OR logic: include if any filter field is non-empty/non-nil
                parts = [f"(item['{f}'] ~= nil and item['{f}'] ~= '' and item['{f}'] ~= 0 and item['{f}'] ~= false)" for f in fields]
                condition = " or ".join(parts)
        else:
            # Fallback: try to get field from sample data or use first boolean field
            condition = self._infer_filter_condition(contract)
        return "\n".join(
            [
                f"local source = {source}",
                "if type(source) ~= 'table' then return nil end",
                "local result = _utils.array.new()",
                "for i = 1, #source do",
                "  local item = source[i]",
                f"  if item and ({condition}) then",
                "    result[#result + 1] = item",
                "  end",
                "end",
                "_utils.array.markAsArray(result)",
                "return result",
            ]
        )

    def _infer_filter_condition(self, contract: Contract) -> str:
        """Infer filter condition from sample data when no filter_field constraint."""
        for inp in contract.inputs:
            if hasattr(inp, "sample_value") and isinstance(inp.sample_value, list):
                for item in inp.sample_value:
                    if isinstance(item, dict):
                        for key, val in item.items():
                            if isinstance(val, bool):
                                return f"item['{key}'] == true"
                        break
        # Last resort: use a generic truthy check — better than hardcoded .active
        return "item ~= nil"

    def _build_field_projection_lua(self, contract: Contract) -> str:
        input_item = contract.inputs[0]
        source = input_item.path
        fields = self._selection_fields(contract)
        if not fields:
            return self._build_extraction_lua(contract)
        if input_item.type.startswith("array<"):
            lines = [
                f"local source = {source}",
                "if source == nil then return nil end",
                "if type(source) ~= 'table' then return nil end",
                "local result = _utils.array.new()",
                "for i = 1, #source do",
                "  local item = source[i]",
                "  if type(item) == 'table' then",
                "    local projected = {}",
            ]
            for field in fields:
                lines.append(f"    projected[{field!r}] = item[{field!r}]")
            lines.extend(
                [
                    "    result[#result + 1] = projected",
                    "  end",
                    "end",
                    "_utils.array.markAsArray(result)",
                    "return result",
                ]
            )
            return "\n".join(lines)
        lines = [
            f"local source = {source}",
            "if source == nil then return nil end",
            "if type(source) ~= 'table' then return nil end",
            "local result = {}",
        ]
        for field in fields:
            lines.append(f"result[{field!r}] = source[{field!r}]")
        lines.append("return result")
        return "\n".join(lines)

    def _build_transformation_lua(self, contract: Contract) -> str:
        input_item = contract.inputs[0]
        source = input_item.path
        normalize_field = self._constraint_value(contract, "normalize_field:")
        normalization_rule = self._constraint_value(contract, "normalization_rule:")
        mutation_mode = self._constraint_value(contract, "mutation_mode:")
        if normalize_field and normalization_rule and normalization_rule.startswith("ensure_array_at_path:"):
            ensure_field = normalize_field
            if input_item.type.startswith("array<object>"):
                return "\n".join(
                    [
                        "local function ensure_array(value)",
                        "  if value == nil then",
                        "    local arr = _utils.array.new()",
                        "    _utils.array.markAsArray(arr)",
                        "    return arr",
                        "  end",
                        "  if type(value) ~= 'table' then",
                        "    local arr = _utils.array.new()",
                        "    arr[1] = value",
                        "    _utils.array.markAsArray(arr)",
                        "    return arr",
                        "  end",
                        "  local is_array = true",
                        "  for key, _ in pairs(value) do",
                        "    if type(key) ~= 'number' or math.floor(key) ~= key then",
                        "      is_array = false",
                        "      break",
                        "    end",
                        "  end",
                        "  if is_array then",
                        "    _utils.array.markAsArray(value)",
                        "    return value",
                        "  end",
                        "  local arr = _utils.array.new()",
                        f"  arr[1] = value",
                        "  _utils.array.markAsArray(arr)",
                        "  return arr",
                        "end",
                        f"local source = {source}",
                        "if source == nil then return nil end",
                        "if type(source) ~= 'table' then return nil end",
                        "for index = 1, #source do",
                        "  local item = source[index]",
                        "  if type(item) == 'table' then",
                        f"    item[{ensure_field!r}] = ensure_array(item[{ensure_field!r}])",
                        "  end",
                        "end",
                        "_utils.array.markAsArray(source)",
                        "return source",
                    ]
                )
            if mutation_mode == "return_transformed_copy":
                return "\n".join(
                    [
                        "local function ensure_array(value)",
                        "  if value == nil then",
                        "    local arr = _utils.array.new()",
                        "    _utils.array.markAsArray(arr)",
                        "    return arr",
                        "  end",
                        "  if type(value) ~= 'table' then",
                        "    local arr = _utils.array.new()",
                        "    arr[1] = value",
                        "    _utils.array.markAsArray(arr)",
                        "    return arr",
                        "  end",
                        "  local is_array = true",
                        "  for key, _ in pairs(value) do",
                        "    if type(key) ~= 'number' or math.floor(key) ~= key then",
                        "      is_array = false",
                        "      break",
                        "    end",
                        "  end",
                        "  if is_array then",
                        "    _utils.array.markAsArray(value)",
                        "    return value",
                        "  end",
                        "  local arr = _utils.array.new()",
                        "  arr[1] = value",
                        "  _utils.array.markAsArray(arr)",
                        "  return arr",
                        "end",
                        f"local source = {source}",
                        "if source == nil then return nil end",
                        "if type(source) ~= 'table' then return nil end",
                        "local result = {}",
                        "for key, value in pairs(source) do",
                        "  result[key] = value",
                        "end",
                        f"result[{ensure_field!r}] = ensure_array(source[{ensure_field!r}])",
                        "return result",
                    ]
                )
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
        source_format = self._constraint_value(contract, "time_source_format:")
        secondary_source_format = self._constraint_value(contract, "time_secondary_source_format:")
        target_format = self._constraint_value(contract, "time_target_format:")
        composition = self._constraint_value(contract, "time_composition:")

        if composition == "compose_from_parts" and len(contract.inputs) >= 2 and target_format == "iso":
            date_input, time_input = self._time_part_inputs(contract, source_format, secondary_source_format)
            return "\n".join(
                [
                    f"local date_value = {date_input.path}",
                    f"local time_value = {time_input.path}",
                    "if date_value == nil or time_value == nil then return nil end",
                    "local date_text = tostring(date_value)",
                    "local time_text = tostring(time_value)",
                    "local function safe_sub(text, start_index, finish_index, fallback)",
                    "  local slice = string.sub(text, start_index, math.min(finish_index, #text))",
                    "  return slice ~= '' and slice or fallback",
                    "end",
                    "local year = safe_sub(date_text, 1, 4, '0000')",
                    "local month = safe_sub(date_text, 5, 6, '00')",
                    "local day = safe_sub(date_text, 7, 8, '00')",
                    "local hour = safe_sub(time_text, 1, 2, '00')",
                    "local minute = safe_sub(time_text, 3, 4, '00')",
                    "local second = safe_sub(time_text, 5, 6, '00')",
                    "return string.format('%s-%s-%sT%s:%s:%s.00000Z', year, month, day, hour, minute, second)",
                ]
            )

        input_item = contract.inputs[0]
        path = input_item.path
        if source_format == "epoch_seconds" and target_format == "iso":
            return "\n".join(
                [
                    f"local value = {path}",
                    "if type(value) ~= 'number' then return nil end",
                    "return os.date('!%Y-%m-%dT%H:%M:%SZ', value)",
                ]
            )
        if source_format == "iso8601" and target_format == "unix":
            return "\n".join(
                [
                    f"local iso_time = {path}",
                    "local days_in_month = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31}",
                    "if type(iso_time) ~= 'string' or not iso_time:match('^%d%d%d%d%-%d%d%-%d%dT') then return nil end",
                    "local function is_leap_year(year)",
                    "  return (year % 4 == 0 and year % 100 ~= 0) or (year % 400 == 0)",
                    "end",
                    "local function days_since_epoch(year, month, day)",
                    "  local days = 0",
                    "  for y = 1970, year - 1 do",
                    "    days = days + (is_leap_year(y) and 366 or 365)",
                    "  end",
                    "  for m = 1, month - 1 do",
                    "    days = days + days_in_month[m]",
                    "    if m == 2 and is_leap_year(year) then",
                    "      days = days + 1",
                    "    end",
                    "  end",
                    "  return days + (day - 1)",
                    "end",
                    "local function parse_iso8601_to_epoch(iso_str)",
                    "  local year, month, day, hour, min, sec, ms = iso_str:match('^(%d+)-(%d+)-(%d+)T(%d+):(%d+):(%d+)%.(%d+)Z$')",
                    "  local offset_sign, offset_hour, offset_min = '+', '00', '00'",
                    "  if not year then",
                    "    year, month, day, hour, min, sec, offset_sign, offset_hour, offset_min = iso_str:match('^(%d+)-(%d+)-(%d+)T(%d+):(%d+):(%d+)([+-])(%d+):(%d+)$')",
                    "    ms = 0",
                    "  end",
                    "  if not year then",
                    "    year, month, day, hour, min, sec = iso_str:match('^(%d+)-(%d+)-(%d+)T(%d+):(%d+):(%d+)Z$')",
                    "    offset_sign, offset_hour, offset_min, ms = '+', '00', '00', 0",
                    "  end",
                    "  if not year then",
                    "    year, month, day, hour, min, sec, ms, offset_sign, offset_hour, offset_min = iso_str:match('^(%d+)-(%d+)-(%d+)T(%d+):(%d+):(%d+)%.(%d+)([+-])(%d+):(%d+)$')",
                    "  end",
                    "  if not year then return nil end",
                    "  year = tonumber(year); month = tonumber(month); day = tonumber(day)",
                    "  hour = tonumber(hour); min = tonumber(min); sec = tonumber(sec)",
                    "  offset_hour = tonumber(offset_hour) or 0",
                    "  offset_min = tonumber(offset_min) or 0",
                    "  local total_days = days_since_epoch(year, month, day)",
                    "  local total_seconds = total_days * 86400 + hour * 3600 + min * 60 + sec",
                    "  local offset_seconds = offset_hour * 3600 + offset_min * 60",
                    "  if offset_sign == '-' then",
                    "    offset_seconds = -offset_seconds",
                    "  end",
                    "  return total_seconds - offset_seconds",
                    "end",
                    "return parse_iso8601_to_epoch(iso_time)",
                ]
            )
        return f"return {path}"

    def _build_stateful_update_lua(self, contract: Contract) -> str:
        path = contract.inputs[0].path
        goal_lc = contract.goal.casefold()
        if any(kw in goal_lc for kw in ("increment", "увелич", "plus", "plus one", "+ 1")):
            return "\n".join(
                [
                    f"local value = {path}",
                    "if type(value) ~= 'number' then return nil end",
                    "return value + 1",
                ]
            )
        return f"return {path}"

    def _build_aggregation_lua(self, contract: Contract) -> str:
        path = contract.inputs[0].path
        output_name = contract.outputs[0].name.casefold()
        goal_lc = contract.goal.casefold()
        agg_field = self._constraint_value(contract, "aggregation_field:")

        # Count pattern
        if "count" in output_name or "колич" in goal_lc or "подсчёт" in goal_lc or "подсчит" in goal_lc:
            return f"return {path} and #{path} or 0"

        # Sum pattern: sum a specific field or product of fields
        if "сумм" in goal_lc or "sum" in goal_lc or "total" in goal_lc or "стоимост" in goal_lc:
            # Check if it's a product sum (price*quantity)
            product_fields = self._detect_product_fields(contract)
            if product_fields:
                f1, f2 = product_fields
                return "\n".join([
                    f"local source = {path}",
                    "if type(source) ~= 'table' then return 0 end",
                    "local total = 0",
                    "for i = 1, #source do",
                    "  local item = source[i]",
                    f"  if item and type(item['{f1}']) == 'number' and type(item['{f2}']) == 'number' then",
                    f"    total = total + item['{f1}'] * item['{f2}']",
                    "  end",
                    "end",
                    "return total",
                ])
            if agg_field:
                return "\n".join([
                    f"local source = {path}",
                    "if type(source) ~= 'table' then return 0 end",
                    "local total = 0",
                    "for i = 1, #source do",
                    "  local item = source[i]",
                    f"  if item and type(item['{agg_field}']) == 'number' then",
                    f"    total = total + item['{agg_field}']",
                    "  end",
                    "end",
                    "return total",
                ])

        # Max/min pattern
        if "максим" in goal_lc or "max" in goal_lc or "наибольш" in goal_lc:
            field = agg_field or "value"
            # Try to determine the comparison field from sample data
            for inp in contract.inputs:
                sv = getattr(inp, "sample_value", None)
                if isinstance(sv, list) and sv and isinstance(sv[0], dict):
                    numeric_keys = [k for k, v in sv[0].items() if isinstance(v, (int, float))]
                    if numeric_keys:
                        field = numeric_keys[0]
                    break
            return "\n".join([
                f"local source = {path}",
                "if type(source) ~= 'table' or #source == 0 then return nil end",
                "local best = source[1]",
                "for i = 2, #source do",
                "  local item = source[i]",
                f"  if item and type(item['{field}']) == 'number' and item['{field}'] > (best['{field}'] or 0) then",
                "    best = item",
                "  end",
                "end",
                "return best",
            ])

        if "миним" in goal_lc or "min" in goal_lc or "наименьш" in goal_lc:
            field = agg_field or "value"
            for inp in contract.inputs:
                sv = getattr(inp, "sample_value", None)
                if isinstance(sv, list) and sv and isinstance(sv[0], dict):
                    numeric_keys = [k for k, v in sv[0].items() if isinstance(v, (int, float))]
                    if numeric_keys:
                        field = numeric_keys[0]
                    break
            return "\n".join([
                f"local source = {path}",
                "if type(source) ~= 'table' or #source == 0 then return nil end",
                "local best = source[1]",
                "for i = 2, #source do",
                "  local item = source[i]",
                f"  if item and type(item['{field}']) == 'number' and item['{field}'] < (best['{field}'] or math.huge) then",
                "    best = item",
                "  end",
                "end",
                "return best",
            ])

        # Default: sum with agg_field
        if agg_field:
            return "\n".join([
                f"local source = {path}",
                "if type(source) ~= 'table' then return 0 end",
                "local total = 0",
                "for i = 1, #source do",
                "  local item = source[i]",
                f"  if item and type(item['{agg_field}']) == 'number' then",
                f"    total = total + item['{agg_field}']",
                "  end",
                "end",
                "return total",
            ])
        return f"return {path} and #{path} or 0"

    def _detect_product_fields(self, contract: Contract) -> tuple[str, str] | None:
        """Detect if the aggregation involves multiplying two fields (e.g. price*quantity)."""
        goal_lc = contract.goal.casefold()
        behavior_lc = " ".join(contract.expected_behavior).casefold()
        text = goal_lc + " " + behavior_lc
        # Look for multiplication patterns in text
        candidates = []
        for inp in contract.inputs:
            if hasattr(inp, "sample_value") and isinstance(inp.sample_value, list):
                for item in inp.sample_value:
                    if isinstance(item, dict):
                        for key, val in item.items():
                            if isinstance(val, (int, float)) and key.casefold() in text:
                                candidates.append(key)
                        break
        if len(candidates) >= 2:
            return (candidates[0], candidates[1])
        # Fallback: check for "price" and "quantity" style fields in sample data
        for inp in contract.inputs:
            if hasattr(inp, "sample_value") and isinstance(inp.sample_value, list):
                for item in inp.sample_value:
                    if isinstance(item, dict):
                        numeric_keys = [k for k, v in item.items() if isinstance(v, (int, float)) and k.casefold() not in {"id"}]
                        if len(numeric_keys) >= 2:
                            return (numeric_keys[0], numeric_keys[1])
                        break
        return None

    def _build_grouping_lua(self, contract: Contract) -> str:
        source = contract.inputs[0].path
        group_field = self._constraint_value(contract, "group_field:")
        if not group_field:
            group_field = "category"
        return "\n".join([
            f"local source = {source}",
            "if type(source) ~= 'table' then return nil end",
            "local groups = {}",
            "for i = 1, #source do",
            "  local item = source[i]",
            f"  local key = item and item['{group_field}']",
            "  if key ~= nil then",
            "    if groups[key] == nil then",
            "      groups[key] = _utils.array.new()",
            "    end",
            "    groups[key][#groups[key] + 1] = item",
            "    _utils.array.markAsArray(groups[key])",
            "  end",
            "end",
            "return groups",
        ])

    def _build_merge_dedup_lua(self, contract: Contract) -> str:
        dedup_field = self._constraint_value(contract, "dedup_field:")
        if not dedup_field:
            dedup_field = "id"
        priority = self._constraint_value(contract, "merge_priority:")
        # Determine which input is priority (added first) and which is secondary
        inputs = contract.inputs
        if len(inputs) >= 2:
            if priority and priority.casefold() in inputs[0].name.casefold():
                first_path, second_path = inputs[0].path, inputs[1].path
            elif priority and priority.casefold() in inputs[1].name.casefold():
                first_path, second_path = inputs[1].path, inputs[0].path
            else:
                first_path, second_path = inputs[0].path, inputs[1].path
        else:
            first_path = inputs[0].path if inputs else "wf.vars.data"
            second_path = first_path
        return "\n".join([
            f"local priority = {first_path}",
            f"local secondary = {second_path}",
            "local result = _utils.array.new()",
            "local seen = {}",
            "if type(priority) == 'table' then",
            "  for i = 1, #priority do",
            "    local item = priority[i]",
            f"    local key = item and item['{dedup_field}']",
            "    if key ~= nil and not seen[key] then",
            "      seen[key] = true",
            "      result[#result + 1] = item",
            "    end",
            "  end",
            "end",
            "if type(secondary) == 'table' then",
            "  for i = 1, #secondary do",
            "    local item = secondary[i]",
            f"    local key = item and item['{dedup_field}']",
            "    if key ~= nil and not seen[key] then",
            "      seen[key] = true",
            "      result[#result + 1] = item",
            "    end",
            "  end",
            "end",
            "_utils.array.markAsArray(result)",
            "return result",
        ])

    def _build_string_split_lua(self, contract: Contract) -> str:
        source = contract.inputs[0].path if contract.inputs else "wf.vars.text"
        # Try to infer output field names from contract
        output_fields = []
        for out in contract.outputs:
            if out.value_type == "object":
                # Look for field names in expected_behavior or goal
                goal_lc = (contract.goal + " " + " ".join(contract.expected_behavior)).casefold()
                import re as _re
                fields = _re.findall(r"(?:поля(?:ми)?|fields?)\s+([a-z_]+)\s+и\s+([a-z_]+)", goal_lc)
                if fields:
                    output_fields = list(fields[0])
        if not output_fields:
            output_fields = ["first_name", "last_name"]
        f1, f2 = output_fields[0], output_fields[1] if len(output_fields) > 1 else "rest"
        return "\n".join([
            f"local source = {source}",
            "if source == nil or source == '' then return nil end",
            "local pos = string.find(source, ' ')",
            "if pos then",
            f"  return {{['{f1}'] = string.sub(source, 1, pos - 1), ['{f2}'] = string.sub(source, pos + 1)}}",
            "else",
            f"  return {{['{f1}'] = source, ['{f2}'] = ''}}",
            "end",
        ])

    def _build_boolean_comparison_lua(self, contract: Contract) -> str:
        if len(contract.inputs) >= 2:
            path1 = contract.inputs[0].path
            path2 = contract.inputs[1].path
        else:
            path1 = contract.inputs[0].path if contract.inputs else "wf.vars.a"
            path2 = "wf.vars.b"
        # Determine comparison operator from goal
        goal_lc = contract.goal.casefold()
        if "больше" in goal_lc or "greater" in goal_lc or ">" in goal_lc:
            op = ">"
        elif "меньше" in goal_lc or "less" in goal_lc or "<" in goal_lc:
            op = "<"
        elif "равно" in goal_lc or "equal" in goal_lc or "==" in goal_lc:
            op = "=="
        else:
            op = ">"
        return f"return {path1} {op} {path2}"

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

    def _heuristic_body_from_contract(
        self,
        contract: Contract,
    ) -> tuple[str, Literal["return_expression", "statement_block"]]:
        task_type = self._task_type(contract)
        if task_type == "field_projection":
            return self._build_field_projection_lua(contract), "statement_block"
        if task_type == "filtering":
            return self._build_filtering_lua(contract), "statement_block"
        if task_type == "structure_transformation":
            return self._build_transformation_lua(contract), "statement_block"
        if task_type == "time_conversion":
            return self._build_time_conversion_lua(contract), "statement_block"
        if task_type == "stateful_update":
            return self._build_stateful_update_lua(contract), "statement_block"
        if task_type == "aggregation":
            return self._build_aggregation_lua(contract), self._lua_shape(contract)
        return self._build_extraction_lua(contract), self._lua_shape(contract)

    def _code_has_hallucinated_fields(self, code: str, contract: Contract) -> bool:
        """Detect if LLM-generated code uses fields that don't exist in the contract's sample data."""
        # Collect all known field names from sample data
        known_fields: set[str] = set()
        for inp in contract.inputs:
            sv = getattr(inp, "sample_value", None)
            if isinstance(sv, list):
                for item in sv:
                    if isinstance(item, dict):
                        known_fields.update(item.keys())
                        break
            elif isinstance(sv, dict):
                known_fields.update(sv.keys())

        if not known_fields:
            return False  # No sample data to validate against

        # Find all item['field'] or item.field patterns in the code
        field_refs = set(re.findall(r"item\[(?:'|\")([\w]+)(?:'|\")\]", code))
        field_refs.update(re.findall(r"item\.([\w]+)", code))

        if not field_refs:
            return False

        # Check for known-bad hallucinated fields
        KNOWN_HALLUCINATIONS = {"active", "status", "enabled", "visible", "deleted", "archived"}
        for ref in field_refs:
            if ref in KNOWN_HALLUCINATIONS and ref not in known_fields:
                return True

        # If majority of referenced fields don't exist in data, it's likely wrong
        unknown = field_refs - known_fields
        if unknown and len(unknown) >= len(field_refs):
            return True

        return False

    def _task_type(self, contract: Contract) -> str:
        for constraint in contract.constraints:
            if constraint.startswith("task_type:"):
                return constraint.split(":", 1)[1]
        return "general_lowcode_task"

    def _constraint_value(self, contract: Contract, prefix: str) -> str | None:
        for constraint in contract.constraints:
            if constraint.startswith(prefix):
                return constraint[len(prefix):]
        return None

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
        contract_keys = [item.name for item in contract.outputs]
        if edit_context is not None:
            existing = self._output_keys_from_original_code(edit_context.original_code)
            if existing:
                merged = list(existing)
                for key in contract_keys:
                    if key not in merged:
                        merged.append(key)
                return merged
        return contract_keys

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

    def _render_lowcode_payload_map(
        self,
        payload: dict[str, str],
    ) -> str:
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))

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

    def _selection_fields(self, contract: Contract) -> list[str]:
        for constraint in contract.constraints:
            if constraint.startswith("selection_fields:"):
                return [item for item in constraint.split(":", 1)[1].split("|") if item]
        return []

    def _constraint_value(self, contract: Contract, prefix: str) -> str | None:
        for constraint in contract.constraints:
            if constraint.startswith(prefix):
                return constraint.split(":", 1)[1]
        return None

    def _time_part_inputs(
        self,
        contract: Contract,
        source_format: str | None,
        secondary_source_format: str | None,
    ) -> tuple[Any, Any]:
        _ = secondary_source_format
        if len(contract.inputs) < 2:
            return contract.inputs[0], contract.inputs[0]
        first, second = contract.inputs[0], contract.inputs[1]
        first_tokens = set(self._tokenize(first.path))
        second_tokens = set(self._tokenize(second.path))
        if source_format == "date_plus_time_parts":
            if {"date", "datum"} & first_tokens and {"time"} & second_tokens:
                return first, second
            if {"time"} & first_tokens and {"date", "datum"} & second_tokens:
                return second, first
        return first, second

    def _build_code_extension_payload(
        self,
        contract: Contract,
        edit_context: CodeEditContext,
    ) -> dict[str, str]:
        try:
            original_map = json.loads(edit_context.original_code)
        except json.JSONDecodeError:
            original_map = {}
        if not isinstance(original_map, dict):
            original_map = {}
        payload = {str(key): str(value) for key, value in original_map.items()}
        existing_keys = list(payload.keys())
        for output in contract.outputs:
            if output.name in payload:
                continue
            derived = self._derive_extension_binding(contract, output.name, payload, existing_keys)
            if derived is not None:
                payload[output.name] = derived
        return payload or {"result": self._ensure_lua_wrapper("return nil", "return_expression")}

    def _derive_extension_binding(
        self,
        contract: Contract,
        output_name: str,
        payload: dict[str, str],
        existing_keys: list[str],
    ) -> str | None:
        runtime_inputs = [item for item in contract.inputs if item.path != "context.existing_code"]
        source_expression = None
        if runtime_inputs:
            source_expression = runtime_inputs[0].path
        elif existing_keys:
            source_expression = self._extract_expression_from_binding(payload.get(existing_keys[0], ""))
        if not source_expression:
            return None

        instruction_tokens = set(self._tokenize(" ".join([output_name, contract.goal, *contract.expected_behavior])))
        if self._contains_token_stem(instruction_tokens, "squar", "квадрат"):
            return self._ensure_lua_wrapper(
                "\n".join(
                    [
                        f"local value = {source_expression}",
                        "if type(value) ~= 'number' then return nil end",
                        "return value * value",
                    ]
                ),
                "statement_block",
            )
        if self._contains_token_stem(instruction_tokens, "double", "удво"):
            return self._ensure_lua_wrapper(
                "\n".join(
                    [
                        f"local value = {source_expression}",
                        "if type(value) ~= 'number' then return nil end",
                        "return value * 2",
                    ]
                ),
                "statement_block",
            )
        return self._ensure_lua_wrapper(f"return {source_expression}", "return_expression")

    def _extract_lua_body_for_repair_prompt(self, original_code: str) -> str:
        """Strip lua{...}lua wrappers and JSON envelope before sending to repair LLM.

        The repair model must only see the clean Lua body. After repair, _normalize_candidate
        re-wraps the result via _normalize_code_payload / _ensure_lua_wrapper.
        """
        try:
            payload = json.loads(original_code)
        except json.JSONDecodeError:
            return original_code
        if not isinstance(payload, dict) or not payload:
            return original_code
        bodies: list[str] = []
        for key, value in payload.items():
            s = str(value).strip()
            if s.startswith("lua{") and s.endswith("}lua"):
                s = s[4:-4].strip()
            bodies.append(f"-- binding key: {key}\n{s}")
        return "\n\n".join(bodies) if bodies else original_code

    def _extract_expression_from_binding(self, binding: str) -> str | None:
        stripped = binding.strip()
        if stripped.startswith("lua{") and stripped.endswith("}lua"):
            stripped = stripped[4:-4].strip()
        if stripped.startswith("return "):
            return stripped[len("return ") :].strip()
        return None

    def _contains_forbidden_runtime_context(self, code: str) -> bool:
        try:
            payload = json.loads(code)
        except json.JSONDecodeError:
            return "context." in code
        if not isinstance(payload, dict):
            return "context." in code
        return any("context." in str(value) for value in payload.values())

    def _contains_invalid_lua_sentinels(self, code: str) -> bool:
        try:
            payload = json.loads(code)
        except json.JSONDecodeError:
            return INVALID_LUA_SENTINEL_RE.search(code) is not None
        if not isinstance(payload, dict):
            return INVALID_LUA_SENTINEL_RE.search(code) is not None
        return any(INVALID_LUA_SENTINEL_RE.search(str(value)) is not None for value in payload.values())

    def _contains_token_stem(self, tokens: set[str] | list[str], *stems: str) -> bool:
        return any(any(token.startswith(stem) for stem in stems) for token in tokens)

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
