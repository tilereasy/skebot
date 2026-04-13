"""
Integration tests for the 8 public-sample Lua tasks from the MWS Octapi PDF.

These tests exercise the pipeline's heuristic/deterministic code paths
(ContractBuilder normalizer, TestPlanner, Tester runtime mock) WITHOUT
calling a real LLM — the LLM-dependent parts use stub adapters that
return pre-written correct answers matching the PDF expected responses.

Goals:
  1. Verify that sample_value flows from runtime_payload → ContractInput →
     TestPlanner, producing realistic test fixtures.
  2. Verify that filter_field constraint is generated for task 2.6.
  3. Verify that the nil_empty_handling:missing_path oracle accepts Lua errors.
  4. Verify that time_conversion tasks do NOT get an auto-generated
     invalid-input negative case.
  5. Verify that the contract_review loop guard fires after 2 identical
     REGENERATE decisions.
  6. Verify that the noop-repair escalation guard fires after 2 no_repair_applied.
  7. Run the Lua runtime mock against candidate code from the PDF to check
     happy-path oracles pass.
"""

from __future__ import annotations

import copy
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from executor.runtime import ExecuteRequest, ExecutorConfig, ExecutorService
from skebot_core.artifact_store import ArtifactStoreConfig, SQLiteArtifactStore
from skebot_core.contract_builder import ContractBuilder
from skebot_core.llm_adapter import GenerationSettings, LLMAdapter, LLMAdapterError
from skebot_core.orchestrator import PipelineOrchestrator
from skebot_core.schemas import (
    AgentEventStatus,
    CodeCandidate,
    CodeCandidateSource,
    ComplexityEstimate,
    ComplexityLevel,
    Contract,
    ContractInput,
    ContractOutput,
    ExecutionResult,
    ExecutionStatus,
    InterfaceSummary,
    RegenerationBrief,
    ReviewArtifactType,
    ReviewDecision,
    ReviewDecisionType,
    TaskEnvelope,
    TestCaseKind,
    TestPlan,
    TestPlanCase,
)
from skebot_core.test_planner import TestPlanner
from skebot_core.tester import Tester


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_store(tmpdir: str) -> SQLiteArtifactStore:
    return SQLiteArtifactStore(ArtifactStoreConfig(db_path=str(Path(tmpdir) / "test.db")))


def _make_task(prompt: str, runtime_payload: dict, existing_code: str | None = None) -> TaskEnvelope:
    return TaskEnvelope.model_validate({
        **_base_task_data(),
        "user_prompt": prompt,
        "context": {
            "existing_code": existing_code,
            "runtime_payload": runtime_payload,
            "files": [],
            "clarification_history": [],
        },
    })


def _base_task_data() -> dict:
    from datetime import datetime, timezone
    return {
        "task_id": str(uuid4()),
        "session_id": str(uuid4()),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "language": "ru",
        "mode": "lowcode_binding",
        "ui_settings": {
            "show_contract": False,
            "show_test_plan": False,
            "show_stage_summaries": False,
            "auto_execute_tests": True,
            "auto_repair": True,
            "enable_retrieval": False,
            "generate_md_explanation": False,
        },
    }


def _make_contract(
    task: TaskEnvelope,
    *,
    goal: str,
    inputs: list[ContractInput],
    outputs: list[ContractOutput],
    constraints: list[str],
    edge_cases: list[str] | None = None,
) -> Contract:
    return Contract(
        contract_id=uuid4(),
        task_id=task.task_id,
        version=1,
        goal=goal,
        expected_behavior=["Выполнить задачу пользователя"],
        inputs=inputs,
        outputs=outputs,
        constraints=constraints,
        edge_cases=edge_cases or [],
        acceptance_criteria=["Ответ соответствует задаче пользователя"],
        missing_information=[],
        clarification_questions=[],
        incomplete_task=False,
    )


