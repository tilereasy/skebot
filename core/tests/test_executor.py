from __future__ import annotations

import copy
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from executor.runtime import (
    ExecuteRequest,
    ExecutionMode,
    ExecutionPreparationError,
    ExecutorConfig,
    ExecutorService,
)
from skebot_core.artifact_store import ArtifactStoreConfig, SQLiteArtifactStore
from skebot_core.schemas import (
    AgentEventStatus,
    CODE_CANDIDATE_EXAMPLE,
    COMPLEXITY_ESTIMATE_EXAMPLE,
    CONTRACT_EXAMPLE,
    TEST_PLAN_EXAMPLE,
    CodeCandidate,
    ComplexityLevel,
    Contract,
    ExecutionStatus,
    GeneratedTestFile,
    GeneratedTestFileKind,
    GeneratedTestSuite,
    InterfaceSummary,
    TaskMode,
    TestPlan,
    WorkflowStage,
)
from skebot_core.tester import Tester


def make_contract(**overrides) -> Contract:
    payload = copy.deepcopy(CONTRACT_EXAMPLE)
    payload.update(overrides)
    return Contract.model_validate(payload)


def make_test_plan(contract: Contract, **overrides) -> TestPlan:
    payload = copy.deepcopy(TEST_PLAN_EXAMPLE)
    payload["contract_id"] = str(contract.contract_id)
    payload.update(overrides)
    return TestPlan.model_validate(payload)


def make_interface_summary(**overrides) -> InterfaceSummary:
    payload = copy.deepcopy(CODE_CANDIDATE_EXAMPLE["interface_summary"])
    payload.update(overrides)
    return InterfaceSummary.model_validate(payload)


def make_code_candidate(**overrides) -> CodeCandidate:
    payload = copy.deepcopy(CODE_CANDIDATE_EXAMPLE)
    payload.update(overrides)
    return CodeCandidate.model_validate(payload)


class ExecutorServiceTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tempdir.cleanup)
        self.workdir_root = Path(self._tempdir.name) / "executor-workdir"
        self._invocation_log = Path(self._tempdir.name) / "executor-binaries.log"
        self.lua_binary, self.luac_binary = self._make_fake_lua55_binaries()
        self.config = ExecutorConfig(
            workdir_root=str(self.workdir_root),
            default_timeout_seconds=2,
            default_memory_limit_mb=128,
            lua_binary=str(self.lua_binary),
            luac_binary=str(self.luac_binary),
            expected_lua_version_prefix="Lua 5.5",
        )

    def test_executes_lowcode_binding_suite_and_returns_execution_result(self) -> None:
        contract = make_contract()
        test_plan = make_test_plan(contract)
        candidate = make_code_candidate(
            code='{"lastEmail":"lua{return wf.vars.emails[#wf.vars.emails]}lua"}',
        )
        suite = Tester().build_test_suite(contract, test_plan, candidate.interface_summary)
        service = ExecutorService(config=self.config)

        previous_lua_path = os.environ.pop("LUA_PATH", None)
        try:
            result = service.execute(
                ExecuteRequest(
                    code_candidate=candidate,
                    test_suite=suite,
                )
            )
        finally:
            if previous_lua_path is not None:
                os.environ["LUA_PATH"] = previous_lua_path

        self.assertEqual(result.status, ExecutionStatus.PASSED)
        self.assertEqual(result.tests_total, 2)
        self.assertEqual(result.tests_passed, 2)
        self.assertEqual(result.tests_failed, 0)
        self.assertEqual(result.runtime_errors, [])
        self.assertEqual(result.failures, [])
        self.assertIn("SUMMARY passed=2 failed=0 total=2", result.stdout)
        log = self._invocation_log.read_text(encoding="utf-8")
        self.assertIn("lua5.5", log)
        self.assertIn("luac5.5", log)
        self.assertIn("LUA_PATH=/app/src/lua_library/snippets/?.lua;/app/src/lua_library/snippets/?/?.lua;;", log)
        self.assertNotIn("/core/src/lua_library/snippets", log)

    def test_missing_luacheck_is_strict_only_when_required(self) -> None:
        degraded = ExecutorService(
            config=self.config.model_copy(update={"luacheck_binary": "/missing/luacheck", "require_luacheck": False})
        )
        degraded.validate_runtime()

        strict = ExecutorService(
            config=self.config.model_copy(update={"luacheck_binary": "/missing/luacheck", "require_luacheck": True})
        )
        with self.assertRaises(ExecutionPreparationError):
            strict.validate_runtime()

    def test_lowcode_binding_reports_runtime_errors_for_invalid_lua(self) -> None:
        contract = make_contract()
        test_plan = make_test_plan(contract)
        candidate = make_code_candidate(
            code='{"lastEmail":"lua{return wf.vars.emails[}lua"}',
        )
        suite = Tester().build_test_suite(contract, test_plan, candidate.interface_summary)
        service = ExecutorService(config=self.config)

        result = service.execute(
            ExecuteRequest(
                code_candidate=candidate,
                test_suite=suite,
            )
        )

        self.assertEqual(result.status, ExecutionStatus.FAILED)
        self.assertEqual(result.tests_total, 2)
        self.assertEqual(result.tests_passed, 0)
        self.assertEqual(result.tests_failed, 2)
        self.assertTrue(result.runtime_errors)
        self.assertIn("unexpected symbol", result.stderr.casefold())

    def test_executes_plain_lua_mode(self) -> None:
        candidate = make_code_candidate(
            code_candidate_id=str(uuid4()),
            mode=TaskMode.PLAIN_LUA,
            interface_summary={"output_binding_keys": ["result"]},
            code="\n".join(
                [
                    "return function(value)",
                    "  return value + 1",
                    "end",
                ]
            ),
        )
        suite = GeneratedTestSuite(
            test_suite_id=uuid4(),
            test_plan_id=uuid4(),
            version=1,
            runtime="plain_lua_harness",
            entrypoint="run_tests.lua",
            files=[
                GeneratedTestFile(
                    path="run_tests.lua",
                    kind=GeneratedTestFileKind.HELPER,
                    content="\n".join(
                        [
                            'local chunk, load_err = loadfile(arg[1])',
                            'if not chunk then',
                            '  io.stderr:write("FAIL TP-001 plain_lua: " .. tostring(load_err) .. "\\n")',
                            '  io.write("SUMMARY passed=0 failed=1 total=1\\n")',
                            '  os.exit(1)',
                            'end',
                            'local ok, exported = pcall(chunk)',
                            'if not ok then',
                            '  io.stderr:write("FAIL TP-001 plain_lua: " .. tostring(exported) .. "\\n")',
                            '  io.write("SUMMARY passed=0 failed=1 total=1\\n")',
                            '  os.exit(1)',
                            'end',
                            'local result = exported(1)',
                            'if result == 2 then',
                            '  io.write("PASS TP-001 plain_lua\\n")',
                            '  io.write("SUMMARY passed=1 failed=0 total=1\\n")',
                            'else',
                            '  io.stderr:write("FAIL TP-001 plain_lua: expected 2 got " .. tostring(result) .. "\\n")',
                            '  io.write("SUMMARY passed=0 failed=1 total=1\\n")',
                            '  os.exit(1)',
                            'end',
                        ]
                    ),
                )
            ],
        )
        service = ExecutorService(config=self.config)

        result = service.execute(
            ExecuteRequest(
                code_candidate=candidate,
                test_suite=suite,
                mode=ExecutionMode.PLAIN_LUA,
            )
        )

        self.assertEqual(result.status, ExecutionStatus.PASSED)
        self.assertEqual(result.tests_total, 1)
        self.assertEqual(result.tests_passed, 1)
        self.assertEqual(result.tests_failed, 0)
        self.assertIn("PASS TP-001", result.stdout)

    def test_timeout_limits_fail_all_cases(self) -> None:
        contract = make_contract()
        test_plan = make_test_plan(contract)
        candidate = make_code_candidate(
            code='{"lastEmail":"lua{while true do end}lua"}',
        )
        suite = Tester().build_test_suite(contract, test_plan, candidate.interface_summary)
        service = ExecutorService(
            config=self.config.model_copy(update={"default_timeout_seconds": 1})
        )

        result = service.execute(
            ExecuteRequest(
                code_candidate=candidate,
                test_suite=suite,
            )
        )

        self.assertEqual(result.status, ExecutionStatus.FAILED)
        self.assertEqual(result.tests_total, 2)
        self.assertEqual(result.tests_passed, 0)
        self.assertEqual(result.tests_failed, 2)
        self.assertTrue(all("timed out" in item.message.casefold() for item in result.runtime_errors))

    def test_materialize_suite_accepts_nested_relative_paths(self) -> None:
        workdir = Path(self._tempdir.name) / "safe-workdir"
        workdir.mkdir()
        service = ExecutorService(config=self.config)
        suite = self._make_suite(
            entrypoint="tests/nested/run_tests.lua",
            files={
                "tests/nested/run_tests.lua": "print('ok')",
                "tests/helpers/runtime_mock.lua": "return {}",
            },
        )

        service._materialize_suite(suite, workdir)

        self.assertEqual((workdir / "tests/nested/run_tests.lua").read_text(encoding="utf-8"), "print('ok')")
        self.assertEqual((workdir / "tests/helpers/runtime_mock.lua").read_text(encoding="utf-8"), "return {}")

    def test_materialize_suite_rejects_linux_traversal_file_paths(self) -> None:
        service = ExecutorService(config=self.config)
        outside_file = Path(self._tempdir.name) / "skebot-executor-escape.lua"
        malicious_paths = [
            str(outside_file),
            "../skebot-executor-escape.lua",
            "tests/../../skebot-executor-escape.lua",
            "tests//skebot-executor-escape.lua",
            "tests/skebot-executor-escape.lua/",
        ]

        for index, malicious_path in enumerate(malicious_paths):
            with self.subTest(path=malicious_path):
                workdir = Path(self._tempdir.name) / f"unsafe-workdir-{index}"
                workdir.mkdir()
                suite = self._make_suite(
                    entrypoint="run_tests.lua",
                    files={
                        "run_tests.lua": "print('ok')",
                        malicious_path: "outside = true",
                    },
                )

                with self.assertRaises(ExecutionPreparationError):
                    service._materialize_suite(suite, workdir)

                self.assertFalse(outside_file.exists())

    def test_materialize_suite_rejects_linux_traversal_entrypoints(self) -> None:
        service = ExecutorService(config=self.config)
        outside_entrypoint = Path(self._tempdir.name) / "skebot-entrypoint-escape.lua"
        malicious_entrypoints = [
            str(outside_entrypoint),
            "../skebot-entrypoint-escape.lua",
            "tests/../../skebot-entrypoint-escape.lua",
            "tests//skebot-entrypoint-escape.lua",
            "tests/skebot-entrypoint-escape.lua/",
        ]

        for index, malicious_entrypoint in enumerate(malicious_entrypoints):
            with self.subTest(entrypoint=malicious_entrypoint):
                workdir = Path(self._tempdir.name) / f"unsafe-entrypoint-{index}"
                workdir.mkdir()
                suite = self._make_suite(
                    entrypoint=malicious_entrypoint,
                    files={"run_tests.lua": "print('ok')"},
                )

                with self.assertRaises(ExecutionPreparationError):
                    service._materialize_suite(suite, workdir)
                self.assertFalse(outside_entrypoint.exists())

    def test_materialize_suite_rejects_empty_paths_and_symlinks(self) -> None:
        service = ExecutorService(config=self.config)
        workdir = Path(self._tempdir.name) / "symlink-workdir"
        workdir.mkdir()
        outside_dir = Path(self._tempdir.name) / "outside"
        outside_dir.mkdir()
        (workdir / "linked").symlink_to(outside_dir, target_is_directory=True)
        suite = self._make_suite(
            entrypoint="run_tests.lua",
            files={
                "run_tests.lua": "print('ok')",
                "linked/escape.lua": "outside = true",
            },
        )

        with self.assertRaises(ExecutionPreparationError):
            service._materialize_suite(suite, workdir)
        with self.assertRaises(ExecutionPreparationError):
            service._resolve_workdir_child(workdir, "", "GeneratedTestFile.path")

        self.assertFalse((outside_dir / "escape.lua").exists())

    def test_executor_persists_execution_runs_and_events(self) -> None:
        store = SQLiteArtifactStore(
            ArtifactStoreConfig(database_path=str(Path(self._tempdir.name) / "artifact-store.sqlite3"))
        )
        session = store.create_session(
            {
                "show_contract": True,
                "show_test_plan": True,
                "show_stage_summaries": True,
                "auto_execute_tests": True,
                "auto_repair": True,
                "enable_retrieval": True,
                "generate_md_explanation": False,
            }
        )
        job = store.create_job(
            session.id,
            status=AgentEventStatus.IN_PROGRESS,
            current_stage=WorkflowStage.EXECUTION,
            complexity_level=ComplexityLevel(COMPLEXITY_ESTIMATE_EXAMPLE["level"]),
        )
        contract = make_contract(contract_id=str(uuid4()))
        test_plan = make_test_plan(contract, test_plan_id=str(uuid4()))
        candidate = make_code_candidate(contract_id=str(contract.contract_id))
        suite = Tester().build_test_suite(contract, test_plan, candidate.interface_summary)
        service = ExecutorService(
            artifact_store=store,
            config=self.config,
        )

        result = service.execute(
            ExecuteRequest(
                code_candidate=candidate,
                test_suite=suite,
                job_id=job.id,
            )
        )
        history = store.get_job_history(job.id)
        stored_job = store.get_job(job.id)

        self.assertEqual(result.status, ExecutionStatus.PASSED)
        self.assertEqual(len(history.execution_runs), 1)
        self.assertEqual(history.execution_runs[0].execution_id, result.execution_id)
        self.assertEqual(len(history.events), 1)
        self.assertEqual(history.events[0].stage, WorkflowStage.EXECUTION)
        self.assertEqual(stored_job.current_stage, WorkflowStage.EXECUTION)
        self.assertEqual(stored_job.status, AgentEventStatus.COMPLETED)
        self.assertEqual(history.events[0].payload_json["source"], "executor")

    def test_validate_runtime_fails_when_binary_reports_wrong_version(self) -> None:
        wrong_lua, wrong_luac = self._make_fake_lua55_binaries(version="Lua 5.1.5")
        service = ExecutorService(
            config=self.config.model_copy(
                update={
                    "lua_binary": str(wrong_lua),
                    "luac_binary": str(wrong_luac),
                }
            )
        )

        with self.assertRaisesRegex(ExecutionPreparationError, "executor runtime mismatch"):
            service.validate_runtime()

    def _make_fake_lua55_binaries(self, *, version: str = "Lua 5.5.0") -> tuple[Path, Path]:
        real_lua = shutil.which("lua")
        real_luac = shutil.which("luac") or shutil.which("luac5.4") or shutil.which("luac5.1")
        if real_lua is None or real_luac is None:
            self.skipTest("local lua/luac binaries are required for executor tests")

        suffix = version.replace(" ", "-").replace(".", "_")
        lua_wrapper = Path(self._tempdir.name) / f"lua-wrapper-{suffix}"
        luac_wrapper = Path(self._tempdir.name) / f"luac-wrapper-{suffix}"
        self._write_binary_wrapper(lua_wrapper, binary_name="lua5.5", real_binary=real_lua, version=version)
        self._write_binary_wrapper(luac_wrapper, binary_name="luac5.5", real_binary=real_luac, version=version)
        return lua_wrapper, luac_wrapper

    def _make_suite(self, *, entrypoint: str, files: dict[str, str]) -> GeneratedTestSuite:
        return GeneratedTestSuite(
            test_suite_id=uuid4(),
            test_plan_id=uuid4(),
            version=1,
            runtime="lua_lowcode_harness",
            entrypoint=entrypoint,
            files=[
                GeneratedTestFile(
                    path=path,
                    kind=GeneratedTestFileKind.HELPER,
                    content=content,
                )
                for path, content in files.items()
            ],
        )

    def _write_binary_wrapper(self, path: Path, *, binary_name: str, real_binary: str, version: str) -> None:
        path.write_text(
            "\n".join(
                [
                    "#!/usr/bin/env python3",
                    "import os",
                    "import sys",
                    f"LOG_PATH = {str(self._invocation_log)!r}",
                    f"REAL_BINARY = {real_binary!r}",
                    f"BINARY_NAME = {binary_name!r}",
                    f"VERSION = {version!r}",
                    "if len(sys.argv) > 1 and sys.argv[1] == '-v':",
                    "    sys.stderr.write(VERSION + '\\n')",
                    "    raise SystemExit(0)",
                    "with open(LOG_PATH, 'a', encoding='utf-8') as handle:",
                    "    handle.write(BINARY_NAME + ' ' + ' '.join(sys.argv[1:]) + '\\n')",
                    "    handle.write('LUA_PATH=' + os.environ.get('LUA_PATH', '') + '\\n')",
                    "os.execv(REAL_BINARY, [REAL_BINARY, *sys.argv[1:]])",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        path.chmod(0o755)


if __name__ == "__main__":
    unittest.main()
