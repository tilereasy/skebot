from uuid import UUID
from .chat_router import router as chat_router
from fastapi import BackgroundTasks, HTTPException
from pydantic import BaseModel, ConfigDict, Field, NonNegativeInt
from lua_pipeline.router import router as lua_router
from skebot_core.app_factory import create_app
from skebot_core.artifact_store import ArtifactStoreNotFoundError, SQLiteArtifactStore, StoredJob
from skebot_core.clarification_workflow import ClarificationAnswerSubmission, ClarificationWorkflow
from skebot_core.coder import Coder
from skebot_core.contract_builder import ContractBuilder
from skebot_core.contract_reviewer import ContractReviewer
from skebot_core.executor_client import ExecutorHTTPClient
from fastapi.middleware.cors import CORSMiddleware

from skebot_core.llm_adapter import OllamaLLMAdapter
from skebot_core.orchestrator import OrchestrationResult, PipelineOrchestrator
from skebot_core.schemas import (
    AgentEventStatus,
    CodeCandidate,
    TaskEnvelope,
    WorkflowStage,
)
from skebot_core.suggestion_generator import SuggestionGenerator
from skebot_core.test_planner import TestPlanner
from skebot_core.test_plan_reviewer import TestPlanReviewer
from skebot_core.tester import Tester
from lua_validator import LuaValidator


class PipelineRunResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    job_id: UUID
    status: AgentEventStatus
    current_stage: WorkflowStage
    iteration_count: NonNegativeInt
    stop_reason: str


class GenerateResponse(PipelineRunResponse):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)

    code: str | None = None
    suggestions: list[str] = Field(default_factory=list)


class CleanGenerateResponse(BaseModel):
    code: str | None = None
    suggestions: list[str] = Field(default_factory=list)


class AddCommentsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)

    code: str = Field(min_length=1)


class AddCommentsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)

    code: str


app = create_app("backend-orchestrator")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(chat_router)
app.state.artifact_store = SQLiteArtifactStore.from_env()
app.state.llm_adapter = OllamaLLMAdapter.from_env()
app.state.contract_builder = ContractBuilder(
    llm_adapter=app.state.llm_adapter,
    artifact_store=app.state.artifact_store,
)
app.state.coder = Coder(
    llm_adapter=app.state.llm_adapter,
    artifact_store=app.state.artifact_store,
)
app.state.contract_reviewer = ContractReviewer(
    llm_adapter=app.state.llm_adapter,
    artifact_store=app.state.artifact_store,
)
app.state.test_planner = TestPlanner(
    llm_adapter=app.state.llm_adapter,
    artifact_store=app.state.artifact_store,
)
app.state.test_plan_reviewer = TestPlanReviewer(
    llm_adapter=app.state.llm_adapter,
    artifact_store=app.state.artifact_store,
)
app.state.tester = Tester(
    artifact_store=app.state.artifact_store,
)
app.state.executor_client = ExecutorHTTPClient.from_env()
app.state.clarification_workflow = ClarificationWorkflow(
    artifact_store=app.state.artifact_store,
)
app.state.suggestion_generator = SuggestionGenerator(
    llm_adapter=app.state.llm_adapter,
    artifact_store=app.state.artifact_store,
)
app.state.lua_validator = LuaValidator()
app.state.orchestrator = PipelineOrchestrator(
    artifact_store=app.state.artifact_store,
    contract_builder=app.state.contract_builder,
    contract_reviewer=app.state.contract_reviewer,
    test_planner=app.state.test_planner,
    test_plan_reviewer=app.state.test_plan_reviewer,
    coder=app.state.coder,
    tester=app.state.tester,
    executor_client=app.state.executor_client,
    lua_validator=app.state.lua_validator,
)


def _get_latest_task_envelope(job_id: str) -> TaskEnvelope:
    artifacts = app.state.artifact_store.list_job_artifacts(job_id, artifact_type="task_envelope")
    if not artifacts:
        raise HTTPException(status_code=404, detail=f"TaskEnvelope history for job {job_id} was not found")
    return TaskEnvelope.model_validate(artifacts[-1].payload_json)


def _get_latest_artifact_model(job_id: UUID | str, artifact_type: str, model_type):
    artifacts = app.state.artifact_store.list_job_artifacts(job_id, artifact_type=artifact_type)
    if not artifacts:
        return None
    return model_type.model_validate(artifacts[-1].payload_json)


def _serialize_job_state(job: StoredJob) -> PipelineRunResponse:
    return PipelineRunResponse(
        job_id=job.id,
        status=job.status,
        current_stage=job.current_stage,
        iteration_count=job.iteration_count,
        stop_reason=job.stop_reason,
    )


def _serialize_pipeline_result(result: OrchestrationResult) -> PipelineRunResponse:
    try:
        return _serialize_job_state(app.state.artifact_store.get_job(result.job_id))
    except ArtifactStoreNotFoundError:
        return PipelineRunResponse(
            job_id=result.job_id,
            status=result.status,
            current_stage=result.current_stage,
            iteration_count=result.iteration_count,
            stop_reason=result.stop_reason,
        )