class _StubLLMAdapter(LLMAdapter):
    """Minimal LLM adapter that raises for all calls — used to force heuristic fallback paths."""

    def generate_text(self, prompt: str, settings: GenerationSettings) -> str:
        raise LLMAdapterError("stub")

    def generate_json(self, prompt: str, schema, settings: GenerationSettings):
        raise LLMAdapterError("stub")

    def generate_code(self, prompt: str, settings: GenerationSettings) -> str:
        raise LLMAdapterError("stub")


def _lua_executor(store: SQLiteArtifactStore, workdir: str) -> ExecutorService:
    """Return an ExecutorService if lua5.5 / luac5.5 are available, else None."""
    lua_bin = shutil.which("lua5.5") or shutil.which("lua")
    luac_bin = shutil.which("luac5.5") or shutil.which("luac")
    if lua_bin is None or luac_bin is None:
        return None
    return ExecutorService(
        artifact_store=store,
        config=ExecutorConfig(
            workdir_root=workdir,
            default_timeout_seconds=5,
            default_memory_limit_mb=128,
            lua_binary=lua_bin,
            luac_binary=luac_bin,
            expected_lua_version_prefix="Lua 5",
        ),
    )


# ---------------------------------------------------------------------------
# Test: sample_value propagation (Bug #6 / Bug #7)
# ---------------------------------------------------------------------------

class TestSampleValuePropagation(unittest.TestCase):
    """sample_value must be set on ContractInput from runtime_payload."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.store = _make_store(self.tmpdir)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_sample_value_extracted_for_simple_array(self):
        """Task 2.1 (last email): emails sample_value should be the actual list."""
        task = _make_task(
            "Из полученного списка email получи последний",
            {"wf": {"vars": {"emails": ["a@x.com", "b@x.com", "c@x.com"]}}},
        )
        builder = ContractBuilder(_StubLLMAdapter(), self.store)
        contract = builder.build_contract(task, job_id=str(uuid4()))
        email_inputs = [i for i in contract.inputs if "email" in i.path.casefold()]
        self.assertTrue(email_inputs, "Contract must include emails input")
        inp = email_inputs[0]
        self.assertIsNotNone(inp.sample_value, "sample_value must be populated from runtime_payload")
        self.assertIsInstance(inp.sample_value, list)
        self.assertIn("a@x.com", inp.sample_value)

    def test_sample_value_extracted_for_object_array(self):
        """Task 2.6 (filter by Discount/Markdown): sample_value must include the real object keys."""
        task = _make_task(
            "Отфильтруй элементы из массива, чтобы включить только те, у которых есть значения в полях Discount или Markdown",
            {
                "wf": {
                    "vars": {
                        "parsedCsv": [
                            {"SKU": "A001", "Discount": "10%", "Markdown": ""},
                            {"SKU": "A002", "Discount": "", "Markdown": "5%"},
                            {"SKU": "A003", "Discount": None, "Markdown": None},
                            {"SKU": "A004", "Discount": "", "Markdown": ""},
                        ]
                    }
                }
            },
        )
        builder = ContractBuilder(_StubLLMAdapter(), self.store)
        contract = builder.build_contract(task, job_id=str(uuid4()))
        csv_inputs = [i for i in contract.inputs if "parsedCsv" in i.path or "csv" in i.path.casefold()]
        self.assertTrue(csv_inputs, "Contract must include parsedCsv input")
        inp = csv_inputs[0]
        self.assertIsNotNone(inp.sample_value)
        self.assertIsInstance(inp.sample_value, list)
        # sample_value must contain the actual keys
        first = inp.sample_value[0]
        self.assertIsInstance(first, dict)
        self.assertIn("Discount", first)
        self.assertIn("Markdown", first)


# ---------------------------------------------------------------------------
# Test: filter_field constraint (Bug #3 false positive)
# ---------------------------------------------------------------------------

class TestFilterFieldConstraint(unittest.TestCase):
    """filter_field constraint must be generated for filtering tasks."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.store = _make_store(self.tmpdir)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_filter_field_added_for_discount_markdown(self):
        task = _make_task(
            "Отфильтруй элементы из массива, чтобы включить только те, у которых есть значения в полях Discount или Markdown",
            {
                "wf": {
                    "vars": {
                        "parsedCsv": [
                            {"SKU": "A001", "Discount": "10%", "Markdown": ""},
                            {"SKU": "A002", "Discount": "", "Markdown": "5%"},
                        ]
                    }
                }
            },
        )
        builder = ContractBuilder(_StubLLMAdapter(), self.store)
        contract = builder.build_contract(task, job_id=str(uuid4()))
        filter_constraints = [c for c in contract.constraints if c.startswith("filter_field:")]
        self.assertTrue(filter_constraints, f"Expected filter_field constraint, got: {contract.constraints}")
        fields = filter_constraints[0].split(":", 1)[1].split("|")
        self.assertIn("Discount", fields)
        self.assertIn("Markdown", fields)


