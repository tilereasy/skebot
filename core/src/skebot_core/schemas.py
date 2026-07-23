"""Shared Pydantic schemas for the agent pipeline."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Annotated, Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, NonNegativeInt, PositiveInt, field_validator, model_validator
from skebot_core.iteration_policy import budget_for_level_name


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


NonEmptyString = Annotated[str, Field(min_length=1)]
MEDIUM_COMPLEXITY_BUDGET = budget_for_level_name("medium")


TASK_ENVELOPE_EXAMPLE = {
    "task_id": "7348208d-a2ea-490d-9c35-f0fef55683e2",
    "session_id": "c7f75f84-b930-4f6b-b9fc-ebd13f2d0c8d",
    "created_at": "2026-04-11T12:00:00Z",
    "language": "ru",
    "mode": "lowcode_binding",
    "user_prompt": "Из полученного списка email получи последний",
    "context": {
        "existing_code": None,
        "runtime_payload": {
            "wf": {
                "vars": {
                    "emails": [
                        "user1@example.com",
                        "user2@example.com",
                        "user3@example.com",
                    ]
                }
            }
        },
        "files": [],
        "clarification_history": [],
    },
    "ui_settings": {
        "show_contract": True,
        "show_test_plan": True,
        "show_stage_summaries": True,
        "auto_execute_tests": True,
        "auto_repair": True,
        "enable_retrieval": True,
        "generate_md_explanation": False,
    },
}

CONTRACT_EXAMPLE = {
    "contract_id": "6dc57284-a519-4a81-b4d5-fca58c799aba",
    "task_id": "7348208d-a2ea-490d-9c35-f0fef55683e2",
    "version": 1,
    "goal": "Получить последний email из массива wf.vars.emails",
    "expected_behavior": [
        "Считать массив email из wf.vars.emails",
        "Вернуть последний элемент массива",
    ],
    "inputs": [
        {
            "name": "emails",
            "path": "wf.vars.emails",
            "source": "wf.vars",
            "type": "array<string>",
            "required": True,
        }
    ],
    "outputs": [
        {
            "name": "lastEmail",
            "format": "json_lua_binding",
            "value_type": "string",
        }
    ],
    "constraints": [
        "use_direct_data_access",
        "no_jsonpath",
        "wrap_lua_in_jsonstring",
        "prefer_minimal_solution",
        "respect_lowcode_runtime",
    ],
    "edge_cases": [
        "Пустой массив",
        "Поле emails отсутствует",
        "emails не является массивом",
    ],
    "acceptance_criteria": [
        "Ответ соответствует задаче пользователя",
        "Код синтаксически исполним в целевой среде",
        "Выход оформлен в нужном формате",
    ],
    "missing_information": [],
    "clarification_questions": [],
    "incomplete_task": False,
}

REVIEW_DECISION_EXAMPLE = {
    "review_id": "3539d4ef-64eb-4e80-b9ba-a3314f77b00d",
    "artifact_type": "contract",
    "artifact_version": 1,
    "decision": "approve",
    "reason_codes": [],
    "missing_requirements": [],
    "hallucinated_requirements": [],
    "weakened_requirements": [],
    "needs_user_clarification": False,
    "clarification_questions": [],
    "summary": "Контракт покрывает задачу и достаточен для кодогенерации и тест-плана",
}

COMPLEXITY_ESTIMATE_EXAMPLE = {
    "level": "medium",
    "score": 58,
    "max_total_iterations": MEDIUM_COMPLEXITY_BUDGET.max_total_iterations,
    "max_code_repairs": MEDIUM_COMPLEXITY_BUDGET.max_code_repairs,
    "max_contract_regenerations": MEDIUM_COMPLEXITY_BUDGET.max_contract_regenerations,
    "max_test_regenerations": MEDIUM_COMPLEXITY_BUDGET.max_test_regenerations,
    "notes": "Есть контекст исполнения и возможны edge cases по типам данных",
}

TEST_PLAN_EXAMPLE = {
    "test_plan_id": "0e973543-5b2a-4754-bae9-df316b02f7ef",
    "contract_id": "6dc57284-a519-4a81-b4d5-fca58c799aba",
    "version": 1,
    "coverage_summary": {
        "happy_path": True,
        "edge_cases": True,
        "negative_cases": False,
    },
    "cases": [
        {
            "case_id": "TP-001",
            "title": "Базовый happy path",
            "kind": "happy",
            "purpose": "Проверить, что возвращается последний email",
            "input_setup": {"wf": {"vars": {"emails": ["a@a.ru", "b@b.ru"]}}},
            "expected_observable": {"result": "b@b.ru"},
            "oracle_type": "exact_match",
            "priority": "high",
        },
        {
            "case_id": "TP-002",
            "title": "Пустой массив",
            "kind": "edge",
            "purpose": "Проверить поведение на пустом массиве",
            "input_setup": {"wf": {"vars": {"emails": []}}},
            "expected_observable": {"result": None},
            "oracle_type": "exact_match",
            "priority": "high",
        },
    ],
}

GENERATED_TEST_SUITE_EXAMPLE = {
    "test_suite_id": "799d9102-9900-4375-8489-f76dd8c123fb",
    "test_plan_id": "0e973543-5b2a-4754-bae9-df316b02f7ef",
    "version": 1,
    "runtime": "lua_lowcode_harness",
    "entrypoint": "run_tests.lua",
    "files": [
        {
            "path": "tests/case_tp001.lua",
            "kind": "test_case",
            "content": "-- lua test code",
        },
        {
            "path": "tests/helpers/runtime_mock.lua",
            "kind": "helper",
            "content": "-- runtime helpers",
        },
    ],
}

CODE_CANDIDATE_EXAMPLE = {
    "code_candidate_id": "8a73d1be-0be4-4ed7-a661-6382383fd95a",
    "contract_id": "6dc57284-a519-4a81-b4d5-fca58c799aba",
    "version": 1,
    "mode": "lowcode_binding",
    "interface_summary": {"output_binding_keys": ["lastEmail"]},
    "code": '{"lastEmail":"lua{return wf.vars.emails[#wf.vars.emails]}lua"}',
    "retrieval_refs": ["template:last-array-element"],
    "created_from": "contract",
    "no_repair_applied": False,
}

EXECUTION_RESULT_EXAMPLE = {
    "execution_id": "913f0f63-e15f-46e7-87d8-0c29a59e9340",
    "code_candidate_id": "8a73d1be-0be4-4ed7-a661-6382383fd95a",
    "test_suite_id": "799d9102-9900-4375-8489-f76dd8c123fb",
    "status": "failed",
    "tests_total": 6,
    "tests_passed": 4,
    "tests_failed": 2,
    "runtime_errors": [
        {
            "case_id": "TP-004",
            "message": "attempt to index a nil value",
            "stderr_excerpt": "...",
        }
    ],
    "failures": [
        {
            "case_id": "TP-005",
            "kind": "assertion_failure",
            "expected": '{"result":null}',
            "actual": '{"result":""}',
        }
    ],
    "stdout": "",
    "stderr": "",
    "duration_ms": 183,
}

REPAIR_BRIEF_EXAMPLE = {
    "repair_brief_id": "7d86d72d-780b-436b-b4c5-fe5e46f5e2f5",
    "version": 1,
    "contract_id": "6dc57284-a519-4a81-b4d5-fca58c799aba",
    "code_candidate_id": "8a73d1be-0be4-4ed7-a661-6382383fd95a",
    "execution_id": "913f0f63-e15f-46e7-87d8-0c29a59e9340",
    "suspected_root_cause": "code",
    "confidence": 0.83,
    "artifact_fingerprint": "code:json_lua_binding:lastEmail:return wf.vars.emails[#wf.vars.emails]",
    "failure_fingerprint": "attempt to index a nil value | result empty string instead of nil",
    "strategy_level": 1,
    "failure_kinds": ["runtime_error", "assertion_failure"],
    "affected_case_ids": ["TP-004", "TP-005"],
    "affected_output_keys": ["lastEmail"],
    "suspected_input_paths": ["wf.vars.emails"],
    "suggested_strategy": "guard_missing_input",
    "observed_failures": [
        "TP-004: nil access on missing field",
        "TP-005: empty string returned instead of nil",
    ],
    "fix_targets": [
        "Добавить проверку на отсутствие emails",
        "Корректно обработать пустой массив",
    ],
    "do_not_change": [
        "Не менять выходной ключ lastEmail",
        "Не менять формат json_lua_binding",
    ],
    "can_be_solved_without_user": True,
    "clarification_questions": [],
}

REGENERATION_BRIEF_EXAMPLE = {
    "regeneration_brief_id": "3f9f8fdf-4e57-43fe-8d6e-d4e5a5a4c2bc",
    "version": 1,
    "target_artifact_type": "contract",
    "target_artifact_version": 1,
    "source_stage": "contract_review",
    "trigger_review_id": "3539d4ef-64eb-4e80-b9ba-a3314f77b00d",
    "reason_codes": ["vague_input_name"],
    "missing_requirements": [],
    "hallucinated_requirements": [],
    "weakened_requirements": ["Input wf.vars.RESTbody.result использует туманное имя 'result'."],
    "clarification_questions": [],
    "artifact_fingerprint": "contract:wf.vars.RESTbody.result:result",
    "review_fingerprint": "contract:regenerate:vague_input_name",
    "strategy_level": 1,
    "required_changes": ["Заменить vague input.name на детерминированный alias, выведенный из точного path."],
    "do_not_repeat": ["Не использовать имена result/value/data для inputs и outputs, если есть точный runtime path."],
}

USER_SUGGESTIONS_DRAFT_EXAMPLE = {
    "summary": "Нужны дополнительные уточнения по желаемому результату.",
    "needs_user_input": True,
    "questions": [
        "Нужно ли сохранять исходную структуру объекта или вернуть только вычисленное значение?",
        "Как обрабатывать пустой вход: вернуть nil, пустой массив или не создавать поле?",
    ],
    "suggestions": [
        "Добавьте пример ожидаемого результата для happy path.",
        "Если есть важные edge cases, перечислите их явно в постановке.",
    ],
}

USER_SUGGESTIONS_ARTIFACT_EXAMPLE = {
    "suggestion_id": "1cc83f79-bb17-4a7b-b083-f2e8ef16e947",
    "version": 1,
    "current_stage": "user_clarification",
    "trigger_status": "waiting_user_clarification",
    "trigger_stop_reason": "waiting_user_clarification",
    "source": "llm",
    "summary": "Нужны дополнительные уточнения по желаемому результату.",
    "needs_user_input": True,
    "questions": [
        "Нужно ли сохранять исходную структуру объекта или вернуть только вычисленное значение?",
        "Как обрабатывать пустой вход: вернуть nil, пустой массив или не создавать поле?",
    ],
    "suggestions": [
        "Добавьте пример ожидаемого результата для happy path.",
        "Если есть важные edge cases, перечислите их явно в постановке.",
    ],
}

CLARIFICATION_REQUEST_EXAMPLE = {
    "clarification_id": "276b63d7-bcb0-4b6b-bb1e-5ab0c583a1df",
    "task_id": "7348208d-a2ea-490d-9c35-f0fef55683e2",
    "contract_version": 1,
    "source_stage": "contract_review",
    "asked_by": "reviewer",
    "asked_at": "2026-04-11T12:06:00Z",
    "questions": [
        "Что делать, если массив emails пустой: вернуть nil, пустую строку или не создавать поле?"
    ],
    "blocking": True,
}

CLARIFICATION_TURN_EXAMPLE = {
    "question": "В какой формат нужно конвертировать время: ISO 8601, unix timestamp или другой?",
    "asked_by": "reviewer",
    "asked_at": "2026-04-11T12:06:00Z",
    "answer": "Нужен ISO 8601.",
    "answered_by": "user",
    "answered_at": "2026-04-11T12:07:00Z",
    "contract_version": 1,
    "source_stage": "contract_review",
}

AGENT_EVENT_EXAMPLE = {
    "event_id": "32f9420d-b52b-4d3a-8428-57c6e3cf22fe",
    "job_id": "e74c4de9-b382-4c53-a735-7b9a6f814871",
    "timestamp": "2026-04-11T12:05:01Z",
    "stage": "test_review",
    "status": "in_progress",
    "summary": "Reviewer проверяет покрытие edge cases",
    "progress_percent": 42,
    "artifact_refs": ["test_plan:v1"],
}


def _ensure_timezone_aware(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("datetime value must include timezone information")
    return value


class SchemaModel(BaseModel):
    """Base model with strict shared validation defaults."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class TaskMode(StrEnum):
    PLAIN_LUA = "plain_lua"
    LOWCODE_BINDING = "lowcode_binding"


