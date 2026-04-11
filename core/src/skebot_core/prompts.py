"""Centralized prompt templates for LLM-facing components."""

from __future__ import annotations

import json
from typing import Any

from skebot_core.schemas import Contract, TaskEnvelope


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


def build_contract_builder_prompt(
    *,
    task: TaskEnvelope,
    task_type: str,
    runtime_inventory_lines: list[str],
) -> str:
    existing_code = task.context.existing_code or "<absent>"
    files_summary = json.dumps(task.context.model_dump(mode="json").get("files", []), ensure_ascii=False)
    clarification_summary = json.dumps(
        task.context.model_dump(mode="json").get("clarification_history", []),
        ensure_ascii=False,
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

Task envelope:
{task_json}

Available exact paths:
{runtime_lines or "- <no runtime paths available>"}

Contract:
{contract_json}
""".strip()


def build_test_planner_prompt(*, contract: Contract) -> str:
    contract_json = json.dumps(contract.model_dump(mode="json"), ensure_ascii=False, indent=2)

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

Contract:
{contract_json}
""".strip()


__all__ = [
    "CODE_PROMPT_PREFIX",
    "JSON_PROMPT_PREFIX",
    "JSON_REPAIR_PROMPT_TEMPLATE",
    "build_code_generation_prompt",
    "build_contract_builder_prompt",
    "build_contract_reviewer_prompt",
    "build_json_generation_prompt",
    "build_json_repair_prompt",
    "build_test_planner_prompt",
]