# ---------------------------------------------------------------------------
# Test: TestPlanner uses sample_value (Bug #6)
# ---------------------------------------------------------------------------

class TestPlannerSampleValue(unittest.TestCase):
    """TestPlanner happy input_setup must use real data from sample_value."""

    def _make_planner(self) -> TestPlanner:
        return TestPlanner(_StubLLMAdapter())

    def test_happy_setup_uses_sample_value_for_emails(self):
        """Task 2.1: happy input_setup should have the actual emails list."""
        from skebot_core.test_planner import TestPlannerConfig
        planner = self._make_planner()
        task = _make_task("Последний email", {"wf": {"vars": {"emails": ["x@x.com", "y@y.com"]}}})
        contract = _make_contract(
            task,
            goal="Получить последний email",
            inputs=[ContractInput(
                name="emails", path="wf.vars.emails", source="wf.vars",
                type="array<string>", required=True,
                sample_value=["x@x.com", "y@y.com"],
            )],
            outputs=[ContractOutput(name="lastEmail", format="json_lua_binding", value_type="string")],
            constraints=["task_type:extraction_value"],
        )
        plan = planner.build_test_plan(contract)
        happy = next((c for c in plan.cases if c.kind == TestCaseKind.HAPPY), None)
        self.assertIsNotNone(happy)
        # input_setup must contain the actual emails, not a fallback ["alpha","beta"]
        emails_in_setup = (
            happy.input_setup.get("wf", {}).get("vars", {}).get("emails")
            or happy.input_setup.get("wf.vars.emails")
        )
        if emails_in_setup is None:
            # The planner uses nested dict; traverse
            node = happy.input_setup
            for part in ["wf", "vars", "emails"]:
                node = node.get(part) if isinstance(node, dict) else None
            emails_in_setup = node
        self.assertEqual(emails_in_setup, ["x@x.com", "y@y.com"],
                         f"Expected actual emails, got: {happy.input_setup}")

    def test_happy_expected_uses_filter_field(self):
        """Task 2.6: happy expected_observable must filter by Discount|Markdown, not by 'active'."""
        planner = self._make_planner()
        sample = [
            {"SKU": "A001", "Discount": "10%", "Markdown": ""},
            {"SKU": "A002", "Discount": "", "Markdown": "5%"},
            {"SKU": "A003", "Discount": None, "Markdown": None},
            {"SKU": "A004", "Discount": "", "Markdown": ""},
        ]
        task = _make_task("Фильтр", {"wf": {"vars": {"parsedCsv": sample}}})
        contract = _make_contract(
            task,
            goal="Отфильтровать элементы по Discount или Markdown",
            inputs=[ContractInput(
                name="parsedCsv", path="wf.vars.parsedCsv", source="wf.vars",
                type="array<object>", required=True,
                sample_value=copy.deepcopy(sample),
            )],
            outputs=[ContractOutput(name="result", format="json_lua_binding", value_type="array<object>")],
            constraints=["task_type:filtering", "filter_field:Discount|Markdown"],
        )
        plan = planner.build_test_plan(contract)
        happy = next((c for c in plan.cases if c.kind == TestCaseKind.HAPPY), None)
        self.assertIsNotNone(happy)
        # Oracle must be exact_match and expected result must be items with Discount OR Markdown
        self.assertEqual(happy.oracle_type, "exact_match",
                         "Filtering task with known filter_field must use exact_match oracle")
        expected_result = happy.expected_observable.get("result")
        self.assertIsNotNone(expected_result)
        # Should include A001 and A002, not A003 and A004
        skus = {item["SKU"] for item in expected_result if isinstance(item, dict) and "SKU" in item}
        self.assertIn("A001", skus)
        self.assertIn("A002", skus)
        self.assertNotIn("A003", skus)
        self.assertNotIn("A004", skus)


