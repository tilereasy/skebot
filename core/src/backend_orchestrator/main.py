from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, NonNegativeInt, field_validator, model_validator

from skebot_core.app_factory import create_app
from skebot_core.artifact_store import ArtifactStoreNotFoundError, SQLiteArtifactStore, StoredJob
from skebot_core.clarification_workflow import (
    ClarificationAnswerSubmission,
    ClarificationWorkflow,
)
from skebot_core.coder import Coder
from skebot_core.contract_builder import ContractBuilder
from skebot_core.contract_reviewer import ContractReviewer
from skebot_core.executor_client import ExecutorHTTPClient
from skebot_core.llm_adapter import OllamaLLMAdapter
from skebot_core.orchestrator import OrchestrationResult, PipelineOrchestrator
from skebot_core.schemas import (
    AgentEventStatus,
    ClarificationStatus,
    CodeCandidate,
    TASK_ENVELOPE_EXAMPLE,
    TaskEnvelope,
    TaskContext,
    TaskMode,
    UISettings,
    UserSuggestionsArtifact,
    WorkflowStage,
)
from skebot_core.suggestion_generator import SuggestionGenerator
from skebot_core.test_planner import TestPlanner
from skebot_core.test_plan_reviewer import TestPlanReviewer
from skebot_core.tester import Tester


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


DEFAULT_UI_SETTINGS = UISettings.model_validate(TASK_ENVELOPE_EXAMPLE["ui_settings"])


class PipelineRunResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    job_id: UUID
    status: AgentEventStatus
    current_stage: WorkflowStage
    iteration_count: NonNegativeInt
    stop_reason: str


class GenerateResponse(PipelineRunResponse):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)

    session_id: UUID
    code: str | None = None
    questions: list[str] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)


class FrontendTaskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    prompt: str | None = None
    task_id: UUID | None = None
    session_id: UUID | None = None
    created_at: datetime | None = None
    language: str = "ru"
    mode: TaskMode = TaskMode.LOWCODE_BINDING
    user_prompt: str | None = None
    context: TaskContext = Field(default_factory=TaskContext)
    ui_settings: UISettings | None = None

    @model_validator(mode="after")
    def validate_prompt_fields(self) -> "FrontendTaskRequest":
        if not (self.prompt or self.user_prompt):
            raise ValueError("either prompt or user_prompt must be provided")
        return self

    @field_validator("created_at")
    @classmethod
    def validate_created_at(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("created_at must include timezone information")
        return value

    def to_task_envelope(self) -> TaskEnvelope:
        return TaskEnvelope(
            task_id=self.task_id or uuid4(),
            session_id=self.session_id or uuid4(),
            created_at=self.created_at or _utcnow(),
            language=self.language,
            mode=self.mode,
            user_prompt=self.user_prompt or self.prompt or "",
            context=self.context,
            ui_settings=self.ui_settings or DEFAULT_UI_SETTINGS,
        )


class JobStatusResponse(GenerateResponse):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)

    created_at: datetime
    updated_at: datetime


class SessionJobResponse(PipelineRunResponse):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)

    session_id: UUID
    created_at: datetime
    updated_at: datetime
    code: str | None = None
    questions: list[str] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)


