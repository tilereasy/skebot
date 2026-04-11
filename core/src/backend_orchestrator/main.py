from fastapi import HTTPException

from skebot_core.app_factory import create_app
from skebot_core.artifact_store import SQLiteArtifactStore
from skebot_core.clarification_workflow import ClarificationAnswerSubmission, ClarificationWorkflow
from skebot_core.coder import Coder
from skebot_core.contract_builder import ContractBuilder
from skebot_core.contract_reviewer import ContractReviewer
from skebot_core.llm_adapter import OllamaLLMAdapter
from skebot_core.schemas import TaskEnvelope
from skebot_core.test_planner import TestPlanner
from skebot_core.test_plan_reviewer import TestPlanReviewer
from skebot_core.tester import Tester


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
app.state.clarification_workflow = ClarificationWorkflow(
    artifact_store=app.state.artifact_store,
)


def _get_latest_task_envelope(job_id: str) -> TaskEnvelope:
    artifacts = app.state.artifact_store.list_job_artifacts(job_id, artifact_type="task_envelope")
    if not artifacts:
        raise HTTPException(status_code=404, detail=f"TaskEnvelope history for job {job_id} was not found")
    return TaskEnvelope.model_validate(artifacts[-1].payload_json)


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