class ReviewArtifactType(StrEnum):
    CONTRACT = "contract"
    TEST_PLAN = "test_plan"


class ReviewDecisionType(StrEnum):
    APPROVE = "approve"
    REGENERATE = "regenerate"
    CLARIFY_USER = "clarify_user"
    ABORT = "abort"


class ComplexityLevel(StrEnum):
    SIMPLE = "simple"
    MEDIUM = "medium"
    HARD = "hard"


class TestCaseKind(StrEnum):
    HAPPY = "happy"
    EDGE = "edge"
    NEGATIVE = "negative"


class Priority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class GeneratedTestFileKind(StrEnum):
    TEST_CASE = "test_case"
    HELPER = "helper"
    FIXTURE = "fixture"


class CodeCandidateSource(StrEnum):
    CONTRACT = "contract"
    REPAIR_BRIEF = "repair_brief"


class ExecutionStatus(StrEnum):
    PASSED = "passed"
    FAILED = "failed"


class FailureKind(StrEnum):
    ASSERTION_FAILURE = "assertion_failure"
    RUNTIME_ERROR = "runtime_error"
    TIMEOUT = "timeout"


class RootCause(StrEnum):
    CODE = "code"
    CONTRACT = "contract"
    TASK = "task"
    TEST_PLAN = "test_plan"
    TEST_SUITE = "test_suite"
    EXECUTOR = "executor"


