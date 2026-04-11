from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, NonNegativeInt

from skebot_core.app_factory import create_app
from skebot_core.artifact_store import ArtifactStoreNotFoundError, SQLiteArtifactStore
from skebot_core.clarification_workflow import ClarificationAnswerSubmission, ClarificationWorkflow
from skebot_core.coder import Coder
from skebot_core.contract_builder import ContractBuilder
from skebot_core.contract_reviewer import ContractReviewer
from skebot_core.executor_client import ExecutorHTTPClient
from skebot_core.llm_adapter import OllamaLLMAdapter
from skebot_core.orchestrator import OrchestrationResult, PipelineOrchestrator
from skebot_core.schemas import (
    AgentEventStatus,
    CodeCandidate,
    Contract,
    RepairBrief,
    ReviewDecision,
    RootCause,
    TaskEnvelope,
    WorkflowStage,
)
from skebot_core.test_planner import TestPlanner
from skebot_core.test_plan_reviewer import TestPlanReviewer
from skebot_core.tester import Tester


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


@app.post(
    "/generate",
    response_model=GenerateResponse,
    tags=["generation"],
    summary="Run full pipeline and return final code plus user suggestions",
    operation_id="generate",
)
async def generate_code(task: TaskEnvelope) -> GenerateResponse:
    result = app.state.orchestrator.start_job(task)
    pipeline = _serialize_pipeline_result(result)
    candidate = _get_latest_artifact_model(result.job_id, "code_candidate", CodeCandidate)
    suggestions = _build_generate_suggestions(result.job_id)
    return GenerateResponse(
        job_id=pipeline.job_id,
        status=pipeline.status,
        current_stage=pipeline.current_stage,
        iteration_count=pipeline.iteration_count,
        stop_reason=pipeline.stop_reason,
        code=candidate.code if candidate is not None else None,
        suggestions=suggestions,
    )


def _build_generate_suggestions(job_id: UUID | str) -> list[str]:
    contract = _get_latest_artifact_model(job_id, "contract", Contract)
    contract_review = _get_latest_artifact_model(job_id, "contract_review_decision", ReviewDecision)
    test_review = _get_latest_artifact_model(job_id, "test_plan_review_decision", ReviewDecision)
    repair_brief = _get_latest_artifact_model(job_id, "repair_brief", RepairBrief)
    suggestions: list[str] = []

    if contract is not None:
        suggestions.extend(f"Уточните недостающие данные: {item}" for item in contract.missing_information)
        suggestions.extend(contract.clarification_questions)
        if contract.edge_cases:
            preview = "; ".join(contract.edge_cases[:2])
            suggestions.append(f"Зафиксируйте ожидаемое поведение на edge cases: {preview}.")
        if any(output.format == "json_lua_binding" for output in contract.outputs):
            output_names = ", ".join(output.name for output in contract.outputs)
            suggestions.append(
                f"Если важен формат lowcode binding, указывайте output key и формат результата явно: {output_names}."
            )

    for review in (contract_review, test_review):
        if review is None:
            continue
        suggestions.extend(f"Добавьте в постановку явное требование: {item}" for item in review.missing_requirements)
        suggestions.extend(f"Сделайте требование конкретнее: {item}" for item in review.weakened_requirements)
        suggestions.extend(review.clarification_questions)

    if repair_brief is not None:
        if repair_brief.suspected_root_cause == RootCause.CODE:
            suggestions.extend(
                f"Чтобы сократить repair-итерации, заранее уточняйте: {item}" for item in repair_brief.fix_targets
            )
        elif repair_brief.suspected_root_cause == RootCause.TASK:
            suggestions.extend(repair_brief.clarification_questions)
        elif repair_brief.suspected_root_cause == RootCause.EXECUTOR:
            suggestions.append("Проверьте доступность локального runtime и инфраструктурных зависимостей.")

    if not suggestions:
        suggestions.append("Добавьте пример входа и ожидаемого результата, чтобы сократить число итераций.")

    return _dedupe_preserve_order(suggestions)[:5]


def _dedupe_preserve_order(items: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for item in items:
        normalized = item.strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        result.append(normalized)
    return result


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