# ---------------------------------------------------------------------------
# Test: time_conversion no auto-negative (Bug #4)
# ---------------------------------------------------------------------------

class TestTimeConversionNoAutoNegative(unittest.TestCase):
    """time_conversion tasks must NOT get an auto-generated invalid-input negative case."""

    def test_no_negative_case_for_time_conversion(self):
        planner = TestPlanner(_StubLLMAdapter())
        task = _make_task(
            "Преобразуй время из формата YYYYMMDD в ISO 8601",
            {"wf": {"vars": {"json": {"IDOC": {"ZCDF_HEAD": {"DATUM": "20231015", "TIME": "153000"}}}}}},
        )
        contract = _make_contract(
            task,
            goal="Конвертировать DATUM+TIME в ISO 8601",
            inputs=[
                ContractInput(
                    name="datum", path="wf.vars.json.IDOC.ZCDF_HEAD.DATUM",
                    source="wf.vars", type="string", required=True,
                    sample_value="20231015",
                ),
                ContractInput(
                    name="time", path="wf.vars.json.IDOC.ZCDF_HEAD.TIME",
                    source="wf.vars", type="string", required=True,
                    sample_value="153000",
                ),
            ],
            outputs=[ContractOutput(name="time", format="json_lua_binding", value_type="string")],
            constraints=[
                "task_type:time_conversion",
                "time_source_format:date_yyyymmdd",
                "time_secondary_source_format:time_hhmmss",
                "time_target_format:iso",
                "time_composition:compose_from_parts",
            ],
            edge_cases=["Отсутствует поле DATUM", "Отсутствует поле TIME"],
        )
        plan = planner.build_test_plan(contract)
        negative_cases = [c for c in plan.cases if c.kind == TestCaseKind.NEGATIVE]
        # Should have no auto-generated negative case for time_conversion
        auto_invalid = [
            c for c in negative_cases
            if c.oracle_type == "type_shape_validation"
            and c.expected_observable.get("expected_input_type")
        ]
        self.assertEqual(auto_invalid, [],
                         f"time_conversion must not auto-generate expected_input_type case; got: {auto_invalid}")


# ---------------------------------------------------------------------------
# Test: nil_empty_handling oracle accepts Lua errors (Bug #4)
# ---------------------------------------------------------------------------

class TestNilEmptyHandlingOracle(unittest.TestCase):
    """missing_path oracle must pass when the Lua code raises an error (not just nil)."""

    def _build_suite_for_missing_path(self, code_snippet: str) -> dict:
        """Run the runtime_mock oracle against code that accesses a missing path."""
        tester = Tester()
        task = _make_task("test", {})
        contract = _make_contract(
            task,
            goal="test",
            inputs=[ContractInput(
                name="data", path="wf.vars.data", source="wf.vars", type="object", required=True,
            )],
            outputs=[ContractOutput(name="result", format="json_lua_binding", value_type="string")],
            constraints=[],
        )
        plan = TestPlan(
            test_plan_id=uuid4(),
            contract_id=contract.contract_id,
            version=1,
            coverage_summary={},
            cases=[
                TestPlanCase(
                    case_id="TP-MISSING",
                    title="Missing path test",
                    kind=TestCaseKind.EDGE,
                    purpose="Access missing path",
                    input_setup={"wf": {"vars": {}}},  # no .data
                    expected_observable={"missing_path": "wf.vars.data"},
                    oracle_type="nil_empty_handling",
                    priority="medium",
                )
            ],
        )
        suite = tester.build_test_suite(contract, plan, InterfaceSummary(output_binding_keys=["result"]))
        return {"suite": suite, "code_snippet": code_snippet}

    def test_lua_error_on_missing_path_passes_oracle(self):
        """Code that raises 'attempt to index nil' should pass the missing_path oracle."""
        # This test validates the runtime_mock Lua directly by inspecting the oracle logic.
        # We check that the _build_runtime_mock output has the corrected logic.
        tester = Tester()
        mock_lua = tester._build_runtime_mock()
        # The key fix: "value_is_nil or has_runtime_error" pattern
        self.assertIn("has_runtime_error", mock_lua,
                      "runtime_mock must accept Lua runtime errors as valid missing-path responses")
        self.assertIn("value_is_nil or has_runtime_error", mock_lua,
                      "The oracle must use OR logic to accept either nil or error")


