"""
FastAPI router for Lua generation endpoints.

INTEGRATION: add to your existing FastAPI app in one line:

    # In backend_orchestrator/main.py or executor/main.py:
    from lua_pipeline.router import router as lua_router
    app.include_router(lua_router)

That's it. No other changes needed.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from lua_agents import LLMClient
from lua_library import SnippetLibrary
from lua_validator import LuaValidator
from lua_pipeline import LuaPipeline

router = APIRouter(prefix="/lua", tags=["lua"])

# Singletons (created once on import)
_llm = LLMClient()
_library = SnippetLibrary()
_validator = LuaValidator()
_pipeline = LuaPipeline(llm=_llm, library=_library, validator=_validator)


# ── Schemas ───────────────────────────────────────────

class GenerateRequest(BaseModel):
    task: str = Field(..., min_length=3)
    skip_review: bool = False
    max_fixes: int = Field(default=3, ge=0, le=10)


class GenerateResponse(BaseModel):
    success: bool
    code: str
    plan: dict | None = None
    validation_ok: bool = False
    fix_attempts: int = 0
    review: dict | None = None
    errors: list[str] = []


class ValidateRequest(BaseModel):
    code: str = Field(..., min_length=1)


class ValidateResponse(BaseModel):
    valid: bool
    syntax_ok: bool
    lint_ok: bool
    errors: list[str]
    warnings: list[str]


class SnippetOut(BaseModel):
    name: str
    category: str
    desc: str
    tags: list[str]
    code: str
    score: float



# ── Endpoints ─────────────────────────────────────────


@router.get("/health")
async def lua_health():
    ok = _llm.is_available()
    return {"status": "ok" if ok else "degraded", "ollama": ok}


@router.post("/generate", response_model=GenerateResponse)
async def lua_generate(req: GenerateRequest):
    if not _llm.is_available():
        raise HTTPException(503, "Ollama not available")

    r = _pipeline.run(task=req.task, skip_review=req.skip_review, max_fixes=req.max_fixes)
    return GenerateResponse(
        success=r.success,
        code=r.code,
        plan=r.plan,
        validation_ok=r.validation.valid if r.validation else False,
        fix_attempts=r.fix_attempts,
        review=r.review,
        errors=r.errors,
    )


@router.post("/validate", response_model=ValidateResponse)
async def lua_validate(req: ValidateRequest):
    r = _validator.validate(req.code)
    return ValidateResponse(
        valid=r.valid, syntax_ok=r.syntax_ok, lint_ok=r.lint_ok,
        errors=r.errors, warnings=r.warnings,
    )


@router.get("/library/search", response_model=list[SnippetOut])
async def lua_library_search(query: str, top_k: int = 5):
    return [
        SnippetOut(name=s.name, category=s.category, desc=s.desc,
                   tags=s.tags, code=s.code, score=s.score)
        for s in _library.search(query, top_k)
    ]


@router.get("/library/categories")
async def lua_library_categories():
    return {"categories": _library.get_categories()}


@router.get("/library/category/{category}", response_model=list[SnippetOut])
async def lua_library_category(category: str):
    results = _library.get_by_category(category)
    if not results:
        raise HTTPException(404, f"Category '{category}' not found")
    return [
        SnippetOut(name=s.name, category=s.category, desc=s.desc,
                   tags=s.tags, code=s.code, score=s.score)
        for s in results
    ]
