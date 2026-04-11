from skebot_core.app_factory import create_app
from skebot_core.artifact_store import SQLiteArtifactStore
from skebot_core.llm_adapter import OllamaLLMAdapter


app = create_app("backend-orchestrator")
app.state.artifact_store = SQLiteArtifactStore.from_env()
app.state.llm_adapter = OllamaLLMAdapter.from_env()
