"""Lua code agents: planner, coder, fixer, reviewer."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field

from . import LLMClient
from .prompts import SYSTEM, PLAN, CODE, FIX, REVIEW

logger = logging.getLogger("skebot.lua_agents")


@dataclass
class AgentResult:
    success: bool
    output: str
    metadata: dict = field(default_factory=dict)


def _extract_code(text: str) -> str:
    m = re.search(r"```lua\s*\n(.*?)```", text, re.DOTALL)
    if m:
        return m.group(1).strip()
    m = re.search(r"```\s*\n(.*?)```", text, re.DOTALL)
    if m:
        return m.group(1).strip()
    return text.strip()


def _extract_json(text: str) -> dict | None:
    m = re.search(r"```json\s*\n(.*?)```", text, re.DOTALL)
    raw = m.group(1).strip() if m else text.strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", raw, re.DOTALL)
        if m:
            try:
                return json.loads(m.group(0))
            except json.JSONDecodeError:
                pass
    return None


class PlannerAgent:
    def __init__(self, llm: LLMClient):
        self.llm = llm

    def run(self, task: str) -> AgentResult:
        logger.info("[planner] %s", task[:80])
        resp = self.llm.generate(PLAN.format(task=task), system=SYSTEM)
        plan = _extract_json(resp)
        return AgentResult(
            success=True,
            output=resp,
            metadata={"plan": plan, "parsed": plan is not None},
        )


class CoderAgent:
    def __init__(self, llm: LLMClient, library=None):
        self.llm = llm
        self.library = library

    def run(self, plan: str, task: str = "") -> AgentResult:
        logger.info("[coder] generating...")
        snippets_section = ""
        snippets_used = []

        if self.library:
            hits = self.library.search(task or plan[:200], top_k=3)
            if hits:
                snippets_section = (
                    "Relevant snippets from the library:\n\n"
                    + self.library.format_for_prompt(hits)
                )
                snippets_used = [s.name for s in hits]

        prompt = CODE.format(plan=plan, snippets_section=snippets_section)
        resp = self.llm.generate(prompt, system=SYSTEM)
        code = _extract_code(resp)

        return AgentResult(
            success=bool(code),
            output=code,
            metadata={"snippets_used": snippets_used},
        )


class FixerAgent:
    def __init__(self, llm: LLMClient):
        self.llm = llm

    def run(self, code: str, errors: list[str]) -> AgentResult:
        logger.info("[fixer] fixing %d error(s)", len(errors))
        errors_text = "\n".join(f"- {e}" for e in errors)
        resp = self.llm.generate(FIX.format(code=code, errors=errors_text), system=SYSTEM)
        fixed = _extract_code(resp)
        changed = fixed != code and bool(fixed)
        return AgentResult(success=changed, output=fixed if changed else code, metadata={"changed": changed})


class ReviewerAgent:
    def __init__(self, llm: LLMClient):
        self.llm = llm

    def run(self, code: str) -> AgentResult:
        logger.info("[reviewer] reviewing...")
        resp = self.llm.generate(REVIEW.format(code=code), system=SYSTEM)
        review = _extract_json(resp)
        return AgentResult(
            success=True,
            output=resp,
            metadata={
                "parsed": review is not None,
                "score": (review or {}).get("score", 0),
                "issues": (review or {}).get("issues", []),
                "suggestions": (review or {}).get("suggestions", []),
            },
        )
