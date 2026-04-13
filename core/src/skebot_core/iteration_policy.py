"""Central iteration-budget configuration for the pipeline."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True, slots=True)
class IterationBudget:
    max_total_iterations: int
    max_code_repairs: int
    max_contract_regenerations: int
    max_test_regenerations: int


DEFAULT_COMPLEXITY_LEVEL_NAME: Final[str] = "simple"

ITERATION_BUDGETS_BY_LEVEL: Final[dict[str, IterationBudget]] = {
    "simple": IterationBudget(
        max_total_iterations=12,
        max_code_repairs=4,
        max_contract_regenerations=3,
        max_test_regenerations=3,
    ),
    "medium": IterationBudget(
        max_total_iterations=20,
        max_code_repairs=7,
        max_contract_regenerations=5,
        max_test_regenerations=5,
    ),
    "hard": IterationBudget(
        max_total_iterations=28,
        max_code_repairs=10,
        max_contract_regenerations=7,
        max_test_regenerations=7,
    ),
}

ORCHESTRATOR_MAX_STAGE_STEPS: Final[int] = 240


def budget_for_level_name(level_name: str) -> IterationBudget:
    try:
        return ITERATION_BUDGETS_BY_LEVEL[level_name]
    except KeyError as exc:
        raise ValueError(f"Unsupported complexity level: {level_name}") from exc
