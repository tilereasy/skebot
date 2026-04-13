"""Pipeline: task → plan → code → validate → fix → review."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from lua_agents import LLMClient
from lua_agents.agents import PlannerAgent, CoderAgent, FixerAgent, ReviewerAgent
from lua_validator import LuaValidator, ValidationResult
from lua_library import SnippetLibrary

logger = logging.getLogger("skebot.lua_pipeline")

MAX_FIX_ATTEMPTS = 3


@dataclass
class PipelineResult:
    success: bool
    code: str = ""
    plan: dict | None = None
    validation: ValidationResult | None = None
    review: dict | None = None
    fix_attempts: int = 0
    errors: list[str] = field(default_factory=list)


class LuaPipeline:
    """Full generation pipeline. All LLM calls go to local Ollama."""

    def __init__(
        self,
        llm: LLMClient | None = None,
        library: SnippetLibrary | None = None,
        validator: LuaValidator | None = None,
    ):
        self.llm = llm or LLMClient()
        self.library = library or SnippetLibrary()
        self.validator = validator or LuaValidator()

        self.planner = PlannerAgent(self.llm)
        self.coder = CoderAgent(self.llm, self.library)
        self.fixer = FixerAgent(self.llm)
        self.reviewer = ReviewerAgent(self.llm)

    def run(
        self,
        task: str,
        skip_review: bool = False,
        max_fixes: int = MAX_FIX_ATTEMPTS,
    ) -> PipelineResult:
        result = PipelineResult(success=False)

        # 1. Plan
        logger.info("Task: %s", task)
        plan_result = self.planner.run(task)
        result.plan = plan_result.metadata.get("plan")

        # 2. Generate code
        code_result = self.coder.run(plan=plan_result.output, task=task)
        if not code_result.success or not code_result.output:
            result.errors.append("Code generation failed")
            return result

        code = code_result.output

        # 3. Validate + fix loop
        for attempt in range(max_fixes + 1):
            validation = self.validator.validate(code)
            result.validation = validation

            if validation.valid:
                logger.info("Validation passed (attempt %d)", attempt)
                break

            if attempt == max_fixes:
                result.errors.extend(validation.errors)
                break

            fix_result = self.fixer.run(code, validation.errors)
            result.fix_attempts += 1

            if fix_result.metadata.get("changed"):
                code = fix_result.output
            else:
                result.errors.extend(validation.errors)
                break

        result.code = code

        # 4. Review
        if not skip_review and result.validation and result.validation.valid:
            rev = self.reviewer.run(code)
            if rev.metadata.get("parsed"):
                result.review = {
                    "score": rev.metadata.get("score", 0),
                    "issues": rev.metadata.get("issues", []),
                    "suggestions": rev.metadata.get("suggestions", []),
                }

        result.success = result.validation is not None and result.validation.valid
        return result
