from skebot_core.app_factory import create_app
from skebot_core.artifact_store import SQLiteArtifactStore
from skebot_core.contract_builder import ContractBuilder
from skebot_core.contract_reviewer import ContractReviewer
from skebot_core.llm_adapter import OllamaLLMAdapter


app = create_app("backend-orchestrator")
app.state.artifact_store = SQLiteArtifactStore.from_env()
app.state.llm_adapter = OllamaLLMAdapter.from_env()
app.state.contract_builder = ContractBuilder(
    llm_adapter=app.state.llm_adapter,
    artifact_store=app.state.artifact_store,
)
app.state.contract_reviewer = ContractReviewer(
    llm_adapter=app.state.llm_adapter,
    artifact_store=app.state.artifact_store,
)
