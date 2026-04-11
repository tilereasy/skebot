from executor.runtime import ExecuteRequest, ExecutorService
from skebot_core.app_factory import create_app
from skebot_core.artifact_store import SQLiteArtifactStore


app = create_app("executor")
app.state.artifact_store = SQLiteArtifactStore.from_env()
app.state.executor_service = ExecutorService(
    artifact_store=app.state.artifact_store,
)
app.state.executor_service.validate_runtime()


@app.post("/execute")
def execute(request: ExecuteRequest) -> dict:
    result = app.state.executor_service.execute(request)
    return result.model_dump(mode="json")