class WorkflowStage(StrEnum):
    TASK_INTAKE = "task_intake"
    CONTRACT_BUILD = "contract_build"
    CONTRACT_REVIEW = "contract_review"
    CODE_GENERATION = "code_generation"
    TEST_PLAN_GENERATION = "test_plan_generation"
    TEST_REVIEW = "test_review"
    TEST_GENERATION = "test_generation"
    EXECUTION = "execution"
    REPAIR_ANALYSIS = "repair_analysis"
    REPAIR_GENERATION = "repair_generation"
    USER_CLARIFICATION = "user_clarification"
    COMPLETED = "completed"


class AgentEventStatus(StrEnum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    WARNING = "warning"
    WAITING_USER = "waiting_user"
    WAITING_USER_CLARIFICATION = "waiting_user_clarification"
    ABORTED = "aborted"


class ClarificationStatus(StrEnum):
    PENDING = "pending"
    ANSWERED = "answered"


class TaskContextFile(SchemaModel):
    path: NonEmptyString
    content: NonEmptyString


class TaskContext(SchemaModel):
    existing_code: str | None = None
    runtime_payload: dict[str, Any] = Field(default_factory=lambda: {"wf": {"vars": {}}})
    files: list[TaskContextFile] = Field(default_factory=list)
    clarification_history: list[ClarificationTurn] = Field(default_factory=list)


class UISettings(SchemaModel):
    show_contract: bool
    show_test_plan: bool
    show_stage_summaries: bool
    auto_execute_tests: bool
    auto_repair: bool
    enable_retrieval: bool
    generate_md_explanation: bool
    fast_mode: bool = True


class TaskEnvelope(SchemaModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={"examples": [TASK_ENVELOPE_EXAMPLE]},
    )

    task_id: UUID = Field(default_factory=uuid4)
    session_id: UUID = Field(default_factory=uuid4)
    created_at: datetime = Field(default_factory=_utcnow)
    language: NonEmptyString = "ru"
    mode: TaskMode = TaskMode.LOWCODE_BINDING
    user_prompt: NonEmptyString
    context: TaskContext = Field(default_factory=TaskContext)
    ui_settings: UISettings = Field(
        default_factory=lambda: UISettings(
            show_contract=True,
            show_test_plan=True,
            show_stage_summaries=True,
            auto_execute_tests=True,
            auto_repair=True,
            enable_retrieval=True,
            generate_md_explanation=False,
            fast_mode=False,
        )
    )

    @model_validator(mode="before")
    @classmethod
    def ensure_context(cls, data: Any) -> Any:
        if isinstance(data, dict) and "context" not in data:
            data["context"] = {"runtime_payload": {"wf": {"vars": {}}}}
        elif isinstance(data, dict) and data.get("context") is None:
            data["context"] = {"runtime_payload": {"wf": {"vars": {}}}}
        return data

    @field_validator("created_at")
    @classmethod
    def validate_created_at(cls, value: datetime) -> datetime:
        return _ensure_timezone_aware(value)


class ContractInput(SchemaModel):
    name: NonEmptyString
    path: NonEmptyString
    source: NonEmptyString
    type: NonEmptyString
    required: bool
    sample_value: Any | None = None


class ContractOutput(SchemaModel):
    name: NonEmptyString
    format: NonEmptyString
    value_type: NonEmptyString


class Contract(SchemaModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={"examples": [CONTRACT_EXAMPLE]},
    )

    contract_id: UUID
    task_id: UUID
    version: PositiveInt
    goal: NonEmptyString
    expected_behavior: list[NonEmptyString] = Field(min_length=1)
    inputs: list[ContractInput] = Field(min_length=1)
    outputs: list[ContractOutput] = Field(min_length=1)
    constraints: list[NonEmptyString] = Field(default_factory=list)
    edge_cases: list[NonEmptyString] = Field(default_factory=list)
    acceptance_criteria: list[NonEmptyString] = Field(min_length=1)
    missing_information: list[NonEmptyString] = Field(default_factory=list)
    clarification_questions: list[NonEmptyString] = Field(default_factory=list)
    incomplete_task: bool = False

    @model_validator(mode="after")
    def validate_incomplete_task_state(self) -> Contract:
        has_gaps = bool(self.missing_information or self.clarification_questions)
        if self.incomplete_task and not has_gaps:
            raise ValueError(
                "incomplete_task requires missing_information or clarification_questions"
            )
        if has_gaps and not self.incomplete_task:
            raise ValueError(
                "missing_information and clarification_questions require incomplete_task=True"
            )
        return self


class ReviewDecision(SchemaModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={"examples": [REVIEW_DECISION_EXAMPLE]},
    )

    review_id: UUID
    artifact_type: ReviewArtifactType
    artifact_version: PositiveInt
    decision: ReviewDecisionType
    reason_codes: list[NonEmptyString] = Field(default_factory=list)
    missing_requirements: list[NonEmptyString] = Field(default_factory=list)
    hallucinated_requirements: list[NonEmptyString] = Field(default_factory=list)
    weakened_requirements: list[NonEmptyString] = Field(default_factory=list)
    needs_user_clarification: bool = False
    clarification_questions: list[NonEmptyString] = Field(default_factory=list)
    summary: NonEmptyString

    @model_validator(mode="after")
    def validate_decision_payload(self) -> ReviewDecision:
        has_questions = bool(self.clarification_questions)
        has_findings = bool(
            self.reason_codes
            or self.missing_requirements
            or self.hallucinated_requirements
            or self.weakened_requirements
        )

        if self.decision == ReviewDecisionType.APPROVE:
            if self.needs_user_clarification or has_questions or has_findings:
                raise ValueError("approve decision cannot carry findings or clarification state")
            return self

        if self.decision == ReviewDecisionType.CLARIFY_USER:
            if not self.needs_user_clarification or not has_questions:
                raise ValueError(
                    "clarify_user decision requires needs_user_clarification=True and questions"
                )
            return self

        if self.needs_user_clarification and not has_questions:
            raise ValueError("clarification questions are required when needs_user_clarification=True")
        if has_questions and not self.needs_user_clarification:
            raise ValueError(
                "clarification_questions require needs_user_clarification=True"
            )
        if not has_findings and not has_questions:
            raise ValueError("non-approve decisions must include findings or clarification questions")
        return self


class ComplexityEstimate(SchemaModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={"examples": [COMPLEXITY_ESTIMATE_EXAMPLE]},
    )

    level: ComplexityLevel
    score: int = Field(ge=0, le=100)
    max_total_iterations: PositiveInt
    max_code_repairs: NonNegativeInt
    max_contract_regenerations: NonNegativeInt
    max_test_regenerations: NonNegativeInt
    notes: NonEmptyString

    @model_validator(mode="after")
    def validate_iteration_budget(self) -> ComplexityEstimate:
        max_by_level = {
            ComplexityLevel.SIMPLE: budget_for_level_name("simple").max_total_iterations,
            ComplexityLevel.MEDIUM: budget_for_level_name("medium").max_total_iterations,
            ComplexityLevel.HARD: budget_for_level_name("hard").max_total_iterations,
        }
        allowed_limit = max_by_level[self.level]
        if self.max_total_iterations > allowed_limit:
            raise ValueError(
                f"max_total_iterations must be <= {allowed_limit} for level {self.level.value}"
            )
        return self


class CoverageSummary(SchemaModel):
    happy_path: bool
    edge_cases: bool
    negative_cases: bool


class TestPlanCase(SchemaModel):
    case_id: NonEmptyString
    title: NonEmptyString
    kind: TestCaseKind
    purpose: NonEmptyString
    input_setup: dict[str, Any]
    expected_observable: dict[str, Any]
    oracle_type: NonEmptyString
    priority: Priority


class TestPlan(SchemaModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={"examples": [TEST_PLAN_EXAMPLE]},
    )

    test_plan_id: UUID
    contract_id: UUID
    version: PositiveInt
    coverage_summary: CoverageSummary
    cases: list[TestPlanCase] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_case_coverage(self) -> TestPlan:
        case_ids = [case.case_id for case in self.cases]
        if len(case_ids) != len(set(case_ids)):
            raise ValueError("test cases must use unique case_id values")

        coverage_map = {
            TestCaseKind.HAPPY: self.coverage_summary.happy_path,
            TestCaseKind.EDGE: self.coverage_summary.edge_cases,
            TestCaseKind.NEGATIVE: self.coverage_summary.negative_cases,
        }
        actual_coverage = {kind: any(case.kind == kind for case in self.cases) for kind in coverage_map}
        if coverage_map != actual_coverage:
            raise ValueError(
                "coverage_summary must match the actual presence of happy, edge, and negative cases"
            )
        return self


class GeneratedTestFile(SchemaModel):
    path: NonEmptyString
    kind: GeneratedTestFileKind
    content: NonEmptyString


class GeneratedTestSuite(SchemaModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={"examples": [GENERATED_TEST_SUITE_EXAMPLE]},
    )

    test_suite_id: UUID
    test_plan_id: UUID
    version: PositiveInt = 1
    runtime: NonEmptyString
    entrypoint: NonEmptyString
    files: list[GeneratedTestFile] = Field(min_length=1)


class InterfaceSummary(SchemaModel):
    output_binding_keys: list[NonEmptyString] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_output_binding_keys(self) -> InterfaceSummary:
        if len(self.output_binding_keys) != len(set(self.output_binding_keys)):
            raise ValueError("output_binding_keys must be unique")
        return self


class CodeCandidate(SchemaModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={"examples": [CODE_CANDIDATE_EXAMPLE]},
    )

    code_candidate_id: UUID
    contract_id: UUID
    version: PositiveInt
    mode: TaskMode
    interface_summary: InterfaceSummary
    code: NonEmptyString
    retrieval_refs: list[NonEmptyString] = Field(default_factory=list)
    created_from: CodeCandidateSource
    no_repair_applied: bool = False


class RuntimeErrorEntry(SchemaModel):
    case_id: NonEmptyString
    message: NonEmptyString
    stderr_excerpt: str | None = None


class FailureEntry(SchemaModel):
    case_id: NonEmptyString
    kind: FailureKind
    expected: str | None = None
    actual: str | None = None


class ExecutionResult(SchemaModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={"examples": [EXECUTION_RESULT_EXAMPLE]},
    )

    execution_id: UUID
    code_candidate_id: UUID
    test_suite_id: UUID
    status: ExecutionStatus
    tests_total: NonNegativeInt
    tests_passed: NonNegativeInt
    tests_failed: NonNegativeInt
    runtime_errors: list[RuntimeErrorEntry] = Field(default_factory=list)
    failures: list[FailureEntry] = Field(default_factory=list)
    stdout: str = ""
    stderr: str = ""
    duration_ms: NonNegativeInt

    @model_validator(mode="after")
    def validate_execution_totals(self) -> ExecutionResult:
        if self.tests_passed + self.tests_failed != self.tests_total:
            raise ValueError("tests_total must equal tests_passed + tests_failed")
        if self.status == ExecutionStatus.PASSED:
            if self.tests_failed != 0 or self.runtime_errors or self.failures:
                raise ValueError("passed execution cannot contain failed tests or failure details")
            return self
        if self.tests_failed == 0:
            raise ValueError("failed execution must report at least one failed test")
        if not self.runtime_errors and not self.failures:
            raise ValueError("failed execution must contain runtime_errors or failures")
        return self


class RepairBrief(SchemaModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={"examples": [REPAIR_BRIEF_EXAMPLE]},
    )

    repair_brief_id: UUID
    version: PositiveInt = 1
    contract_id: UUID
    code_candidate_id: UUID
    execution_id: UUID
    suspected_root_cause: RootCause
    confidence: float = Field(ge=0.0, le=1.0)
    artifact_fingerprint: NonEmptyString
    failure_fingerprint: NonEmptyString
    strategy_level: PositiveInt = 1
    failure_kinds: list[NonEmptyString] = Field(min_length=1)
    affected_case_ids: list[NonEmptyString] = Field(default_factory=list)
    affected_output_keys: list[NonEmptyString] = Field(default_factory=list)
    suspected_input_paths: list[NonEmptyString] = Field(default_factory=list)
    suggested_strategy: NonEmptyString
    observed_failures: list[NonEmptyString] = Field(min_length=1)
    fix_targets: list[NonEmptyString] = Field(min_length=1)
    do_not_change: list[NonEmptyString] = Field(default_factory=list)
    can_be_solved_without_user: bool = True
    clarification_questions: list[NonEmptyString] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_clarification_state(self) -> RepairBrief:
        has_questions = bool(self.clarification_questions)
        if self.suspected_root_cause == RootCause.TASK and self.can_be_solved_without_user:
            raise ValueError("task root cause requires user clarification")
        if self.can_be_solved_without_user and has_questions:
            raise ValueError(
                "clarification_questions require can_be_solved_without_user=False"
            )
        if not self.can_be_solved_without_user and not has_questions:
            raise ValueError(
                "clarification_questions are required when user input is needed"
            )
        return self


class RegenerationBrief(SchemaModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={"examples": [REGENERATION_BRIEF_EXAMPLE]},
    )

    regeneration_brief_id: UUID
    version: PositiveInt = 1
    target_artifact_type: ReviewArtifactType
    target_artifact_version: PositiveInt
    source_stage: WorkflowStage
    trigger_review_id: UUID
    reason_codes: list[NonEmptyString] = Field(default_factory=list)
    missing_requirements: list[NonEmptyString] = Field(default_factory=list)
    hallucinated_requirements: list[NonEmptyString] = Field(default_factory=list)
    weakened_requirements: list[NonEmptyString] = Field(default_factory=list)
    clarification_questions: list[NonEmptyString] = Field(default_factory=list)
    artifact_fingerprint: NonEmptyString
    review_fingerprint: NonEmptyString
    strategy_level: PositiveInt = 1
    required_changes: list[NonEmptyString] = Field(default_factory=list)
    do_not_repeat: list[NonEmptyString] = Field(default_factory=list)
    prior_execution_failures: list[str] = Field(default_factory=list)


class UserSuggestionsDraft(SchemaModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={"examples": [USER_SUGGESTIONS_DRAFT_EXAMPLE]},
    )

    summary: NonEmptyString
    needs_user_input: bool = False
    questions: list[NonEmptyString] = Field(default_factory=list)
    suggestions: list[NonEmptyString] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_items(self) -> UserSuggestionsDraft:
        has_items = bool(self.questions or self.suggestions)
        if not has_items:
            raise ValueError("at least one question or suggestion is required")
        if self.needs_user_input and not self.questions:
            raise ValueError("needs_user_input=True requires at least one question")
        return self


class UserSuggestionsArtifact(SchemaModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={"examples": [USER_SUGGESTIONS_ARTIFACT_EXAMPLE]},
    )

    suggestion_id: UUID
    version: PositiveInt = 1
    current_stage: WorkflowStage
    trigger_status: AgentEventStatus
    trigger_stop_reason: NonEmptyString
    source: NonEmptyString
    summary: NonEmptyString
    needs_user_input: bool = False
    questions: list[NonEmptyString] = Field(default_factory=list)
    suggestions: list[NonEmptyString] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_items(self) -> UserSuggestionsArtifact:
        has_items = bool(self.questions or self.suggestions)
        if not has_items:
            raise ValueError("at least one question or suggestion is required")
        if self.needs_user_input and not self.questions:
            raise ValueError("needs_user_input=True requires at least one question")
        return self


class ClarificationRequest(SchemaModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={"examples": [CLARIFICATION_REQUEST_EXAMPLE]},
    )

    clarification_id: UUID
    task_id: UUID
    contract_version: PositiveInt
    source_stage: WorkflowStage
    asked_by: NonEmptyString
    asked_at: datetime
    questions: list[NonEmptyString] = Field(min_length=1)
    blocking: bool

    @field_validator("asked_at")
    @classmethod
    def validate_asked_at(cls, value: datetime) -> datetime:
        return _ensure_timezone_aware(value)


class ClarificationTurn(SchemaModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={"examples": [CLARIFICATION_TURN_EXAMPLE]},
    )

    question: NonEmptyString
    asked_by: NonEmptyString
    asked_at: datetime
    answer: str | None = None
    answered_by: NonEmptyString | None = None
    answered_at: datetime | None = None
    contract_version: PositiveInt
    source_stage: WorkflowStage

    @field_validator("asked_at")
    @classmethod
    def validate_turn_asked_at(cls, value: datetime) -> datetime:
        return _ensure_timezone_aware(value)

    @field_validator("answered_at")
    @classmethod
    def validate_turn_answered_at(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return _ensure_timezone_aware(value)

    @model_validator(mode="after")
    def validate_answer_state(self) -> ClarificationTurn:
        has_answer = self.answer is not None and self.answer.strip() != ""
        if has_answer and (self.answered_by is None or self.answered_at is None):
            raise ValueError("answered_by and answered_at are required when answer is present")
        if not has_answer and (self.answered_by is not None or self.answered_at is not None):
            raise ValueError("answer is required when answered_by or answered_at is present")
        return self


class AgentEvent(SchemaModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={"examples": [AGENT_EVENT_EXAMPLE]},
    )

    event_id: UUID
    job_id: UUID
    timestamp: datetime
    stage: WorkflowStage
    status: AgentEventStatus
    summary: NonEmptyString
    progress_percent: int = Field(ge=0, le=100)
    artifact_refs: list[NonEmptyString] = Field(default_factory=list)

    @field_validator("timestamp")
    @classmethod
    def validate_timestamp(cls, value: datetime) -> datetime:
        return _ensure_timezone_aware(value)

    @model_validator(mode="after")
    def validate_progress(self) -> AgentEvent:
        if self.status == AgentEventStatus.PENDING and self.progress_percent != 0:
            raise ValueError("pending events must use progress_percent=0")
        if self.status == AgentEventStatus.COMPLETED and self.progress_percent != 100:
            raise ValueError("completed events must use progress_percent=100")
        return self


ARTIFACT_EXAMPLES = {
    TaskEnvelope: TASK_ENVELOPE_EXAMPLE,
    Contract: CONTRACT_EXAMPLE,
    ReviewDecision: REVIEW_DECISION_EXAMPLE,
    ComplexityEstimate: COMPLEXITY_ESTIMATE_EXAMPLE,
    TestPlan: TEST_PLAN_EXAMPLE,
    GeneratedTestSuite: GENERATED_TEST_SUITE_EXAMPLE,
    CodeCandidate: CODE_CANDIDATE_EXAMPLE,
    ExecutionResult: EXECUTION_RESULT_EXAMPLE,
    RepairBrief: REPAIR_BRIEF_EXAMPLE,
    RegenerationBrief: REGENERATION_BRIEF_EXAMPLE,
    UserSuggestionsDraft: USER_SUGGESTIONS_DRAFT_EXAMPLE,
    UserSuggestionsArtifact: USER_SUGGESTIONS_ARTIFACT_EXAMPLE,
    ClarificationRequest: CLARIFICATION_REQUEST_EXAMPLE,
    ClarificationTurn: CLARIFICATION_TURN_EXAMPLE,
    AgentEvent: AGENT_EVENT_EXAMPLE,
}


__all__ = [
    "ARTIFACT_EXAMPLES",
    "AGENT_EVENT_EXAMPLE",
    "AgentEvent",
    "AgentEventStatus",
    "CLARIFICATION_REQUEST_EXAMPLE",
    "CLARIFICATION_TURN_EXAMPLE",
    "CODE_CANDIDATE_EXAMPLE",
    "COMPLEXITY_ESTIMATE_EXAMPLE",
    "CONTRACT_EXAMPLE",
    "CodeCandidate",
    "CodeCandidateSource",
    "ComplexityEstimate",
    "ComplexityLevel",
    "ClarificationRequest",
    "ClarificationStatus",
    "ClarificationTurn",
    "Contract",
    "ContractInput",
    "ContractOutput",
    "CoverageSummary",
    "EXECUTION_RESULT_EXAMPLE",
    "ExecutionResult",
    "ExecutionStatus",
    "FailureEntry",
    "FailureKind",
    "GENERATED_TEST_SUITE_EXAMPLE",
    "GeneratedTestFile",
    "GeneratedTestFileKind",
    "GeneratedTestSuite",
    "InterfaceSummary",
    "Priority",
    "REPAIR_BRIEF_EXAMPLE",
    "REGENERATION_BRIEF_EXAMPLE",
    "REVIEW_DECISION_EXAMPLE",
    "RegenerationBrief",
    "ReviewArtifactType",
    "ReviewDecision",
    "ReviewDecisionType",
    "RepairBrief",
    "RootCause",
    "RuntimeErrorEntry",
    "SchemaModel",
    "TASK_ENVELOPE_EXAMPLE",
    "TEST_PLAN_EXAMPLE",
    "TaskContext",
    "TaskContextFile",
    "TaskEnvelope",
    "TaskMode",
    "TestCaseKind",
    "TestPlan",
    "TestPlanCase",
    "USER_SUGGESTIONS_ARTIFACT_EXAMPLE",
    "USER_SUGGESTIONS_DRAFT_EXAMPLE",
    "UISettings",
    "UserSuggestionsArtifact",
    "UserSuggestionsDraft",
    "WorkflowStage",
]
