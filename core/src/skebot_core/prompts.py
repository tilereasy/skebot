"""Centralized prompt templates for LLM-facing components."""

from __future__ import annotations

import json
from typing import Any

from skebot_core.schemas import TaskEnvelope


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
""".strip()


__all__ = [
    "CODE_PROMPT_PREFIX",
    "JSON_PROMPT_PREFIX",
    "JSON_REPAIR_PROMPT_TEMPLATE",
    "build_code_generation_prompt",
    "build_contract_builder_prompt",
    "build_json_generation_prompt",
    "build_json_repair_prompt",
]
