"""Centralized prompt templates for LLM-facing components."""

from __future__ import annotations

import json
from typing import Any

from skebot_core.schemas import Contract, RegenerationBrief, RepairBrief, TaskEnvelope, TestPlan


JSON_PROMPT_PREFIX = (
    "Return exactly one valid JSON value that matches the provided schema. "
    "Do not include markdown fences, explanations, or comments."
)

JSON_REPAIR_PROMPT_TEMPLATE = (
    "The previous response was invalid. Return exactly one valid JSON value that matches the schema.\n"
    "Validation error:\n"
    "{error}\n\n"
    "JSON schema:\n"
    "{schema}\n\n"
    "Original task:\n"
    "{task}\n\n"
    "Previous invalid response:\n"
    "{response}"
)

CODE_PROMPT_PREFIX = (
    "Return only executable code. Do not add markdown fences, explanations, or prose."
)


def build_json_generation_prompt(task_prompt: str, schema_json: str) -> str:
    return (
        f"{JSON_PROMPT_PREFIX}\n\n"
        f"JSON schema:\n{schema_json}\n\n"
        f"Task:\n{task_prompt.strip()}"
    )


def build_json_repair_prompt(
    *,
    error: str,
    schema_json: str,
    task_prompt: str,
    invalid_response: str,
) -> str:
    return JSON_REPAIR_PROMPT_TEMPLATE.format(
        error=error,
        schema=schema_json,
        task=task_prompt,
        response=invalid_response,
    )


def build_code_generation_prompt(task_prompt: str) -> str:
    return f"{CODE_PROMPT_PREFIX}\n\nTask:\n{task_prompt.strip()}"


def build_generate_endpoint_prompt(prompt: str) -> str:
    return f"""
Ты backend endpoint `/generate`.
Твоя задача: по тексту пользователя вернуть только готовый Lua-код.

Правила:
- верни только код без markdown fences, пояснений и prose;
- ориентируйся на Lua 5.5;
- если пользователь описал функцию, верни полную реализацию функции;
- если задача сформулирована кратко, выбери минимальную корректную реализацию;
- не добавляй внешний JSON, комментарии или служебный текст, если это не часть самого кода.

Задача:
{prompt.strip()}
""".strip()


def build_user_suggestions_prompt(
    *,
    task: TaskEnvelope,
    pipeline_result: dict[str, Any],
    context_summary: dict[str, Any],
) -> str:
    task_json = json.dumps(
        {
            "task_id": str(task.task_id),
            "language": task.language,
            "mode": task.mode.value,
            "user_prompt": task.user_prompt,
            "ui_settings": task.ui_settings.model_dump(mode="json"),
        },
        ensure_ascii=False,
        indent=2,
    )
    pipeline_json = json.dumps(pipeline_result, ensure_ascii=False, indent=2)
    context_json = json.dumps(context_summary, ensure_ascii=False, indent=2)

    return f"""
Ты Suggestion Generator для endpoint `/generate`.
Твоя задача: сформировать полезный артефакт рекомендаций для пользователя после завершения pipeline.
Верни только JSON, который соответствует целевой схеме.

Правила:
- отвечай на языке задачи;
- если pipeline остановился до успешного завершения или просит user clarification, сформулируй конкретные вопросы пользователю в `questions`;
- если pipeline успешно завершился, не задавай блокирующих вопросов: в `suggestions` предложи 2-5 полезных улучшений или следующих шагов;
- при успешном результате хотя бы один пункт в `suggestions` должен быть мягким follow-up предложением вида "если хотите, можно ...";
- не выдумывай отсутствующий context: опирайся только на pipeline result и доступные артефакты;
- `summary` должна кратко объяснять, чего сейчас не хватает или что можно улучшить;
- `questions` должны быть короткими и конкретными;
- `suggestions` должны быть прикладными, а не общими фразами.

Task envelope:
{task_json}

Pipeline result:
{pipeline_json}

Available job context:
{context_json}
""".strip()


