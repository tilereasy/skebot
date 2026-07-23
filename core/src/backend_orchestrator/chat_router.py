from uuid import UUID, uuid4
from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException, Request, BackgroundTasks
from pydantic import BaseModel, ConfigDict, Field, model_validator
from typing import Any
import copy
import json

from lua_pipeline.router import _llm
from skebot_core.schemas import (
    TaskEnvelope,
    TaskContext,
    UISettings,
    TaskMode,
    AgentEventStatus,
    WorkflowStage,
)

router = APIRouter()

MAX_CHAT_CODE_CHARS = 200_000
MAX_CHAT_CONTEXT_BYTES = 256_000


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)

    message: str = Field(min_length=1, max_length=20_000)
    code: str | None = Field(default=None, max_length=MAX_CHAT_CODE_CHARS)
    wf_context: dict | None = None
    runtime_payload: dict | None = None
    fast_mode: bool = True

    @model_validator(mode="after")
    def validate_context_payload(self) -> "ChatRequest":
        _validate_json_payload("wf_context", self.wf_context)
        _validate_json_payload("runtime_payload", self.runtime_payload)
        if _json_size_bytes(self.merged_runtime_payload()) > MAX_CHAT_CONTEXT_BYTES:
            raise ValueError(f"merged runtime context must not exceed {MAX_CHAT_CONTEXT_BYTES} bytes")
        return self

    def normalized_code(self) -> str | None:
        if self.code is None:
            return None
        return self.code if self.code.strip() else None

    def merged_runtime_payload(self) -> dict[str, Any]:
        return merge_chat_runtime_context(self.runtime_payload, self.wf_context)


def _validate_json_payload(label: str, payload: dict | None) -> None:
    if payload is None:
        return
    try:
        json.dumps(payload, ensure_ascii=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must be JSON-serializable") from exc


def _json_size_bytes(payload: dict[str, Any]) -> int:
    return len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _deep_merge_dicts(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(merged.get(key), dict) and isinstance(value, dict):
            merged[key] = _deep_merge_dicts(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def merge_chat_runtime_context(
    runtime_payload: dict | None,
    wf_context: dict | None,
) -> dict[str, Any]:
    """Build TaskContext.runtime_payload from chat inputs.

    runtime_payload is the full low-code runtime snapshot. wf_context is a
    convenience alias for the snapshot's "wf" object and is merged into it.
    """
    merged: dict[str, Any] = copy.deepcopy(runtime_payload) if runtime_payload is not None else {}
    if wf_context is not None:
        wf_payload = merged.get("wf")
        if isinstance(wf_payload, dict):
            merged["wf"] = _deep_merge_dicts(wf_context, wf_payload)
        else:
            merged["wf"] = copy.deepcopy(wf_context)
    return merged or {"wf": {"vars": {}}}


def create_task_envelope_from_chat(
    message: str,
    *,
    code: str | None = None,
    wf_context: dict | None = None,
    runtime_payload: dict | None = None,
    fast_mode: bool = True,
) -> TaskEnvelope:
    """Создает TaskEnvelope из чат-сообщения пользователя."""
    task_id = uuid4()
    session_id = uuid4()
    now = datetime.now(timezone.utc)
    merged_runtime_payload = merge_chat_runtime_context(runtime_payload, wf_context)

    # Формируем контекст с runtime_payload
    context = TaskContext(
        existing_code=code if code and code.strip() else None,
        runtime_payload=merged_runtime_payload,
        files=[],
        clarification_history=[],
    )

    # Настройки UI по умолчанию
    ui_settings = UISettings(
        show_contract=True,
        show_test_plan=True,
        show_stage_summaries=True,
        auto_execute_tests=True,
        auto_repair=True,
        enable_retrieval=True,
        generate_md_explanation=False,
        fast_mode=fast_mode,
    )

    return TaskEnvelope(
        task_id=task_id,
        session_id=session_id,
        created_at=now,
        language="ru",
        mode=TaskMode.LOWCODE_BINDING,
        user_prompt=message,
        context=context,
        ui_settings=ui_settings,
    )


def run_pipeline_background(orchestrator, artifact_store, task_envelope: TaskEnvelope | None, job_id: str):
    """Запускает пайплайн в фоне."""
    try:
        # resume_job runs the loop for the job
        orchestrator.resume_job(job_id)
    except Exception as e:
        # Логируем ошибку
        print(f"Pipeline error for job {job_id}: {e}")


@router.post("/api/chat")
async def chat(req: ChatRequest, request: Request, background_tasks: BackgroundTasks):
    """Принимает сообщение из чата, создает TaskEnvelope и запускает job в фоне.

    Возвращает job_id сразу для поллинга через /jobs/{job_id}/history
    """
    if not _llm.is_available():
        raise HTTPException(503, "Ollama not available")

    # Получаем зависимости из app state
    orchestrator = request.app.state.orchestrator
    artifact_store = request.app.state.artifact_store

    # Создаем TaskEnvelope с runtime_payload из контекста
    task_envelope = create_task_envelope_from_chat(
        message=req.message,
        code=req.normalized_code(),
        wf_context=req.wf_context,
        runtime_payload=req.runtime_payload,
        fast_mode=req.fast_mode,
    )

    # Создаем сессию (ui_settings обязательный параметр)
    session = artifact_store.create_session(
        ui_settings=task_envelope.ui_settings,
        session_id=task_envelope.session_id,
        created_at=task_envelope.created_at,
    )

    # Создаем job
    job = artifact_store.create_job(
        session_id=session.id,
        status=AgentEventStatus.PENDING,
        current_stage=WorkflowStage.TASK_INTAKE,
    )

    # Сохраняем task_envelope как артефакт
    artifact_store.save_artifact(
        job_id=job.id,
        artifact_type="task_envelope",
        payload=task_envelope,
        version=1,
    )

    # Добавляем событие создания job
    artifact_store.append_event(
        job_id=job.id,
        stage=WorkflowStage.TASK_INTAKE,
        status=AgentEventStatus.COMPLETED,
        summary="Создан новый job для пользовательской задачи",
        payload={"task_id": str(task_envelope.task_id), "session_id": str(session.id)},
        created_at=task_envelope.created_at,
    )

    # Обновляем статус job
    artifact_store.update_job(
        job_id=job.id,
        status=AgentEventStatus.PENDING,
        current_stage=WorkflowStage.CONTRACT_BUILD,
    )

    # Добавляем событие перехода
    artifact_store.append_event(
        job_id=job.id,
        stage=WorkflowStage.CONTRACT_BUILD,
        status=AgentEventStatus.PENDING,
        summary="Job поставлен в очередь на построение контракта",
    )

    # Запускаем пайплайн в фоне
    background_tasks.add_task(run_pipeline_background, orchestrator, artifact_store, task_envelope, str(job.id))

    # Возвращаем job_id сразу
    return {
        "job_id": str(job.id),
        "status": "pending",
        "current_stage": "contract_build",
        "iteration_count": 0,
        "stop_reason": "",
        "content": f"Задача запущена. Job ID: {job.id}"
    }
