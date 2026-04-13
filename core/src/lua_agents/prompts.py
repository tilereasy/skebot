"""Prompt templates for Lua agents."""

SYSTEM = (
    "You are an expert Lua programmer. You write clean, efficient Lua 5.1+ code. "
    "Use `local` for all variables. Handle nil defensively. "
    "Add brief comments for complex logic. Return values explicitly."
)

PLAN = """Analyze the task and create a plan for writing Lua code.

Task: {task}

Respond ONLY in JSON:
{{
    "summary": "what the code should do",
    "steps": ["step1", "step2"],
    "inputs": ["expected inputs"],
    "outputs": ["expected outputs"],
    "edge_cases": ["edge cases"],
    "complexity": "simple|medium|complex"
}}
"""

CODE = """Write Lua code based on this plan.

Plan:
{plan}

{snippets_section}

Requirements:
- Complete, runnable Lua code
- Error handling for edge cases
- Use local variables
- Return the result

Respond with ONLY the Lua code, no explanations.
"""

FIX = """Fix the errors in this Lua code.

Code:
```lua
{code}
```

Errors:
{errors}

Respond with ONLY the fixed Lua code.
"""

REVIEW = """Review this Lua code. Rate 1-10 and suggest improvements.

```lua
{code}
```

Respond in JSON:
{{
    "score": 8,
    "issues": ["issue1"],
    "suggestions": ["suggestion1"]
}}
"""