def build_contract_builder_prompt(
    *,
    task: TaskEnvelope,
    task_type: str,
    runtime_inventory_lines: list[str],
    regeneration_brief: RegenerationBrief | None = None,
    previous_contract: Contract | None = None,
    retrieval_hints: list[str] | None = None,
) -> str:
    existing_code = task.context.existing_code or "<absent>"
    files_summary = json.dumps(task.context.model_dump(mode="json").get("files", []), ensure_ascii=False)
    clarification_summary = json.dumps(
        task.context.model_dump(mode="json").get("clarification_history", []),
        ensure_ascii=False,
    )
    regeneration_brief_json = (
        json.dumps(regeneration_brief.model_dump(mode="json"), ensure_ascii=False, indent=2)
        if regeneration_brief is not None
        else "<absent>"
    )
    previous_contract_json = (
        json.dumps(previous_contract.model_dump(mode="json"), ensure_ascii=False, indent=2)
        if previous_contract is not None
        else "<absent>"
    )
    
    retrieval_block = ""
    if retrieval_hints:
        retrieval_block = "\n\nПримеры аналогичных задач из библиотеки (используй для выбора constraints и оракулов):\n" + "\n\n".join(retrieval_hints)

    runtime_lines = "\n".join(runtime_inventory_lines)

    return f"""
Ты Contract Builder. Твоя задача: превратить пользовательскую задачу в формальный контракт.
{retrieval_block}
Верни только JSON, который соответствует целевой схеме.

Жесткие правила:
- не используй vague-поля вроде "some data", "input", "payload";
- inputs должны использовать точные path из доступного инвентаря;
- если точный path определить нельзя, не выдумывай его: заполни missing_information и clarification_questions;
- для mode=lowcode_binding обязательно определи output JSON key, lua shape и helper requirements;
- constraints должны быть machine-readable;
- если existing_code нужен, но пользователь ответил что его нет (или прислал "Нет", "No", "ничего"), НЕ помечай задачу как неполную — вместо этого составь контракт на создание решения "с нуля" (from scratch);
- если detected_task_type_hint=code_extension, existing_code — это backend source metadata, а не runtime path внутри Lua;
- если задача требует дополнить existing_code, outputs должны сохранять существующие bindings и включать новые bindings, которые нужно добавить;
- если regeneration_brief присутствует, это повторная итерация: исправь required_changes, не повторяй do_not_repeat и не возвращай прежний нормализованный контракт без реальных изменений в проблемных местах;
- если previous_contract присутствует, используй его как предыдущую версию, которую нужно улучшить, а не копировать;
- edge_cases: будь лаконичным, перечисляй только 1-3 самых критичных и уникальных для данной задачи граничных случая; НЕ генерируй generic edge cases вроде "input is missing", "path is nil", "wrong type", если они не имеют специфической логики обработки в этой задаче;
- для задач filtering: добавь в constraints constraint вида filter_field:<поле1>|<поле2> перечисляя все поля-критерии фильтрации из user_prompt; не используй generic "perform_filtering" без уточнения filter_field;
- для задач aggregation: добавь constraint aggregation_field:<поле> с именем поля, которое суммируется или считается;
- для задач с булевым сравнением: зафиксируй оба операнда как отдельные inputs с точными paths и используй оба в constraints;
- для задач structure_transformation с нормализацией массива: добавь normalize_field:<имя> и normalization_rule:ensure_array_at_path:<имя>;
- не используй generic constraint "perform_filtering" без уточнения filter_field.

Task envelope:
- task_id: {task.task_id}
- language: {task.language}
- mode: {task.mode.value}
- detected_task_type_hint: {task_type}
- user_prompt: {task.user_prompt}

Available exact paths:
{runtime_lines or "- <no runtime paths available>"}

existing_code:
{existing_code}

files:
{files_summary}

clarification_history:
{clarification_summary}

regeneration_brief:
{regeneration_brief_json}

previous_contract:
{previous_contract_json}
""".strip()


