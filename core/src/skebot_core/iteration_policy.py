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
        max_total_iterations=90,
        max_code_repairs=30,
        max_contract_regenerations=30,
        max_test_regenerations=30,
    ),
    "medium": IterationBudget(
        max_total_iterations=150,
        max_code_repairs=60,
        max_contract_regenerations=45,
        max_test_regenerations=45,
    ),
    "hard": IterationBudget(
        max_total_iterations=210,
        max_code_repairs=75,
        max_contract_regenerations=60,
        max_test_regenerations=60,
    ),
}

ORCHESTRATOR_MAX_STAGE_STEPS: Final[int] = 1920


def budget_for_level_name(level_name: str) -> IterationBudget:
    try:
        return ITERATION_BUDGETS_BY_LEVEL[level_name]
    except KeyError as exc:
        raise ValueError(f"Unsupported complexity level: {level_name}") from exc
