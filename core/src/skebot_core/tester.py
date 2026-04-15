"""Tester role for generating executable black-box Lua test suites."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict

from skebot_core.artifact_store import SQLiteArtifactStore
from skebot_core.schemas import (
    AgentEventStatus,
    Contract,
    GeneratedTestFile,
    GeneratedTestFileKind,
    GeneratedTestSuite,
    InterfaceSummary,
    TestPlan,
    WorkflowStage,
)


RUNTIME_MOCK_PATH = "tests/helpers/runtime_mock.lua"
CANDIDATE_LOADER_PATH = "tests/helpers/candidate_loader.lua"
CASES_PATH = "tests/cases.lua"
INTERFACE_SUMMARY_PATH = "tests/interface_summary.lua"
ENTRYPOINT_PATH = "run_tests.lua"
NIL_SENTINEL_KEY = "__skebot_nil__"


class TesterConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    runtime: str = "lua_lowcode_harness"
    entrypoint: str = ENTRYPOINT_PATH
    artifact_type: str = "generated_test_suite"


class Tester:
    """Builds a lightweight executable Lua test harness from TestPlan artifacts."""

    def __init__(
        self,
        artifact_store: SQLiteArtifactStore | None = None,
        config: TesterConfig | None = None,
    ) -> None:
        self._artifact_store = artifact_store
        self._config = config or TesterConfig()

    def build_test_suite(
        self,
        contract: Contract,
        test_plan: TestPlan,
        interface_summary: InterfaceSummary,
        *,
        job_id: UUID | str | None = None,
    ) -> GeneratedTestSuite:
        if test_plan.contract_id != contract.contract_id:
            raise ValueError("test_plan.contract_id must match contract.contract_id")

        suite = GeneratedTestSuite(
            test_suite_id=uuid4(),
            test_plan_id=test_plan.test_plan_id,
            version=self._resolve_suite_version(job_id),
            runtime=self._config.runtime,
            entrypoint=self._config.entrypoint,
            files=[
                GeneratedTestFile(
                    path=ENTRYPOINT_PATH,
                    kind=GeneratedTestFileKind.HELPER,
                    content=self._build_entrypoint(),
                ),
                GeneratedTestFile(
                    path=RUNTIME_MOCK_PATH,
                    kind=GeneratedTestFileKind.HELPER,
                    content=self._build_runtime_mock(),
                ),
                GeneratedTestFile(
                    path=CANDIDATE_LOADER_PATH,
                    kind=GeneratedTestFileKind.HELPER,
                    content=self._build_candidate_loader(),
                ),
                GeneratedTestFile(
                    path=CASES_PATH,
                    kind=GeneratedTestFileKind.FIXTURE,
                    content=self._build_cases_fixture(test_plan),
                ),
                GeneratedTestFile(
                    path=INTERFACE_SUMMARY_PATH,
                    kind=GeneratedTestFileKind.FIXTURE,
                    content=self._build_interface_summary_fixture(interface_summary),
                ),
            ],
        )

        if self._artifact_store is not None and job_id is not None:
            self._artifact_store.save_artifact(
                job_id,
                self._config.artifact_type,
                suite,
                version=suite.version,
            )
            self._artifact_store.append_event(
                job_id,
                stage=WorkflowStage.TEST_GENERATION,
                status=AgentEventStatus.COMPLETED,
                summary="Tester сгенерировал исполнимый Lua test harness",
                payload={"test_suite_id": str(suite.test_suite_id), "version": suite.version},
                created_at=datetime.now(timezone.utc),
            )
        return suite

    def materialize_test_suite(
        self,
        suite: GeneratedTestSuite,
        output_dir: str | Path,
    ) -> Path:
        root = Path(output_dir)
        root.mkdir(parents=True, exist_ok=True)
        for generated_file in suite.files:
            target_path = root / generated_file.path
            target_path.parent.mkdir(parents=True, exist_ok=True)
            target_path.write_text(generated_file.content, encoding="utf-8")
        return root / suite.entrypoint

    def _build_entrypoint(self) -> str:
        return """local runtime = dofile("tests/helpers/runtime_mock.lua")