def build_contract_reviewer_prompt(
    *,
    task: TaskEnvelope,
    contract: Contract,
    runtime_inventory_lines: list[str],
) -> str:
    context_payload = task.context.model_dump(mode="json")
    task_json = json.dumps(
        {
            "task_id": str(task.task_id),
            "language": task.language,
            "mode": task.mode.value,
            "user_prompt": task.user_prompt,
            "context": context_payload,
        },
        ensure_ascii=False,
        indent=2,
    )
    contract_json = json.dumps(contract.model_dump(mode="json"), ensure_ascii=False, indent=2)
    runtime_lines = "\n".join(runtime_inventory_lines)

    return f"""
Ты Contract Reviewer. Твоя задача: проверить контракт на соответствие исходной задаче.
Верни только JSON, который соответствует целевой схеме.

Что нужно проверить:
- missing_requirements: требования из user_prompt/context, которые потерялись в контракте;
- hallucinated_requirements: придуманные пути, ограничения или поведение, не подтвержденные задачей и context;
- weakened_requirements: контракт слишком расплывчат или недостаточен для Coder и Test Planner;
- clarification_questions: вопросы пользователю, только если задача реально неполна;
- complexity: реальная оценка сложности для дальнейших итераций.

Правила:
- не одобряй контракт, если в нем потеряны требования, есть придумки или он недостаточно точен;
- если дальше нельзя двигаться без ответа пользователя, выбери clarify_user;
- для lowcode_binding отдельно проверь output format, json key, lua shape и helper constraints;
- опирайся на exact runtime paths и не считай выдуманные path допустимыми;
- ВАЖНО: если ты добавляешь что-то в missing_requirements, процитируй конкретную часть user_prompt из которой это следует; если процитировать нельзя — это не missing_requirement, а галлюцинация, не добавляй её;
- НИКОГДА не добавляй требование которого нет ни в user_prompt ни в context — даже если оно кажется логичным;
- если regeneration_brief.do_not_repeat содержит то же требование которое ты собираешься добавить — это был ошибочный rejection; одобри контракт если других проблем нет;
- не отклоняй контракт из-за "улучшений качества" или "желательных" требований которые пользователь не просил.

Task envelope:
{task_json}

Available exact paths:
{runtime_lines or "- <no runtime paths available>"}

Contract:
{contract_json}
""".strip()


def build_test_planner_prompt(
    *,
    contract: Contract,
    regeneration_brief: RegenerationBrief | None = None,
    previous_test_plan: TestPlan | None = None,
) -> str:
    contract_json = json.dumps(contract.model_dump(mode="json"), ensure_ascii=False, indent=2)
    regeneration_brief_json = (
        json.dumps(regeneration_brief.model_dump(mode="json"), ensure_ascii=False, indent=2)
        if regeneration_brief is not None
        else "<absent>"
    )
    previous_test_plan_json = (
        json.dumps(previous_test_plan.model_dump(mode="json"), ensure_ascii=False, indent=2)
        if previous_test_plan is not None
        else "<absent>"
    )

    return f"""
Ты Test Planner. Твоя задача: по контракту составить структурированный black-box TestPlan.
Верни только JSON, который соответствует целевой схеме.

Обязательные правила:
- обязательно создай минимум один happy path;
- если контракт подразумевает ошибки типов, добавь negative cases; НЕ генерируй кейсы с null/nil/missing входными данными, если только они не требуются явно в contract.edge_cases;
- для каждого case укажи machine-readable oracle_type;
- Будь менее строгим (less strict): отдавай предпочтение oracle_type type_shape_validation и nil_empty_handling вместо exact_match, если точное значение не критично для бизнес-логики;
- используй exact_match только для простых атомарных значений (числа, короткие строки) или когда контракт явно требует конкретный результат;
- для сложных объектов и массивов предпочитай проверку наличия ключей или типов элементов;
- input_setup должен быть исполнимым JSON-объектом;
- expected_observable должен быть проверяемым машинно;
- учитывай format output, compatibility с existing code и idempotency, если это следует из контракта;
- если regeneration_brief присутствует, это повторная итерация: исправь required_changes, не повторяй do_not_repeat и не возвращай прежний нормализованный TestPlan без реальных изменений в проблемных местах;
- если regeneration_brief.prior_execution_failures не пуст: проанализируй эти ошибки исполнения; если оракул (expected value) был слишком строгим или неверным относительно бизнес-логики, скорректируй его на основе реальных данных из ошибок;
- используй новые гибкие oracle_type если нужно:
    * subset_match: когда ожидается таблица, но важны только конкретные поля (в expected.result укажи только их);
    * array_contains: когда нужно проверить наличие одного элемента в результирующем массиве;
    * regex_match: для проверки строковых паттернов (используй Lua patterns в expected.pattern);
- если regeneration_brief.reason_codes содержит repair_escalation_to_test_plan: это означает что coder посчитал код корректным, а тест-оракул — ошибочным; для test cases из do_not_repeat НЕ используй oracle_type type_shape_validation или nil_empty_handling — используй exact_match с реальным ожидаемым значением (подгляди в prior_execution_failures) или удали кейс если oracle некорректен.

Contract:
{contract_json}

regeneration_brief:
{regeneration_brief_json}

previous_test_plan:
{previous_test_plan_json}
""".strip()