app = create_app("backend-orchestrator")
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
app.state.orchestrator = PipelineOrchestrator(
    artifact_store=app.state.artifact_store,
    contract_builder=app.state.contract_builder,
    contract_reviewer=app.state.contract_reviewer,
    test_planner=app.state.test_planner,
    test_plan_reviewer=app.state.test_plan_reviewer,
    coder=app.state.coder,
    tester=app.state.tester,
    executor_client=app.state.executor_client,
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


def _serialize_pipeline_result(result: OrchestrationResult) -> PipelineRunResponse:
    return PipelineRunResponse(
        job_id=result.job_id,
        status=result.status,
        current_stage=result.current_stage,
        iteration_count=result.iteration_count,
        stop_reason=result.stop_reason,
    )


def _latest_pending_questions(job_id: UUID | str) -> list[str]:
    questions: list[str] = []
    for thread in app.state.artifact_store.list_job_clarification_requests(job_id):
        if thread.status != ClarificationStatus.PENDING:
            continue
        for entry in thread.entries:
            if entry.answer is None:
                questions.append(entry.question)
    seen: set[str] = set()
    result: list[str] = []
    for question in questions:
        normalized = question.strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        result.append(normalized)
    return result


def _infer_stop_reason(job: StoredJob) -> str:
    if job.current_stage == WorkflowStage.COMPLETED:
        return "pipeline_completed"
    if job.status == AgentEventStatus.WAITING_USER_CLARIFICATION or job.current_stage == WorkflowStage.USER_CLARIFICATION:
        return "waiting_user_clarification"

    events = app.state.artifact_store.list_job_events(job.id)
    for event in reversed(events):
        payload = event.payload_json if isinstance(event.payload_json, dict) else {}
        stop_reason = payload.get("stop_reason")
        if isinstance(stop_reason, str) and stop_reason:
            return stop_reason
        summary_lc = event.summary.lower()
        if "code repair" in summary_lc and "лимит" in summary_lc:
            return "code_repair_limit_exhausted"
        if "test regeneration" in summary_lc and "лимит" in summary_lc:
            return "test_regeneration_limit_exhausted"
        if "contract regeneration" in summary_lc and "лимит" in summary_lc:
            return "contract_regeneration_limit_exhausted"
        if "waiting_user_clarification" in summary_lc or "уточня" in summary_lc:
            return "waiting_user_clarification"
    if job.status == AgentEventStatus.ABORTED:
        return "aborted"
    if job.status == AgentEventStatus.FAILED:
        return "failed"
    return job.status.value


def _get_or_create_suggestion_artifact(
    job_id: UUID | str,
    *,
    status: AgentEventStatus,
    current_stage: WorkflowStage,
    stop_reason: str,
) -> UserSuggestionsArtifact:
    existing = _get_latest_artifact_model(job_id, "user_suggestions", UserSuggestionsArtifact)
    current_questions = _latest_pending_questions(job_id)
    if existing is not None:
        same_trigger = (
            existing.trigger_status == status
            and existing.current_stage == current_stage
            and existing.trigger_stop_reason == stop_reason
        )
        if same_trigger:
            existing_questions = [item.strip() for item in existing.questions if item.strip()]
            waiting_for_user = (
                status == AgentEventStatus.WAITING_USER_CLARIFICATION
                or current_stage == WorkflowStage.USER_CLARIFICATION
                or stop_reason == "waiting_user_clarification"
            )
            if waiting_for_user:
                if existing.needs_user_input and existing_questions == current_questions:
                    return existing
            else:
                if not current_questions:
                    return existing
    return app.state.suggestion_generator.generate_for_job(
        job_id,
        status=status,
        current_stage=current_stage,
        stop_reason=stop_reason,
    )


def _build_generate_response(
    *,
    job_id: UUID | str,
    status: AgentEventStatus,
    current_stage: WorkflowStage,
    iteration_count: int,
    stop_reason: str,
    task: TaskEnvelope | None = None,
) -> GenerateResponse:
    effective_task = task or _get_latest_task_envelope(str(job_id))
    candidate = _get_latest_artifact_model(job_id, "code_candidate", CodeCandidate)
    suggestion_artifact = _get_or_create_suggestion_artifact(
        job_id,
        status=status,
        current_stage=current_stage,
        stop_reason=stop_reason,
    )
    questions = _latest_pending_questions(job_id)
    if not questions and suggestion_artifact.needs_user_input:
        questions = suggestion_artifact.questions
    return GenerateResponse(
        job_id=UUID(str(job_id)),
        session_id=effective_task.session_id,
        status=status,
        current_stage=current_stage,
        iteration_count=iteration_count,
        stop_reason=stop_reason,
        code=candidate.code if candidate is not None else None,
        questions=questions,
        suggestions=app.state.suggestion_generator.flatten(suggestion_artifact),
    )


@app.post(
    "/generate",
    response_model=GenerateResponse,
    tags=["generation"],
    summary="Run full pipeline and return final code plus user suggestions",
    operation_id="generate",
)
async def generate_code(task_request: FrontendTaskRequest) -> GenerateResponse:
    task = task_request.to_task_envelope()
    result = app.state.orchestrator.start_job(task)
    return _build_generate_response(
        job_id=result.job_id,
        status=result.status,
        current_stage=result.current_stage,
        iteration_count=result.iteration_count,
        stop_reason=result.stop_reason,
        task=task,
    )


@app.post(
    "/pipeline/run",
    response_model=PipelineRunResponse,
    tags=["orchestration"],
    summary="Run full agent generation pipeline",
)
@app.post("/jobs/run", response_model=PipelineRunResponse, include_in_schema=False)
async def run_job(task: TaskEnvelope) -> PipelineRunResponse:
    result = app.state.orchestrator.start_job(task)
    return _serialize_pipeline_result(result)


@app.post("/jobs/{job_id}/resume", response_model=PipelineRunResponse)
async def resume_job(job_id: str) -> PipelineRunResponse:
    try:
        result = app.state.orchestrator.resume_job(job_id)
    except ArtifactStoreNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _serialize_pipeline_result(result)


@app.get(
    "/jobs/{job_id}",
    response_model=JobStatusResponse,
    tags=["frontend"],
    summary="Get latest frontend-friendly job state",
)
async def get_job_status(job_id: str) -> JobStatusResponse:
    try:
        job = app.state.artifact_store.get_job(job_id)
    except ArtifactStoreNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    task = _get_latest_task_envelope(job_id)
    stop_reason = _infer_stop_reason(job)
    response = _build_generate_response(
        job_id=job.id,
        status=job.status,
        current_stage=job.current_stage,
        iteration_count=job.iteration_count,
        stop_reason=stop_reason,
        task=task,
    )
    return JobStatusResponse(
        **response.model_dump(),
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


@app.post(
    "/jobs/{job_id}/clarify",
    response_model=GenerateResponse,
    tags=["frontend"],
    summary="Submit clarification answers and automatically resume the pipeline",
)
async def clarify_job(job_id: str, submission: ClarificationAnswerSubmission) -> GenerateResponse:
    try:
        pending_requests = [
            item
            for item in app.state.artifact_store.list_job_clarification_requests(job_id)
            if item.status == ClarificationStatus.PENDING
        ]
        if not pending_requests:
            raise HTTPException(status_code=400, detail="No pending clarification for this job")
        latest_request = pending_requests[-1]
        task = _get_latest_task_envelope(job_id)
        updated_task = app.state.clarification_workflow.submit_answers(
            task,
            latest_request.id,
            submission,
            job_id=job_id,
        )
        result = app.state.orchestrator.resume_job(job_id)
    except ArtifactStoreNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _build_generate_response(
        job_id=result.job_id,
        status=result.status,
        current_stage=result.current_stage,
        iteration_count=result.iteration_count,
        stop_reason=result.stop_reason,
        task=updated_task,
    )


@app.get(
    "/sessions/{session_id}/jobs",
    response_model=list[SessionJobResponse],
    tags=["frontend"],
    summary="List jobs for a session in a frontend-friendly format",
)
async def list_session_jobs(session_id: str) -> list[SessionJobResponse]:
    try:
        app.state.artifact_store.get_session(session_id)
    except ArtifactStoreNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    jobs = app.state.artifact_store.list_session_jobs(session_id)
    response: list[SessionJobResponse] = []
    for job in jobs:
        task = _get_latest_task_envelope(str(job.id))
        stop_reason = _infer_stop_reason(job)
        generate_like = _build_generate_response(
            job_id=job.id,
            status=job.status,
            current_stage=job.current_stage,
            iteration_count=job.iteration_count,
            stop_reason=stop_reason,
            task=task,
        )
        response.append(
            SessionJobResponse(
                job_id=job.id,
                session_id=job.session_id,
                status=job.status,
                current_stage=job.current_stage,
                iteration_count=job.iteration_count,
                stop_reason=stop_reason,
                created_at=job.created_at,
                updated_at=job.updated_at,
                code=generate_like.code,
                questions=generate_like.questions,
                suggestions=generate_like.suggestions,
            )
        )
    return response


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


@app.post("/jobs/{job_id}/clarifications/{clarification_id}/answers")
async def answer_clarification(
    job_id: str,
    clarification_id: str,
    submission: ClarificationAnswerSubmission,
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

    job = app.state.artifact_store.get_job(job_id)
    return {
        "job_id": job_id,
        "status": job.status.value,
        "current_stage": job.current_stage.value,
        "task_envelope": updated_task.model_dump(mode="json"),
    }