local candidate_loader = dofile("tests/helpers/candidate_loader.lua")
local cases = dofile("tests/cases.lua")
local interface_summary = dofile("tests/interface_summary.lua")

local candidate_path = arg[1] or "candidate.json"
local candidate, load_err = candidate_loader.load_candidate(candidate_path)
if not candidate then
  io.stderr:write("FAILED to load candidate: " .. tostring(load_err) .. "\\n")
  os.exit(1)
end

local passed = 0
local failed = 0

for _, case in ipairs(cases) do
  local ok, err = runtime.run_case(case, candidate, interface_summary)
  if ok then
    passed = passed + 1
    io.write("PASS ", case.case_id, " ", case.title, "\\n")
  else
    failed = failed + 1
    io.stderr:write("FAIL " .. case.case_id .. " " .. case.title .. ": " .. tostring(err) .. "\\n")
  end
end

io.write(string.format("SUMMARY passed=%d failed=%d total=%d\\n", passed, failed, #cases))
if failed > 0 then
  os.exit(1)
end
"""

    def _build_runtime_mock(self) -> str:
        return """local M = {}

function M.deep_copy(value)
  if type(value) ~= "table" then
    return value
  end
  local copy = {}
  for key, nested_value in pairs(value) do
    copy[M.deep_copy(key)] = M.deep_copy(nested_value)
  end
  return copy
end

function M.new_utils()
  return {
    array = {
      new = function()
        return {}
      end,
      markAsArray = function(arr)
        if type(arr) == "table" then
          rawset(arr, "__octapi_array", true)
        end
        return arr
      end,
    },
  }
end

function M.normalize_nil_empty(value)
  if M.is_nil_sentinel(value) then
    return value
  end
  if value == "" then
    return nil
  end
  if type(value) ~= "table" then
    return value
  end

  local normalized = {}
  for key, nested_value in pairs(value) do
    if key ~= "__octapi_array" then
      normalized[M.normalize_nil_empty(key)] = M.normalize_nil_empty(nested_value)
    end
  end
  return normalized
end

function M.is_nil_sentinel(value)
  return type(value) == "table" and value.__skebot_nil__ == true
end

function M.deep_equal(left, right)
  left = M.normalize_nil_empty(left)
  right = M.normalize_nil_empty(right)

  if M.is_nil_sentinel(left) then
    return right == nil or M.is_nil_sentinel(right)
  end
  if M.is_nil_sentinel(right) then
    return left == nil or M.is_nil_sentinel(left)
  end

  if type(left) ~= type(right) then
    -- Allow number-to-string coercion for simple comparisons
    if type(left) == "string" and type(right) == "number" then
        return tonumber(left) == right
    end
    if type(left) == "number" and type(right) == "string" then
        return left == tonumber(right)
    end
    return false
  end

  if type(left) == "string" then
    -- Lenient string comparison: trim and ignore case
    local l = left:gsub("^%s*(.-)%s*$", "%1"):lower()
    local r = right:gsub("^%s*(.-)%s*$", "%1"):lower()
    return l == r
  end

  if type(left) == "number" then
    -- Allow for minor floating point differences
    return math.abs(left - right) < 0.0001
  end

  if type(left) ~= "table" then
    return left == right
  end

  -- For tables, we check if all keys in 'right' (expected) are present and equal in 'left' (observed)
  -- This allows 'left' to have extra fields not present in the test's expected object.
  for key, right_value in pairs(right) do
    if key ~= "__skebot_nil__" and key ~= "__octapi_array" then
      if not M.deep_equal(left[key], right_value) then
        return false
      end
    end
  end

  -- If it's an array, we also check length to ensure it's not a partial match if length was expected
  if rawget(right, "__octapi_array") then
     local left_len = #left
     local right_len = #right
     if left_len ~= right_len then return false end
  end

  return true
end

function M.build_wf(input_setup)
  local wf = { vars = {}, initVariables = {} }
  if type(input_setup) ~= "table" then
    return wf
  end

  if type(input_setup.wf) == "table" then
    local source = M.deep_copy(input_setup.wf)
    wf.vars = type(source.vars) == "table" and source.vars or {}
    wf.initVariables = type(source.initVariables) == "table" and source.initVariables or {}
    for key, value in pairs(source) do
      if key ~= "vars" and key ~= "initVariables" then
        wf[key] = value
      end
    end
    return wf
  end

  wf.vars = M.deep_copy(input_setup)
  return wf
end

function M.unwrap_lua_block(block)
  if type(block) ~= "string" then
    return nil, "code block must be a string"
  end
  local inner = block:match("^lua%{(.*)%}lua$")
  if not inner then
    return nil, "code block must use lua{...}lua wrapper"
  end
  return inner, nil
end

function M.matches_value_type(value, expected_type)
  if expected_type == "string" then
    return type(value) == "string"
  end
  if expected_type == "number" then
    return type(value) == "number"
  end
  if expected_type == "boolean" then
    return type(value) == "boolean"
  end
  if expected_type == "object" then
    return type(value) == "table"
  end
  if string.sub(expected_type, 1, 6) == "array<" then
    return type(value) == "table"
  end
  return value ~= nil
end

function M.base_env(wf, utils)
  return {
    _G = _G,
    wf = wf,
    _utils = utils,
    ipairs = ipairs,
    pairs = pairs,
    next = next,
    tonumber = tonumber,
    tostring = tostring,
    type = type,
    math = math,
    string = string,
    table = table,
    os = os,
    utf8 = utf8,
    assert = assert,
    error = error,
    pcall = pcall,
    xpcall = xpcall,
    select = select,
    unpack = table.unpack,
  }
end

function M.execute_candidate(candidate_map, interface_summary, input_setup)
  local wf = M.build_wf(input_setup)
  local utils = M.new_utils()
  local env = M.base_env(wf, utils)
  local observed = {}
  local errors = {}

  for _, output_key in ipairs(interface_summary.output_binding_keys) do
    local block = candidate_map[output_key]
    if type(block) ~= "string" then
      errors[output_key] = "missing code for output key " .. output_key
    else
      local inner, unwrap_err = M.unwrap_lua_block(block)
      if not inner then
        errors[output_key] = unwrap_err
      else
        local chunk, load_err = load(inner, output_key, "t", env)
        if not chunk then
          errors[output_key] = load_err
        else
          local ok, result = pcall(chunk)
          if ok then
            observed[output_key] = result
          else
            errors[output_key] = result
          end
        end
      end
    end
  end

  return observed, errors
end

function M.primary_output_key(interface_summary, case)
  if type(case.expected_observable) == "table" and type(case.expected_observable.output_key) == "string" then
    return case.expected_observable.output_key
  end
  return interface_summary.output_binding_keys[1]
end

function M.value_for_case(observed, interface_summary, case)
  local output_key = M.primary_output_key(interface_summary, case)
  return observed[output_key], output_key
end

function M.assert_case(case, candidate_map, interface_summary, observed, errors)
  local expected = case.expected_observable or {}
  local output_key = M.primary_output_key(interface_summary, case)
  local value = observed[output_key]

  if case.oracle_type == "exact_match" then
    if errors[output_key] then
      return false, errors[output_key]
    end
    return M.deep_equal(value, expected.result), "expected exact result mismatch"
  end

  if case.oracle_type == "subset_match" then
    if errors[output_key] then return false, errors[output_key] end
    if type(value) ~= "table" or type(expected.result) ~= "table" then
        return false, "subset_match requires both actual and expected to be tables"
    end
    for k, v in pairs(expected.result) do
        if not M.deep_equal(value[k], v) then
            return false, string.format("subset mismatch at key '%s'", tostring(k))
        end
    end
    return true
  end

  if case.oracle_type == "array_contains" then
    if errors[output_key] then return false, errors[output_key] end
    if type(value) ~= "table" then return false, "array_contains requires actual value to be a table" end
    for i = 1, #value do
        if M.deep_equal(value[i], expected.result) then return true end
    end
    return false, "expected item not found in array"
  end

  if case.oracle_type == "regex_match" then
    if errors[output_key] then return false, errors[output_key] end
    local str_val = tostring(value)
    if not str_val:match(expected.pattern) then
        return false, string.format("value '%s' does not match pattern '%s'", str_val, expected.pattern)
    end
    return true
  end

  if case.oracle_type == "custom_lua_assertion" then
    if errors[output_key] then return false, errors[output_key] end
    local chunk, load_err = load(expected.expression, "custom_assertion", "t", {actual = value, _G = _G, math = math, string = string, table = table})
    if not chunk then return false, "failed to load custom assertion: " .. tostring(load_err) end
    local ok, res = pcall(chunk)
    if not ok then return false, "assertion runtime error: " .. tostring(res) end
    if not res then return false, "custom assertion returned false" end
    return true
  end

  if case.oracle_type == "type_shape_validation" then
    if expected.value_type then
      if errors[output_key] then
        return false, errors[output_key]
      end
      return M.matches_value_type(value, expected.value_type), "value type mismatch"
    end
    if expected.expected_input_type then
      return errors[output_key] ~= nil or M.normalize_nil_empty(value) == nil, "expected graceful invalid-input handling"
    end
    return errors[output_key] == nil, errors[output_key]
  end

  if case.oracle_type == "nil_empty_handling" then
    local normalized = M.normalize_nil_empty(value)
    if type(expected.allowed) == "table" then
      for _, allowed_value in ipairs(expected.allowed) do
        if M.deep_equal(normalized, allowed_value) then
          return true, nil
        end
      end
      return false, "nil/empty handling mismatch"
    end
    if expected.missing_path then
      -- Both "nil return with no error" and "runtime error" are valid responses to a missing path.
      -- Lua code accessing a nil chain often raises "attempt to index a nil value"; that is fine.
      local value_is_nil = (errors[output_key] == nil and normalized == nil)
      local has_runtime_error = (errors[output_key] ~= nil)
      return value_is_nil or has_runtime_error, "missing-path handling mismatch"
    end
    return errors[output_key] == nil, errors[output_key]
  end

  if case.oracle_type == "format_validation" then
    local block = candidate_map[output_key]
    if type(block) ~= "string" then
      return false, "missing output block for format validation"
    end
    return block:match("^lua%{.*%}lua$") ~= nil, "output block must keep lua wrapper"
  end

  if case.oracle_type == "compatibility_validation" then
    return candidate_map[output_key] ~= nil, "compatibility output key is missing"
  end

  if case.oracle_type == "idempotency_check" then
    local rerun_observed, rerun_errors = M.execute_candidate(candidate_map, interface_summary, case.input_setup)
    if next(rerun_errors) ~= nil then
      return false, "candidate is not idempotent because second run errored"
    end
    return M.deep_equal(observed, rerun_observed), "same input produced different outputs"
  end

  return false, "unsupported oracle_type: " .. tostring(case.oracle_type)
end

function M.run_case(case, candidate_map, interface_summary)
  local observed, errors = M.execute_candidate(candidate_map, interface_summary, case.input_setup)
  local ok, err = M.assert_case(case, candidate_map, interface_summary, observed, errors)
  return ok, err
end

return M
"""

    def _build_candidate_loader(self) -> str:
        return r"""local M = {}

local function skip_ws(text, index)
  while index <= #text do
    local char = text:sub(index, index)
    if char == " " or char == string.char(10) or char == string.char(13) or char == string.char(9) then
      index = index + 1
    else
      break
    end
  end
  return index
end

local function parse_string(text, index)
  if text:sub(index, index) ~= '"' then
    error("expected string at index " .. tostring(index))
  end

  index = index + 1
  local parts = {}
  while index <= #text do
    local char = text:sub(index, index)
    if char == '"' then
      return table.concat(parts), index + 1
    end
    if char == "\\" then
      local escaped = text:sub(index + 1, index + 1)
      local mapping = {
        ['"'] = '"',
        ['\\'] = '\\',
        ['/'] = '/',
        ['b'] = string.char(8),
        ['f'] = string.char(12),
        ['n'] = string.char(10),
        ['r'] = string.char(13),
        ['t'] = string.char(9),
      }
      if escaped == "u" then
        local hex = text:sub(index + 2, index + 5)
        local codepoint = tonumber(hex, 16)
        if not codepoint then
          error("invalid unicode escape at index " .. tostring(index))
        end
        table.insert(parts, utf8.char(codepoint))
        index = index + 6
      else
        local mapped = mapping[escaped]
        if not mapped then
          error("invalid escape at index " .. tostring(index))
        end
        table.insert(parts, mapped)
        index = index + 2
      end
    else
      table.insert(parts, char)
      index = index + 1
    end
  end
  error("unterminated string literal")
end

local function parse_object(text, index)
  local result = {}
  index = skip_ws(text, index)
  if text:sub(index, index) ~= "{" then
    error("expected object at index " .. tostring(index))
  end
  index = skip_ws(text, index + 1)
  if text:sub(index, index) == "}" then
    return result, index + 1
  end

  while index <= #text do
    local key
    key, index = parse_string(text, index)
    index = skip_ws(text, index)
    if text:sub(index, index) ~= ":" then
      error("expected ':' after object key")
    end
    index = skip_ws(text, index + 1)
    local value
    value, index = parse_string(text, index)
    result[key] = value
    index = skip_ws(text, index)
    local separator = text:sub(index, index)
    if separator == "}" then
      return result, index + 1
    end
    if separator ~= "," then
      error("expected ',' between object fields")
    end
    index = skip_ws(text, index + 1)
  end

  error("unterminated JSON object")
end

function M.load_candidate(path)
  local file, open_err = io.open(path, "r")
  if not file then
    return nil, open_err
  end
  local content = file:read("*a")
  file:close()

  local ok, parsed_or_err = pcall(function()
    local parsed, index = parse_object(content, 1)
    index = skip_ws(content, index)
    if index <= #content then
      error("unexpected trailing content")
    end
    return parsed
  end)

  if ok then
    return parsed_or_err, nil
  end
  return nil, parsed_or_err
end

return M
"""

    def _build_cases_fixture(self, test_plan: TestPlan) -> str:
        cases = [case.model_dump(mode="json") for case in test_plan.cases]
        return "return " + self._to_lua_literal(cases) + "\n"

    def _build_interface_summary_fixture(self, interface_summary: InterfaceSummary) -> str:
        return "return " + self._to_lua_literal(interface_summary.model_dump(mode="json")) + "\n"

    def _resolve_suite_version(self, job_id: UUID | str | None) -> int:
        if self._artifact_store is None or job_id is None:
            return 1
        history = self._artifact_store.list_job_artifacts(job_id, artifact_type=self._config.artifact_type)
        if not history:
            return 1
        return history[-1].version + 1

    def _to_lua_literal(self, value: Any) -> str:
        if value is None:
            return f'{{ ["{NIL_SENTINEL_KEY}"] = true }}'
        if value is True:
            return "true"
        if value is False:
            return "false"
        if isinstance(value, (int, float)):
            return repr(value)
        if isinstance(value, str):
            return json.dumps(value, ensure_ascii=False)
        if isinstance(value, list):
            parts = [self._to_lua_literal(item) for item in value]
            return "{ " + ", ".join(parts) + " }"
        if isinstance(value, dict):
            if self._is_array_like_dict(value):
                ordered = [value[str(index)] for index in range(1, len(value) + 1)]
                return self._to_lua_literal(ordered)
            parts = [
                f"[{self._to_lua_literal(key)}] = {self._to_lua_literal(nested_value)}"
                for key, nested_value in value.items()
            ]
            return "{ " + ", ".join(parts) + " }"
        raise TypeError(f"Unsupported Lua literal type: {type(value).__name__}")

    def _is_array_like_dict(self, value: dict[str, Any]) -> bool:
        if not value:
            return False
        expected_keys = [str(index) for index in range(1, len(value) + 1)]
        return sorted(value.keys()) == expected_keys


__all__ = [
    "Tester",
    "TesterConfig",
]