def build_test_plan_reviewer_prompt(*, contract: Contract, test_plan: TestPlan) -> str:
    contract_json = json.dumps(contract.model_dump(mode="json"), ensure_ascii=False, indent=2)
    test_plan_json = json.dumps(test_plan.model_dump(mode="json"), ensure_ascii=False, indent=2)

    return f"""
Ты Test Plan Reviewer. Твоя задача: проверить TestPlan на соответствие контракту.
Верни только JSON, который соответствует целевой схеме.

Проверь:
- есть ли test case на основную задачу;
- не слишком ли тесты строгие: одобряй использование type_shape_validation вместо exact_match для сложных структур, если контракт не требует побайтового совпадения;
- не заменены ли реальные требования упрощенными или удобными;
- нет ли test cases на выдуманные требования, не подтвержденные контрактом;
- можно ли по этому плану реально породить исполнимые black-box tests.

Правила:
- если happy path отсутствует или ослаблен, это regenerate;
- если test plan проверяет не тот output key, другой формат или придуманные условия, это hallucinated/weakened requirements;
- input_setup и expected_observable должны быть исполнимыми JSON-объектами;
- oracle_type должен быть machine-readable и достаточным для генерации тестов.

Contract:
{contract_json}

TestPlan:
{test_plan_json}
""".strip()


def _extract_sample_data_section(contract: Contract) -> str:
    """Build a human-readable sample data section from contract inputs."""
    lines = []
    for inp in contract.inputs:
        sv = getattr(inp, "sample_value", None)
        if sv is not None:
            lines.append(f"  {inp.path} = {json.dumps(sv, ensure_ascii=False)}")
        else:
            lines.append(f"  {inp.path} ({inp.type})")
    return "\n".join(lines) if lines else "  <no sample data>"


def _extract_task_type_hint(contract: Contract) -> str:
    for c in contract.constraints:
        if c.startswith("task_type:"):
            return c.split(":", 1)[1]
    return "general"