@app.post(
    "/generate",
    response_model=CleanGenerateResponse,
    tags=["generation"],
    summary="Generate code from user prompt",
    operation_id="generate",
)
async def generate_code(task: TaskEnvelope) -> CleanGenerateResponse:
    # Запускаем пайплайн и ждем завершения (или остановки на уточнение)
    result = app.state.orchestrator.start_job(task)
    pipeline_state = _serialize_pipeline_result(result)
    
    # Извлекаем финальный код
    candidate = _get_latest_artifact_model(pipeline_state.job_id, "code_candidate", CodeCandidate)
    
    # Генерируем предложения по улучшению на основе финального состояния
    suggestion_artifact = app.state.suggestion_generator.generate_for_job(
        pipeline_state.job_id,
        status=pipeline_state.status,
        current_stage=pipeline_state.current_stage,
        stop_reason=pipeline_state.stop_reason,
    )
    
    return CleanGenerateResponse(
        code=candidate.code if candidate is not None else None,
        suggestions=app.state.suggestion_generator.flatten(suggestion_artifact),
    )


@app.post(
    "/pipeline/run",
    response_model=PipelineRunResponse,
    tags=["orchestration"],
    summary="Run full agent generation pipeline in background",
)
@app.post("/jobs/run", response_model=PipelineRunResponse, include_in_schema=False)
async def run_job(task: TaskEnvelope, background_tasks: BackgroundTasks) -> PipelineRunResponse:
    from skebot_core.orchestrator import WorkflowStage
    from skebot_core.schemas import AgentEventStatus
    
    app.state.orchestrator._ensure_session(task)
    job = app.state.artifact_store.create_job(
        task.session_id,
        status=AgentEventStatus.PENDING,
        current_stage=WorkflowStage.TASK_INTAKE,
    )
    app.state.artifact_store.save_artifact(job.id, "task_envelope", task, version=1)
    
    from .chat_router import run_pipeline_background
    background_tasks.add_task(
        run_pipeline_background, 
        app.state.orchestrator, 
        app.state.artifact_store, 
        task, 
        str(job.id)
    )

    return _serialize_job_state(job)


@app.post("/jobs/{job_id}/resume", response_model=PipelineRunResponse)
async def resume_job(job_id: str, background_tasks: BackgroundTasks) -> PipelineRunResponse:
    try:
        job = app.state.artifact_store.get_job(job_id)
        # Check if job is in a state that can be resumed
        from skebot_core.schemas import AgentEventStatus
        if job.status not in {AgentEventStatus.PENDING, AgentEventStatus.WAITING_USER_CLARIFICATION}:
             raise HTTPException(status_code=400, detail=f"Job {job_id} is in status {job.status} and cannot be resumed")

        from .chat_router import run_pipeline_background
        background_tasks.add_task(
            run_pipeline_background,
            app.state.orchestrator,
            app.state.artifact_store,
            None, # Task is already in artifact store
            job_id
        )
    except ArtifactStoreNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    
    return _serialize_job_state(job)


@app.get("/jobs/{job_id}/history")
async def job_history(job_id: str) -> dict:
    try:
        history = app.state.orchestrator.get_job_history(job_id)
    except ArtifactStoreNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return history.model_dump(mode="json")


@app.get("/jobs/{job_id}/clarifications")
async def list_clarifications(job_id: str) -> list[dict]:
    requests = app.state.clarification_workflow.list_clarification_requests(job_id)
    return [item.model_dump(mode="json") for item in requests]


def _resume_pipeline_background(job_id: str) -> None:
    try:
        app.state.orchestrator.resume_job(job_id)
    except Exception as e:
        print(f"Pipeline resume error for job {job_id}: {e}")


@app.post("/jobs/{job_id}/clarifications/{clarification_id}/answers")
async def answer_clarification(
    job_id: str,
    clarification_id: str,
    submission: ClarificationAnswerSubmission,
    background_tasks: BackgroundTasks,
) -> dict:
    try:
        task = _get_latest_task_envelope(job_id)
        updated_task = app.state.clarification_workflow.submit_answers(
            task,
            clarification_id,
            submission,
            job_id=job_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    background_tasks.add_task(_resume_pipeline_background, job_id)

    job = app.state.artifact_store.get_job(job_id)
    return {
        "job_id": job_id,
        "status": job.status.value,
        "current_stage": job.current_stage.value,
        "task_envelope": updated_task.model_dump(mode="json"),
    }


@app.get("/lua/library/categories")
async def get_categories():
    return {"categories": ["arrays", "datetime", "files", "math", "strings", "tables", "utils", "validation", "wf"]}

@app.get("/lua/library/category/{category}")
async def get_category(category: str):
    from pathlib import Path
    snippets_dir = Path("/app/src/lua_library/snippets") / category

    if not snippets_dir.exists():
        return []

    items = []
    for lua_file in snippets_dir.glob("*.lua"):
        name = lua_file.stem
        code = lua_file.read_text(encoding='utf-8')
        items.append({"name": name, "code": code})

    return items


@app.post("/add-comments", response_model=AddCommentsResponse, tags=["utilities"], summary="Add comments to Lua code via Ollama")
async def add_comments(request: AddCommentsRequest) -> AddCommentsResponse:
    from skebot_core.llm_adapter import GenerationSettings

    prompt = f"""Add detailed comments to the following Lua code. Explain what each function and key lines do. Preserve the code completely, only add comments.

```lua
{request.code}
```

Return the commented code wrapped in a Lua code block."""

    settings = GenerationSettings(
        prompt_template_id="add_comments",
        temperature=0.0,
        num_predict=2048,
    )

    try:
        commented_code = app.state.llm_adapter.generate_code(prompt, settings)
        return AddCommentsResponse(code=commented_code)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"LLM generation failed: {exc}") from exc