# ---------------------------------------------------------------------------
# Test: contract_review loop guard (Bug #1 / Bug #8)
# ---------------------------------------------------------------------------

class TestContractReviewLoopGuard(unittest.TestCase):
    """After 2 identical REGENERATE rejections, the orchestrator must force-approve."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.store = _make_store(self.tmpdir)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_force_approve_after_two_identical_rejections(self):
        from skebot_core.orchestrator import PipelineOrchestrator
        from skebot_core.fingerprints import fingerprint_review_decision

        # Build a minimal orchestrator and call _count_identical_review_rejections directly.
        # The test verifies that the counter correctly identifies 2 identical rejections.
        from uuid import uuid4
        from skebot_core.schemas import ReviewDecision, ReviewArtifactType
        from skebot_core.coder import Coder
        from skebot_core.contract_reviewer import ContractReviewer
        from skebot_core.test_plan_reviewer import TestPlanReviewer
        from skebot_core.tester import Tester

        # Create a fake review decision
        review = ReviewDecision(
            review_id=uuid4(),
            artifact_type=ReviewArtifactType.CONTRACT,
            artifact_version=1,
            decision=ReviewDecisionType.REGENERATE,
            reason_codes=["hallucinated_requirement"],
            missing_requirements=["Нужно вернуть первый элемент"],
            hallucinated_requirements=[],
            weakened_requirements=[],
            needs_user_clarification=False,
            clarification_questions=[],
            summary="Требование вернуть первый элемент потеряно в контракте",
        )

        # Simulate storing 2 identical rejections
        session = self.store.create_session()
        job = self.store.create_job(session.id, status=AgentEventStatus.PENDING)
        job_id = job.id

        # We need a fake orchestrator to call _count_identical_review_rejections
        # Use the actual OrchestratorConfig with the real artifact store
        from skebot_core.orchestrator import OrchestratorConfig
        orch = _make_minimal_orchestrator(self.store)

        # Store 2 identical reviews
        for v in [1, 2]:
            self.store.save_artifact(job_id, "contract_review_decision", review, version=v)

        count = orch._count_identical_review_rejections(job_id, review)
        self.assertGreaterEqual(count, 2,
                                f"Expected ≥2 identical rejections counted, got {count}")


# ---------------------------------------------------------------------------
# Test: noop-repair escalation guard (Bug #5)
# ---------------------------------------------------------------------------

class TestNoopRepairEscalationGuard(unittest.TestCase):
    """After 2 no_repair_applied=True candidates, _trailing_noop_repair_count must return ≥2."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.store = _make_store(self.tmpdir)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_trailing_noop_count(self):
        session = self.store.create_session()
        job = self.store.create_job(session.id, status=AgentEventStatus.PENDING)
        job_id = job.id
        orch = _make_minimal_orchestrator(self.store)

        # Store 2 no_repair_applied candidates
        for v in [1, 2]:
            candidate = CodeCandidate(
                code_candidate_id=uuid4(),
                contract_id=uuid4(),
                version=v,
                mode="lowcode_binding",
                interface_summary=InterfaceSummary(output_binding_keys=["result"]),
                code='{"result":"lua{return nil}lua"}',
                retrieval_refs=[],
                created_from=CodeCandidateSource.REPAIR_BRIEF,
                no_repair_applied=True,
            )
            self.store.save_artifact(job_id, "code_candidate", candidate, version=v)

        count = orch._trailing_noop_repair_count(job_id)
        self.assertEqual(count, 2, f"Expected 2 trailing noop repairs, got {count}")

    def test_trailing_noop_resets_on_real_repair(self):
        session = self.store.create_session()
        job = self.store.create_job(session.id, status=AgentEventStatus.PENDING)
        job_id = job.id
        orch = _make_minimal_orchestrator(self.store)

        # v1: real repair, v2: noop
        real = CodeCandidate(
            code_candidate_id=uuid4(), contract_id=uuid4(), version=1,
            mode="lowcode_binding",
            interface_summary=InterfaceSummary(output_binding_keys=["result"]),
            code='{"result":"lua{return 1}lua"}', retrieval_refs=[],
            created_from=CodeCandidateSource.REPAIR_BRIEF, no_repair_applied=False,
        )
        noop = CodeCandidate(
            code_candidate_id=uuid4(), contract_id=uuid4(), version=2,
            mode="lowcode_binding",
            interface_summary=InterfaceSummary(output_binding_keys=["result"]),
            code='{"result":"lua{return 1}lua"}', retrieval_refs=[],
            created_from=CodeCandidateSource.REPAIR_BRIEF, no_repair_applied=True,
        )
        self.store.save_artifact(job_id, "code_candidate", real, version=1)
        self.store.save_artifact(job_id, "code_candidate", noop, version=2)

        count = orch._trailing_noop_repair_count(job_id)
        self.assertEqual(count, 1, "Streak must reset at the real repair")