def _build_lua_template_hint(contract: Contract) -> str:
    """Build a concrete Lua code example/template for the task type."""
    task_type = _extract_task_type_hint(contract)
    constraints = {c.split(":")[0]: c.split(":", 1)[1] if ":" in c else "" for c in contract.constraints}
    inp0 = contract.inputs[0].path if contract.inputs else "wf.vars.data"

    if task_type == "filtering":
        ff = constraints.get("filter_field", "")
        fields = [f.strip() for f in ff.split("|") if f.strip()] if ff else []
        if len(fields) == 1:
            cond = f"item['{fields[0]}']"
        elif fields:
            cond = " or ".join(f"item['{f}']" for f in fields)
        else:
            cond = "item['field'] == true"
        return f"""-- Шаблон filtering:
local source = {inp0}
if type(source) ~= 'table' then return nil end
local result = _utils.array.new()
for i = 1, #source do
  local item = source[i]
  if item and ({cond}) then
    result[#result + 1] = item
  end
end
_utils.array.markAsArray(result)
return result"""

    if task_type == "aggregation":
        af = constraints.get("aggregation_field", "")
        if af:
            return f"""-- Шаблон aggregation (sum):
local source = {inp0}
if type(source) ~= 'table' then return 0 end
local total = 0
for i = 1, #source do
  local item = source[i]
  if item and type(item['{af}']) == 'number' then
    total = total + item['{af}']
  end
end
return total"""
        return f"""-- Шаблон aggregation (count):
return {inp0} and #{inp0} or 0"""

    if task_type == "grouping":
        gf = constraints.get("group_field", "category")
        return f"""-- Шаблон grouping:
local source = {inp0}
if type(source) ~= 'table' then return nil end
local groups = {{}}
for i = 1, #source do
  local item = source[i]
  local key = item and item['{gf}']
  if key ~= nil then
    if groups[key] == nil then
      groups[key] = _utils.array.new()
    end
    groups[key][#groups[key] + 1] = item
    _utils.array.markAsArray(groups[key])
  end
end
return groups"""

    if task_type == "merge_dedup":
        df = constraints.get("dedup_field", "id")
        inp1 = contract.inputs[1].path if len(contract.inputs) > 1 else "wf.vars.b"
        return f"""-- Шаблон merge_dedup:
local priority = {inp0}
local secondary = {inp1}
local result = _utils.array.new()
local seen = {{}}
-- сначала priority
if type(priority) == 'table' then
  for i = 1, #priority do
    local item = priority[i]
    local key = item and item['{df}']
    if key ~= nil and not seen[key] then
      seen[key] = true
      result[#result + 1] = item
    end
  end
end
-- потом secondary
if type(secondary) == 'table' then
  for i = 1, #secondary do
    local item = secondary[i]
    local key = item and item['{df}']
    if key ~= nil and not seen[key] then
      seen[key] = true
      result[#result + 1] = item
    end
  end
end
_utils.array.markAsArray(result)
return result"""

    if task_type == "boolean_comparison":
        inp1 = contract.inputs[1].path if len(contract.inputs) > 1 else "wf.vars.b"
        return f"""-- Шаблон boolean_comparison:
return {inp0} > {inp1}"""

    if task_type == "string_split":
        return f"""-- Шаблон string_split:
local source = {inp0}
if source == nil or source == '' then return nil end
local pos = string.find(source, ' ')
if pos then
  return {{['first_name'] = string.sub(source, 1, pos - 1), ['last_name'] = string.sub(source, pos + 1)}}
else
  return {{['first_name'] = source, ['last_name'] = ''}}
end"""

    if task_type == "time_conversion":
        return f"""-- Шаблон time_conversion (DD.MM.YYYY -> YYYY-MM-DD):
local source = {inp0}
if source == nil or source == '' then return nil end
local d, m, y = string.match(source, '(%d+)%.(%d+)%.(%d+)')
if d and m and y then
  return y .. '-' .. m .. '-' .. d
end
return nil"""

    if task_type == "field_projection":
        sf = constraints.get("selection_fields", "")
        fields = [f.strip() for f in sf.split("|") if f.strip()] if sf else ["name", "email"]
        proj_lines = "\n".join(f"    projected['{f}'] = item['{f}']" for f in fields)
        return f"""-- Шаблон field_projection:
local source = {inp0}
if type(source) ~= 'table' then return nil end
local result = _utils.array.new()
for i = 1, #source do
  local item = source[i]
  if type(item) == 'table' then
    local projected = {{}}
{proj_lines}
    result[#result + 1] = projected
  end
end
_utils.array.markAsArray(result)
return result"""

    return ""


def build_coder_from_contract_prompt(
    *,
    contract: Contract,
    retrieval_hints: list[str],
    original_code: str | None,
    allowed_change_areas: list[str],
) -> str:
    contract_json = json.dumps(contract.model_dump(mode="json"), ensure_ascii=False, indent=2)
    retrieval_json = json.dumps(retrieval_hints, ensure_ascii=False, indent=2)
    allowed_json = json.dumps(allowed_change_areas, ensure_ascii=False, indent=2)
    sample_data = _extract_sample_data_section(contract)
    lua_template = _build_lua_template_hint(contract)
    task_type = _extract_task_type_hint(contract)

    template_section = ""
    if lua_template:
        template_section = f"""

ВАЖНО: Используй этот Lua-шаблон как основу для генерации кода. Адаптируй его под конкретные поля и пути из контракта:
```lua
{lua_template}
```"""

    return f"""
Ты Coder. Твоя задача: по Contract сгенерировать CodeCandidate.
Верни только JSON, который соответствует целевой схеме.

Критические правила:
- interface_summary.output_binding_keys должен совпадать с реальными top-level keys, которые отдает code;
- если mode=lowcode_binding, code должен быть одной JSON-строкой с top-level keys;
- значения в этой JSON-строке должны быть Lua-блоками внутри строк: `lua{{return ...}}lua` или `lua{{...}}lua`;
- Lua runtime может использовать только `wf.vars`, `wf.initVariables`, `_utils` и стандартные Lua библиотеки;
- НИКОГДА не используй поля которых нет в данных (НЕ используй .active, .status и прочие выдуманные поля);
- используй ТОЛЬКО те поля которые видны в sample data ниже.

Тип задачи: {task_type}

Sample data (реальные данные из runtime):
{sample_data}
{template_section}

Contract:
{contract_json}

retrieval_hints:
{retrieval_json}

original_code:
{original_code or "<absent>"}

allowed_change_areas:
{allowed_json}
""".strip()


