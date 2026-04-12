from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from lua_pipeline.router import _pipeline, _llm  # используем уже готовое

router = APIRouter()


class ChatRequest(BaseModel):
    message: str
    code: str | None = None
    wf_context: dict | None = None


@router.post("/api/chat")
async def chat(req: ChatRequest):
    if not _llm.is_available():
        raise HTTPException(503, "Ollama not available")

    r = _pipeline.run(task=req.message, skip_review=False, max_fixes=1)

    if r.success:
        return {
            "content": f"```lua\n{r.code}\n```"
        }

    return {
        "content": "Ошибка:\n" + "\n".join(r.errors or [])
    }