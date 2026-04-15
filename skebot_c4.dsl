workspace "Skebot" "AI pipeline for generating Lua low-code bindings" {

    model {

        # ── People ────────────────────────────────────────────────────────────
        developer = person "Developer" "Uses the Skebot UI to generate and debug Lua bindings via chat"

        # ── External systems ──────────────────────────────────────────────────
        ollama = softwareSystem "Ollama" "Local LLM server running qwen2.5-coder:3b" {
            tags "External"
        }
        sqlite = softwareSystem "SQLite" "On-disk artifact and job store" {
            tags "External"
        }
        luaRuntime = softwareSystem "Lua Runtime" "lua5.5 sandbox with luac and luacheck" {
            tags "External"
        }

        # ── Skebot ────────────────────────────────────────────────────────────
        skebot = softwareSystem "Skebot" "Multi-agent system that turns a natural-language task into a validated Lua binding" {

            # ── Containers ────────────────────────────────────────────────────

            frontend = container "Frontend" "Single-page chat UI: submits tasks, polls job status, displays pipeline artifacts" "HTML / Vanilla JS" {
                tags "Frontend"
            }

            backend = container "Backend Orchestrator" "FastAPI service that coordinates the full generation pipeline" "Python 3.12 / FastAPI" {

                # API layer
                chatRouter      = component "ChatRouter"   "POST /api/chat — wraps message in TaskEnvelope, creates session + job, starts pipeline in background; returns job_id immediately" "FastAPI Router · chat_router.py"
                mainRouter      = component "MainRouter"   "POST /generate, /pipeline/run; GET /jobs/{id}/history; POST /jobs/{id}/resume; GET /jobs/{id}/clarifications" "FastAPI Router · main.py"
                luaRouter       = component "LuaRouter"    "POST /lua/generate, /lua/validate; GET /lua/library/*; standalone Lua generation endpoints" "FastAPI Router · lua_pipeline/router.py"

                # Orchestration
                orchestrator    = component "PipelineOrchestrator" "State-machine driver: loops over WorkflowStage enum, dispatches to agents, persists transitions, handles repair budget and noop-escalation" "Python Class · orchestrator.py"

                # LLM agents
                contractBuilder  = component "ContractBuilder"  "LLM agent: TaskEnvelope → Contract (inputs, outputs, edge_cases, constraints, lua_shape, task_type)" "Python Class · contract_builder.py"
                contractReviewer = component "ContractReviewer" "LLM agent: validates Contract for completeness; estimates complexity (SIMPLE/MEDIUM/HARD); may emit CLARIFY_USER decision" "Python Class · contract_reviewer.py"
                testPlanner      = component "TestPlanner"      "LLM agent: Contract → TestPlan (happy / edge / negative cases with oracle_type and input_setup)" "Python Class · test_planner.py"
                testPlanReviewer = component "TestPlanReviewer" "LLM agent: validates TestPlan coverage, rejects hallucinated oracles" "Python Class · test_plan_reviewer.py"
                coder            = component "Coder"            "LLM agent: Contract → CodeCandidate (binding JSON with lua{…}lua values); also repairs from RepairBrief; heuristic fallback if LLM fails" "Python Class · coder.py"
                suggestionGen    = component "SuggestionGenerator" "LLM agent: completed job → user suggestions / follow-up prompts" "Python Class · suggestion_generator.py"

                # Non-LLM agents
                tester           = component "Tester"           "Builds GeneratedTestSuite: Lua harness files (run_tests.lua, runtime mock, fixture tables) from TestPlan without calling LLM" "Python Class · tester.py"
                clarificationWF  = component "ClarificationWorkflow" "Pauses pipeline to gather user answers; merges answers into a new TaskEnvelope version on resume" "Python Class · clarification_workflow.py"

                # Standalone Lua pipeline (used by /lua/*)
                luaPipeline      = component "LuaPipeline"      "Chain: PlannerAgent → CoderAgent → FixerAgent (up to N) → ReviewerAgent; fully independent from the main orchestrator" "Python Class · lua_pipeline/__init__.py"
                luaValidator     = component "LuaValidator"      "Runs luac (syntax) + luacheck (lint); returns ValidationResult with errors and warnings" "Python Class · lua_validator/"
                snippetLibrary   = component "SnippetLibrary"   "Categorised Lua snippet store (arrays, datetime, math, strings, wf, …); used as retrieval hints for LLM prompts" "Python Class · lua_library/"

                # Shared infrastructure
                llmAdapter       = component "OllamaLLMAdapter" "Unified Ollama client: generate_text(), generate_json(schema, retries), generate_code(); raises LLMAdapterError on failure" "Python Class · llm_adapter.py"
                artifactStore    = component "SQLiteArtifactStore" "CRUD for sessions, jobs, artifacts, events, execution_runs, retrieval_hits, clarification_threads" "Python Class · artifact_store.py"
                executorClient   = component "ExecutorHTTPClient" "HTTP stub: serialises ExecuteRequest → POST executor:8001/execute → deserialises ExecutionResult" "Python Class · executor_client.py"
                prompts          = component "PromptLibrary"    "Pure functions that build prompt strings for every LLM call (contract, review, code, repair, test plan, suggestions)" "Python Module · prompts.py"
                schemas          = component "Schemas"          "Pydantic models shared across all agents: TaskEnvelope, Contract, TestPlan, CodeCandidate, RepairBrief, ExecutionResult, WorkflowStage enum, …" "Python Module · schemas.py"
            }

            executor = container "Executor Service" "FastAPI service that runs Lua test suites in an isolated subprocess" "Python 3.12 / FastAPI" {

                executorAPI     = component "ExecutorAPI"     "POST /execute — deserialises ExecuteRequest, delegates to ExecutorService, returns ExecutionResult" "FastAPI Router · executor/main.py"
                executorSvc     = component "ExecutorService" "Creates per-job workdir; writes test files; preflight: luac + luacheck; executes lua5.5 run_tests.lua with timeout + memory limits; parses PASS/FAIL output" "Python Class · executor/runtime.py"
                execArtifact    = component "ExecutorArtifactStore" "Same SQLiteArtifactStore instance wired into executor; persists execution_runs and retrieval_hits" "Python Class · artifact_store.py"
            }
        }

        # ── Relationships: person → system ────────────────────────────────────
        developer -> frontend "Opens in browser; types task prompt; views generated Lua code and pipeline events"
        developer -> skebot "Uses"

        # ── Relationships: system → external ──────────────────────────────────
        skebot -> ollama "Sends generation prompts via HTTP"
        skebot -> sqlite "Reads/writes all pipeline state"
        skebot -> luaRuntime "Spawns subprocesses for lint and test execution"

        # ── Relationships: container level ────────────────────────────────────
        frontend    -> backend   "POST /api/chat; GET /jobs/{id}/history (JSON, port 8000)"
        backend     -> executor  "POST /execute (ExecuteRequest JSON, port 8001)"
        backend     -> ollama    "POST /api/generate"
        backend     -> sqlite    "sqlite3 file I/O"
        executor    -> sqlite    "sqlite3 file I/O"
        executor    -> luaRuntime "subprocess: lua5.5, luac, luacheck"

        # ── Relationships: code level — API layer ──────────────────────────────
        frontend -> chatRouter  "POST /api/chat {message, runtime_payload, fast_mode}"
        frontend -> mainRouter  "GET /jobs/{id}/history · POST /jobs/{id}/resume"

        chatRouter   -> artifactStore  "create_session(); create_job(PENDING); save_artifact(TaskEnvelope)"
        chatRouter   -> orchestrator   "BackgroundTasks: run_job(job_id)"
        mainRouter   -> orchestrator   "resume_job(job_id)"
        mainRouter   -> artifactStore  "get_job_history(job_id)"
        mainRouter   -> clarificationWF "list_clarification_requests(job_id)"
        luaRouter    -> luaPipeline    "run(task, skip_review, max_fixes)"
        luaRouter    -> luaValidator   "validate(code)"
        luaRouter    -> snippetLibrary "search(query, top_k); get_by_category(category)"

        # ── Relationships: code level — Orchestrator → Agents ─────────────────
        orchestrator -> contractBuilder  "build_contract(task, job_id)"
        orchestrator -> contractReviewer "review_contract(contract, task, job_id) → ReviewDecision"
        orchestrator -> testPlanner      "build_test_plan(contract, brief?, job_id) → TestPlan"
        orchestrator -> testPlanReviewer "review_test_plan(contract, plan, job_id) → ReviewDecision"
        orchestrator -> coder            "generate_from_contract(contract, edit_ctx?, job_id) → CodeCandidate"
        orchestrator -> coder            "generate_from_repair_brief(brief, contract, edit_ctx, job_id) → CodeCandidate"
        orchestrator -> tester           "build_test_suite(contract, plan, interface_summary, job_id) → GeneratedTestSuite"
        orchestrator -> executorClient   "execute(ExecuteRequest{code_candidate, test_suite, lint_only}) → ExecutionResult"
        orchestrator -> clarificationWF  "open_from_review(task, contract, review, job_id)"
        orchestrator -> suggestionGen    "generate_for_job(job_id, status, stop_reason)"
        orchestrator -> artifactStore    "save_artifact(); append_event(); update_job(); list_job_artifacts()"

        # ── Relationships: code level — Agents → LLM ──────────────────────────
        contractBuilder  -> prompts    "build_contract_builder_prompt(task, inventory)"
        contractBuilder  -> llmAdapter "generate_json(prompt, ContractBuilderDraft)"
        contractBuilder  -> artifactStore "save_artifact(Contract)"

        contractReviewer -> prompts    "build_contract_reviewer_prompt(contract, task)"
        contractReviewer -> llmAdapter "generate_json(prompt, ContractReviewDraft)"

        testPlanner      -> prompts    "build_test_planner_prompt(contract, brief?)"
        testPlanner      -> llmAdapter "generate_json(prompt, TestPlanDraft)"
        testPlanner      -> artifactStore "save_artifact(TestPlan)"

        testPlanReviewer -> prompts    "build_test_plan_reviewer_prompt(contract, plan)"
        testPlanReviewer -> llmAdapter "generate_json(prompt, TestPlanReviewDraft)"

        coder            -> prompts    "build_coder_from_contract_prompt(); build_coder_from_repair_brief_prompt()"
        coder            -> llmAdapter "generate_json(prompt, CodeCandidateDraft)"
        coder            -> artifactStore "save_artifact(CodeCandidate, CodeEditContext)"

        tester           -> artifactStore "save_artifact(GeneratedTestSuite)"

        suggestionGen    -> prompts    "build_user_suggestions_prompt(job_status, artifacts)"
        suggestionGen    -> llmAdapter "generate_json(prompt, UserSuggestionsDraft)"

        clarificationWF  -> artifactStore "create_clarification_request(); update_clarification_entries()"

        # ── Relationships: code level — LLM adapter → Ollama ──────────────────
        llmAdapter       -> ollama     "POST /api/generate {model, prompt, stream:false, options}"

        # ── Relationships: code level — Artifact store → SQLite ───────────────
        artifactStore    -> sqlite     "INSERT/SELECT sessions, jobs, artifacts, events, execution_runs, clarification_threads"

        # ── Relationships: code level — Standalone Lua pipeline ───────────────
        luaPipeline      -> llmAdapter  "PlannerAgent, CoderAgent, FixerAgent, ReviewerAgent each call generate_text/generate_code"
        luaPipeline      -> luaValidator "validate(code) after each fix attempt"
        luaPipeline      -> snippetLibrary "search() for retrieval hints injected into prompts"

        # ── Relationships: code level — Executor ──────────────────────────────
        executorClient   -> executorAPI "POST /execute"
        executorAPI      -> executorSvc "execute(ExecuteRequest) → ExecutionResult"
        executorSvc      -> execArtifact "save execution_run(); save retrieval_hits()"
        executorSvc      -> luaRuntime  "subprocess luac (syntax check); luacheck (lint); lua5.5 run_tests.lua"
        execArtifact     -> sqlite      "INSERT execution_runs, retrieval_hits"
    }

    views {

        # ── System Context (L1) ───────────────────────────────────────────────
        systemContext skebot "L1_SystemContext" "C4 Level 1 — System Context" {
            include *
            autoLayout lr
        }

        # ── Container (L2) ────────────────────────────────────────────────────
        container skebot "L2_Containers" "C4 Level 2 — Containers" {
            include *
            autoLayout lr
        }

        # ── Component / Code (L3–L4) — Backend Orchestrator ──────────────────
        component backend "L3_Backend" "C4 Level 3/4 — Backend Orchestrator: all components and relationships" {
            include *
            autoLayout
        }

        # ── Component / Code (L3–L4) — Executor ──────────────────────────────
        component executor "L3_Executor" "C4 Level 3/4 — Executor Service: components and relationships" {
            include *
            autoLayout
        }

        styles {
            element "Person" {
                shape Person
                background #08427b
                color #ffffff
                fontSize 14
            }
            element "Software System" {
                background #1168bd
                color #ffffff
            }
            element "External" {
                background #6c757d
                color #ffffff
            }
            element "Container" {
                background #438dd5
                color #ffffff
            }
            element "Component" {
                background #85bbf0
                color #000000
            }
            element "Frontend" {
                background #e76f51
                color #ffffff
            }
            relationship "Relationship" {
                dashed false
                fontSize 11
            }
        }

        theme default
    }
}