def build_coder_from_repair_brief_prompt(
    *,
    repair_brief: RepairBrief,
    contract: Contract | None,
    retrieval_hints: list[str],
    original_code: str,
    allowed_change_areas: list[str],
    prior_execution_summaries: list[str] | None = None,
) -> str:
    brief_json = json.dumps(repair_brief.model_dump(mode="json"), ensure_ascii=False, indent=2)
    contract_json = json.dumps(contract.model_dump(mode="json"), ensure_ascii=False, indent=2) if contract is not None else "<absent>"
    retrieval_json = json.dumps(retrieval_hints, ensure_ascii=False, indent=2)
    allowed_json = json.dumps(allowed_change_areas, ensure_ascii=False, indent=2)
    prior_failures_json = json.dumps(prior_execution_summaries or [], ensure_ascii=False, indent=2)

    sample_data = _extract_sample_data_section(contract) if contract else "<absent>"
    lua_template = _build_lua_template_hint(contract) if contract else ""
    task_type = _extract_task_type_hint(contract) if contract else "general"

    template_section = ""
    if lua_template:
        template_section = f"""

ВАЖНО: Используй этот Lua-шаблон как основу. Адаптируй под конкретные поля:
```lua
{lua_template}
```"""

    return f"""
Ты Coder. Твоя задача: по RepairBrief сгенерировать исправленный CodeCandidate.
Верни только JSON, который соответствует целевой схеме.

Критические правила:
- исправляй только fix_targets и не нарушай do_not_change;
- НИКОГДА не используй поля которых нет в данных (НЕ используй .active, .status и прочие выдуманные поля);
- используй ТОЛЬКО те поля которые видны в sample data ниже;
- в поле `code` верни ТОЛЬКО чистый Lua-код (тело скрипта), БЕЗ обёртки lua{{...}}lua и БЕЗ JSON-объекта вокруг него;
- ВАЖНО: всегда завершай логику вызовом `return <результат>`, чтобы значение было передано в рантайм;
- НИКОГДА не делай присваивание в выходной ключ напрямую (например, НЕ ПИШИ `cleanedData = ...`), просто делай `return`;
- НЕ пиши lua{{, }}lua, не пиши JSON с ключами — только сам Lua-код;
- Lua runtime может использовать только `wf.vars`, `wf.initVariables`, `_utils` и стандартные Lua библиотеки.

Тип задачи: {task_type}

Sample data (реальные данные из runtime):
{sample_data}
{template_section}

RepairBrief:
{brief_json}

Contract:
{contract_json}

retrieval_hints:
{retrieval_json}

original_code (чистый Lua без обёртки):
{original_code}

allowed_change_areas:
{allowed_json}

prior_execution_summaries:
{prior_failures_json}
""".strip()


__all__ = [
    "CODE_PROMPT_PREFIX",
    "JSON_PROMPT_PREFIX",
    "JSON_REPAIR_PROMPT_TEMPLATE",
    "build_code_generation_prompt",
    "build_generate_endpoint_prompt",
    "build_user_suggestions_prompt",
    "build_contract_builder_prompt",
    "build_contract_reviewer_prompt",
    "build_json_generation_prompt",
    "build_json_repair_prompt",
    "build_coder_from_contract_prompt",
    "build_coder_from_repair_brief_prompt",
    "build_test_plan_reviewer_prompt",
    "build_test_planner_prompt",
]
