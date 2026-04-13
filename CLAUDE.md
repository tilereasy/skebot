# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What This Project Is

**skebot** — an AI-powered Lua code generation system. Users submit a task description; the backend runs a multi-stage LLM pipeline to produce a formal contract, a test plan, and Lua code, then executes and repairs the code iteratively until all tests pass.

The LLM is a local Ollama server (default model: `qwen2.5-coder:3b`). Lua is executed via a compiled `lua5.5` binary inside Docker. The SQLite artifact store persists every intermediate artifact from every pipeline run.

## Running the System

```bash
# Recommended: use the launcher (starts Ollama + Docker services)
skebot-launcher \
  --model qwen2.5-coder:3b \
  --num-ctx 4096 \
  --num-predict 256 \
  --num-batch 1 \
  --parallel 1

# Skip Docker (local Ollama only, bring up services manually)
skebot-launcher --model qwen2.5-coder:3b --skip-containers

# Start just the Docker services
docker compose up

# Start Ollama manually
OLLAMA_HOST=127.0.0.1:11434 \
OLLAMA_CONTEXT_LENGTH=4096 \
OLLAMA_NUM_PARALLEL=1 \
OLLAMA_MAX_LOADED_MODELS=1 \
OLLAMA_NO_CLOUD=1 \
ollama serve
```

Service ports: backend-orchestrator `:8000`, executor `:8001`, frontend `:3000`.

## Tests

Tests use Python `unittest` and live in `core/tests/`. Run them from the repo root with:

```bash
python -m pytest core/tests/

# Single test file
python -m pytest core/tests/test_orchestrator.py

# Single test case
python -m pytest core/tests/test_orchestrator.py::TestClassName::test_method_name
```

Install dev dependencies first: `pip install -r core/requirements.txt`.

## Pipeline Architecture

The central component is `PipelineOrchestrator` (`core/src/skebot_core/orchestrator.py`, ~3000 lines). It is a state machine that drives these stages in order:

```
TaskEnvelope (user request)
  → ContractBuilder       # LLM generates a formal spec (inputs, outputs, constraints, edge cases)
  → ContractReviewer      # LLM validates completeness; may request regeneration or clarification
  → TestPlanner           # LLM generates structured test cases from the contract
  → TestPlanReviewer      # LLM validates test coverage
  → Coder                 # LLM generates Lua 5.5 code
  → Tester                # Wraps code in a Lua test harness
  → Executor              # Runs lua5.5 subprocess, parses PASS/FAIL/SUMMARY lines
  → (loop if failures)    # RepairBrief → Coder regeneration
  → SuggestionGenerator   # Produces user-facing recommendations
```

Iteration budgets by complexity: simple=2, medium=4 (default), hard=5 (these cap per-stage loops, not total stages).

The orchestrator calls the executor service over HTTP via `ExecutorClient` (`executor_client.py`). The executor is a separate FastAPI app that spawns the `lua5.5` subprocess with timeout and memory limits.

## Key Files

| File | Purpose |
|---|---|
| `core/src/skebot_core/orchestrator.py` | Main pipeline state machine |
| `core/src/skebot_core/schemas.py` | All Pydantic models (TaskEnvelope, Contract, TestPlan, CodeCandidate, ExecutionResult, etc.) |
| `core/src/skebot_core/prompts.py` | All LLM prompt templates |
| `core/src/skebot_core/llm_adapter.py` | Ollama HTTP client; generates JSON with validation + repair loops |
| `core/src/skebot_core/artifact_store.py` | SQLite persistence; stores every artifact by job/version |
| `core/src/executor/runtime.py` | Lua subprocess execution + output parsing |
| `core/src/backend_orchestrator/main.py` | FastAPI app with HTTP API routes |
| `misc/API.md` | Complete HTTP API specification |
| `misc/PROMPT_SCHEMA_GUIDE.md` | Formal schema definitions with example JSON payloads |

## Data Flow Details

- **Input:** `TaskEnvelope` — task description, `existing_code`, `runtime_payload` (variable bindings), `clarification_history`.
- **Contract:** Named bindings (e.g., `lastEmail`), constraints (`use_direct_data_access`, `wrap_lua_in_jsonstring`), edge cases. Inputs use structured paths like `wf.vars.emails`.
- **Execution:** `ExecutionResult` contains per-test pass/fail, runtime errors, and a summary. Failures feed into `RepairBrief` which identifies fix targets for the Coder.
- **Clarification:** If the pipeline cannot proceed, it emits a `ClarificationRequest` and pauses with stop reason `waiting_user_clarification`. The frontend polls `/jobs/{job_id}` and POSTs answers to `/jobs/{job_id}/clarify`.
- **Fingerprinting** (`fingerprints.py`): hashes artifact content to detect redundant regeneration cycles.

## LLM Adapter Behavior

`LLMAdapter` calls the Ollama `/api/generate` endpoint. Temperature is configured per-stage (typically `0` for deterministic output). It enforces JSON output by re-prompting on validation failures up to a retry limit. Configure via env vars: `OLLAMA_URL`, `OLLAMA_MODEL`.

## Frontend

Vanilla JS + HTML single-page app (`frontend/`). Communicates with the backend via `fetch`. Includes a Lua snippet library browser (9 categories) and in-browser Lua execution via Fengari (Lua 5.1 in WASM). Theme stored in `localStorage`.

## Docker Compose

Three services share a `skebot-core-data` volume for the SQLite database:
- `backend-orchestrator` — mounts core source, runs uvicorn on port 8000
- `executor` — mounts core source, runs uvicorn on port 8001, contains the `lua5.5` binary
- `frontend` — serves static files via `python -m http.server 3000`

Both backend services resolve Ollama at `http://host.docker.internal:11434`.

## Test Patterns

Tests use fakes/stubs defined within test files (e.g., `FailingLLMAdapter`, `FakeContractReviewer`, `LocalExecutorClient`) rather than mocking internal modules. `CONTRACT_EXAMPLE` and `TASK_ENVELOPE_EXAMPLE` from `schemas.py` are used as canonical test fixtures.
