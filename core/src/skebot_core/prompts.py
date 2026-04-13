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
    runtime_lines = "\n".join(runtime_inventory_lines)

    return f"""
Ты Contract Builder. Твоя задача: превратить пользовательскую задачу в формальный контракт.
Верни только JSON, который соответствует целевой схеме.

Жесткие правила:
- не используй vague-поля вроде "some data", "input", "payload";
- inputs должны использовать точные path из доступного инвентаря;
- если точный path определить нельзя, не выдумывай его: заполни missing_information и clarification_questions;
- для mode=lowcode_binding обязательно определи output JSON key, lua shape и helper requirements;
- constraints должны быть machine-readable;
- если existing_code нужен, а его нет, пометь задачу как неполную.
- если detected_task_type_hint=code_extension, existing_code — это backend source metadata, а не runtime path внутри Lua;
- если задача требует дополнить existing_code, outputs должны сохранять существующие bindings и включать новые bindings, которые нужно добавить;
- если regeneration_brief присутствует, это повторная итерация: исправь required_changes, не повторяй do_not_repeat и не возвращай прежний нормализованный контракт без реальных изменений в проблемных местах;
- если previous_contract присутствует, используй его как предыдущую версию, которую нужно улучшить, а не копировать;
- для задач filtering: добавь в constraints constraint вида filter_field:<поле1>|<поле2> с перечислением всех полей-критериев фильтрации из user_prompt; не используй generic constraint perform_filtering без уточнения filter_field;
- для задач aggregation: добавь constraint aggregation_field:<поле> с именем суммируемого поля из user_prompt;
- для задач булевого сравнения (task_type:boolean_comparison): зафиксируй оба сравниваемых поля как отдельные inputs с точными paths из инвентаря.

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
- опирайся на exact runtime paths и не считай выдуманные path допустимыми.

Критически важные правила против галлюцинаций:
- каждый пункт в missing_requirements должен дословно следовать из user_prompt или context; если ты не можешь процитировать конкретный фрагмент user_prompt из которого следует это требование — это галлюцинация, не включай его;
- никогда не добавляй требования которых нет в user_prompt и context, даже если они кажутся логичными или типичными для данного типа задачи;
- если контракт покрывает всё что явно описано в user_prompt — выбери approve, даже если кажется что можно добавить больше деталей;
- approve предпочтительнее regenerate всегда, когда нет конкретной цитаты из user_prompt подтверждающей missing_requirement.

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

    escalation_instruction = ""
    if (
        regeneration_brief is not None
        and any(
            rc.casefold() == "repair_escalation_to_test_plan"
            for rc in regeneration_brief.reason_codes
        )
    ):
        escalation_instruction = """

ВАЖНО — регенерация после эскалации из repair loop:
Код сгенерирован корректно и не будет меняться. Проблема в oracle-ожиданиях тест-кейсов.
- НЕ воспроизводи oracle_type type_shape_validation или nil_empty_handling для кейсов из do_not_repeat;
- для failing кейсов из required_changes либо удали их, либо замени на exact_match с реальным ожидаемым значением;
- если поведение кода при невалидном вводе не определено контрактом, не добавляй тест-кейс для этого сценария."""

    return f"""
Ты Test Planner. Твоя задача: по контракту составить структурированный black-box TestPlan.
Верни только JSON, который соответствует целевой схеме.

Обязательные правила:
- обязательно создай минимум один happy path;
- для каждого пункта из contract.edge_cases должен быть минимум один test case;
- если контракт подразумевает ошибки типов, отсутствие полей, nil или empty handling, добавь negative/edge cases;
- для каждого case укажи machine-readable oracle_type;
- input_setup должен быть исполнимым JSON-объектом;
- expected_observable должен быть проверяемым машинно;
- учитывай format output, compatibility с existing code и idempotency, если это следует из контракта.
- если regeneration_brief присутствует, это повторная итерация: исправь required_changes, не повторяй do_not_repeat и не возвращай прежний нормализованный TestPlan без реальных изменений в проблемных местах.{escalation_instruction}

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
- есть ли минимум один case на каждый пункт contract.edge_cases;
- не заменены ли реальные требования упрощенными или удобными;
- нет ли test cases на выдуманные требования, не подтвержденные контрактом;
- можно ли по этому плану реально породить исполнимые black-box tests.

Правила:
- если happy path отсутствует или ослаблен, это regenerate;
- если edge cases из контракта не покрыты, это regenerate;
- если test plan проверяет не тот output key, другой формат или придуманные условия, это hallucinated/weakened requirements;
- input_setup и expected_observable должны быть исполнимыми JSON-объектами;
- oracle_type должен быть machine-readable и достаточным для генерации тестов.

Contract:
{contract_json}

TestPlan:
{test_plan_json}
""".strip()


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

    return f"""
Ты Coder. Твоя задача: по Contract сгенерировать CodeCandidate.
Верни только JSON, который соответствует целевой схеме.

Критические правила:
- не используй user prompt, опирайся только на контракт и retrieval hints;
- interface_summary.output_binding_keys должен совпадать с реальными top-level keys, которые отдает code;
- если mode=lowcode_binding, code должен быть одной JSON-строкой с top-level keys;
- значения в этой JSON-строке должны быть Lua-блоками внутри строк: `lua{{return ...}}lua` или `lua{{...}}lua`;
- если задача про дополнение существующего кода, сохрани совместимость с original_code и меняй только allowed_change_areas;
- Lua runtime может использовать только `wf.vars`, `wf.initVariables`, `_utils` и стандартные Lua библиотеки;
- никогда не ссылайся на `context.*` внутри Lua-кода: `original_code` доступен только backend как source metadata;
- если retrieval hints помогают, укажи их в retrieval_refs;
- не добавляй prose, markdown и внешние комментарии;
- для задач task_type:boolean_comparison: код ДОЛЖЕН вернуть булево выражение сравнения (например `return wf.vars.score > wf.vars.threshold`), а не значение одного из операндов;
- для задач task_type:aggregation: если суммируется поле из вложенного массива (например items[].quantity внутри пакетов), используй двойной for-цикл — внешний по пакетам, внутренний по items каждого пакета;
- для задач task_type:filtering: проверяй только конкретные поля из constraints filter_field, не используй произвольные поля вроде active.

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

    return f"""
Ты Coder. Твоя задача: по RepairBrief сгенерировать исправленный CodeCandidate.
Верни только JSON, который соответствует целевой схеме.

Критические правила:
- опирайся на RepairBrief, Contract, original_code и retrieval hints;
- исправляй только fix_targets и не нарушай do_not_change;
- меняй только allowed_change_areas;
- сохрани top-level interface existing code, если brief не разрешает менять его;
- если mode=lowcode_binding, code должен быть одной JSON-строкой с Lua-блоками внутри строк;
- interface_summary.output_binding_keys должен совпадать с реальными top-level keys кода;
- Lua runtime может использовать только `wf.vars`, `wf.initVariables`, `_utils` и стандартные Lua библиотеки;
- никогда не ссылайся на `context.*` внутри Lua-кода: `original_code` доступен только backend как source template;
- укажи использованные retrieval hints в retrieval_refs.
- это повторная repair-итерация: strategy_level задаёт уровень эскалации;
- исправь именно fix_targets и observed_failures из RepairBrief;
- не возвращай по существу тот же нормализованный candidate без реального изменения проблемного поведения;
- используй prior_execution_summaries как краткую историю предыдущих неудачных попыток.

RepairBrief:
{brief_json}

Contract:
{contract_json}

retrieval_hints:
{retrieval_json}

original_code:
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