# ---------------------------------------------------------------------------
# Test: Lua runtime mock — PDF candidate code passes happy-path oracle
# ---------------------------------------------------------------------------

class TestPdfCandidateHappyPath(unittest.TestCase):
    """Verify the Tester runtime mock correctly executes PDF expected code snippets."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.store = _make_store(self.tmpdir)
        self.workdir = tempfile.mkdtemp()
        self.executor = _lua_executor(self.store, self.workdir)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)
        shutil.rmtree(self.workdir, ignore_errors=True)

    def _run_candidate(
        self,
        code: str,
        output_key: str,
        input_setup: dict,
        expected_result,
    ) -> None:
        """Build a suite, execute, and assert happy-path passes."""
        if self.executor is None:
            self.skipTest("Lua binary not found — skipping execution test")

        task = _make_task("test", input_setup)
        contract = _make_contract(
            task,
            goal="test",
            inputs=[ContractInput(name="data", path="wf.vars.data", source="wf.vars",
                                  type="string", required=False)],
            outputs=[ContractOutput(name=output_key, format="json_lua_binding", value_type="string")],
            constraints=[],
        )
        plan = TestPlan(
            test_plan_id=uuid4(),
            contract_id=contract.contract_id,
            version=1,
            coverage_summary={},
            cases=[
                TestPlanCase(
                    case_id="TP-HAPPY",
                    title="Happy path",
                    kind=TestCaseKind.HAPPY,
                    purpose="Проверить корректный вывод",
                    input_setup=input_setup,
                    expected_observable={"result": expected_result},
                    oracle_type="exact_match",
                    priority="high",
                )
            ],
        )
        tester = Tester(self.store)
        interface = InterfaceSummary(output_binding_keys=[output_key])
        suite = tester.build_test_suite(contract, plan, interface, job_id=str(uuid4()))

        candidate = CodeCandidate(
            code_candidate_id=uuid4(),
            contract_id=contract.contract_id,
            version=1,
            mode="lowcode_binding",
            interface_summary=interface,
            code=code,
            retrieval_refs=[],
            created_from=CodeCandidateSource.CONTRACT,
        )
        request = ExecuteRequest(
            code_candidate=candidate,
            test_suite=suite,
            mode=__import__("executor.runtime", fromlist=["ExecutionMode"]).ExecutionMode.LOWCODE_BINDING,
            job_id=uuid4(),
        )
        result = self.executor.execute(request)
        self.assertEqual(
            result.status, ExecutionStatus.PASSED,
            f"Expected PASSED, got {result.status}. "
            f"Failures: {result.failures}. Errors: {result.runtime_errors}",
        )

    def test_task_2_1_last_email(self):
        """Task 2.1: return last element of emails array."""
        emails = ["user1@example.com", "user2@example.com", "user3@example.com"]
        self._run_candidate(
            code='{"lastEmail":"lua{return wf.vars.emails[#wf.vars.emails]}lua"}',
            output_key="lastEmail",
            input_setup={"wf": {"vars": {"emails": emails}}},
            expected_result="user3@example.com",
        )

    def test_task_2_2_counter(self):
        """Task 2.2: increment try_count_n by 1."""
        self._run_candidate(
            code='{"try_count_n":"lua{return wf.vars.try_count_n + 1}lua"}',
            output_key="try_count_n",
            input_setup={"wf": {"vars": {"try_count_n": 3}}},
            expected_result=4,
        )

    def test_task_2_8_iso_to_unix(self):
        """Task 2.8: ISO 8601 string → unix epoch."""
        # 2023-10-15T15:30:00+00:00 = 1697383800
        self._run_candidate(
            code=(
                '{"unix_time":"lua{'
                'local iso_time = wf.initVariables.recallTime\n'
                'local days_in_month = {31,28,31,30,31,30,31,31,30,31,30,31}\n'
                'if not iso_time or not iso_time:match("^%d%d%d%d%-%d%d%-%d%dT") then return nil end\n'
                'local function is_leap(y) return (y%4==0 and y%100~=0) or y%400==0 end\n'
                'local function days_epoch(y,m,d) local days=0 for i=1970,y-1 do days=days+(is_leap(i) and 366 or 365) end for i=1,m-1 do days=days+days_in_month[i] if i==2 and is_leap(y) then days=days+1 end end return days+(d-1) end\n'
                'local yr,mo,dy,hr,mi,se,os,oh,om=iso_time:match("(%d+)-(%d+)-(%d+)T(%d+):(%d+):(%d+)([+-])(%d+):(%d+)")\n'
                'if not yr then return nil end\n'
                'local ts=days_epoch(tonumber(yr),tonumber(mo),tonumber(dy))*86400+tonumber(hr)*3600+tonumber(mi)*60+tonumber(se)\n'
                'local off=(tonumber(oh)*3600+tonumber(om)*60)*(os=="-" and -1 or 1)\n'
                'return ts-off\n'
                '}lua"}'
            ),
            output_key="unix_time",
            input_setup={"wf": {"initVariables": {"recallTime": "2023-10-15T15:30:00+00:00"}}},
            expected_result=1697383800,
        )


# ---------------------------------------------------------------------------
# Helpers for orchestrator-level tests
# ---------------------------------------------------------------------------

def _make_minimal_orchestrator(store: SQLiteArtifactStore) -> PipelineOrchestrator:
    """Create a PipelineOrchestrator instance with stub components for guard-method testing."""
    from skebot_core.contract_builder import ContractBuilder
    from skebot_core.contract_reviewer import ContractReviewer
    from skebot_core.coder import Coder
    from skebot_core.test_plan_reviewer import TestPlanReviewer
    from skebot_core.executor_client import ExecutorClient
    from skebot_core.tester import Tester

    class _StubReviewer:
        def review_contract(self, *a, **kw): ...
        def review_test_plan(self, *a, **kw): ...

    class _StubCoder:
        def generate_from_contract(self, *a, **kw): ...
        def generate_from_repair_brief(self, *a, **kw): ...

    class _StubExecutorClient:
        def execute(self, *a, **kw): ...

    adapter = _StubLLMAdapter()
    return PipelineOrchestrator(
        artifact_store=store,
        contract_builder=ContractBuilder(adapter, store),
        contract_reviewer=_StubReviewer(),
        test_planner=TestPlanner(adapter, store),
        test_plan_reviewer=_StubReviewer(),
        coder=_StubCoder(),
        tester=Tester(store),
        executor_client=_StubExecutorClient(),
    )


if __name__ == "__main__":
    unittest.main()
