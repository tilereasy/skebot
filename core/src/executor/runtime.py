"""Execution runtime for Lua-based generated test suites."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, PositiveInt

from skebot_core.artifact_store import SQLiteArtifactStore
from skebot_core.schemas import (
    AgentEventStatus,
    CodeCandidate,
    ExecutionResult,
    ExecutionStatus,
    FailureEntry,
    FailureKind,
    GeneratedTestSuite,
    RuntimeErrorEntry,
    TaskMode,
    WorkflowStage,
)


logger = logging.getLogger(__name__)

LOWCODE_BLOCK_RE = re.compile(r"^lua\{(.*)\}lua$", re.DOTALL)
SUMMARY_RE = re.compile(r"SUMMARY\s+passed=(\d+)\s+failed=(\d+)\s+total=(\d+)")
PASS_RE = re.compile(r"^PASS\s+(\S+)\b")
FAIL_RE = re.compile(r"^FAIL\s+(\S+)\s+(.*)$")
CASE_ID_RE = re.compile(r'\["case_id"\]\s*=\s*"([^"]+)"')
DEFAULT_LUA_PATH = "/app/src/lua_library/snippets/?.lua;/app/src/lua_library/snippets/?/?.lua;;"


class ExecutionMode(StrEnum):
    PLAIN_LUA = "plain_lua"
    LOWCODE_BINDING = "lowcode_binding"


class ExecutorConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    workdir_root: str = "/app/data/executor-workdir"
    default_timeout_seconds: PositiveInt = 5
    default_memory_limit_mb: PositiveInt = 256
    lua_binary: str = "lua"
    luac_binary: str = "luac"
    luacheck_binary: str = "luacheck"
    expected_lua_version_prefix: str = "Lua 5."
    require_luacheck: bool = False
    keep_workdirs: bool = False

    @classmethod
    def from_env(cls) -> ExecutorConfig:
        return cls(
            workdir_root=os.getenv("EXECUTOR_WORKDIR_ROOT", cls.model_fields["workdir_root"].default),
            default_timeout_seconds=_positive_int_from_env(
                "EXECUTOR_TIMEOUT_SECONDS",
                cls.model_fields["default_timeout_seconds"].default,
            ),
            default_memory_limit_mb=_positive_int_from_env(
                "EXECUTOR_MEMORY_LIMIT_MB",
                cls.model_fields["default_memory_limit_mb"].default,
            ),
            lua_binary=os.getenv("EXECUTOR_LUA_BINARY", cls.model_fields["lua_binary"].default),
            luac_binary=os.getenv("EXECUTOR_LUAC_BINARY", cls.model_fields["luac_binary"].default),
            luacheck_binary=os.getenv("EXECUTOR_LUACHECK_BINARY", cls.model_fields["luacheck_binary"].default),
            expected_lua_version_prefix=os.getenv(
                "EXECUTOR_EXPECTED_LUA_VERSION",
                cls.model_fields["expected_lua_version_prefix"].default,
            ),
            require_luacheck=_bool_from_env("EXECUTOR_REQUIRE_LUACHECK", cls.model_fields["require_luacheck"].default),
            keep_workdirs=_bool_from_env("EXECUTOR_KEEP_WORKDIRS", cls.model_fields["keep_workdirs"].default),
        )


class ExecuteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code_candidate: CodeCandidate
    test_suite: GeneratedTestSuite | None = None
    lint_only: bool = False
    mode: ExecutionMode | None = None
    job_id: UUID | None = None
    timeout_seconds: PositiveInt | None = None
    memory_limit_mb: PositiveInt | None = None
    keep_workdir: bool = False


class ExecutionPreparationError(RuntimeError):
    """Raised when the execution payload cannot be prepared."""


@dataclass(slots=True)
class PreparedCandidate:
    entry_argument: str
    syntax_targets: list[tuple[str, Path]]


@dataclass(slots=True)
class CommandOutcome:
    returncode: int | None
    stdout: str
    stderr: str
    timed_out: bool = False


@dataclass(frozen=True, slots=True)
class SafeWorkdirPath:
    relative_argument: str
    target_path: Path


class ExecutorService:
    """Materializes a per-job Lua sandbox and returns ExecutionResult."""

    def __init__(
        self,
        artifact_store: SQLiteArtifactStore | None = None,
        config: ExecutorConfig | None = None,
    ) -> None:
        self._artifact_store = artifact_store
        self._config = config or ExecutorConfig.from_env()
        self._runtime_validated = False

    def execute(self, request: ExecuteRequest) -> ExecutionResult:
        self.validate_runtime()
        execution_id = uuid4()
        started_at = time.perf_counter()
        workdir = self._create_workdir(request.job_id, execution_id)
        keep_workdir = request.keep_workdir or self._config.keep_workdirs
        resolved_mode = request.mode or self._mode_from_candidate(request.code_candidate)

        if request.lint_only:
            try:
                prepared = self._prepare_candidate(request.code_candidate, resolved_mode, workdir)
                preflight = self._run_preflight(prepared, workdir)
                result = self._build_lint_result(
                    execution_id=execution_id,
                    code_candidate=request.code_candidate,
                    preflight=preflight,
                    duration_ms=int((time.perf_counter() - started_at) * 1000),
                )
            except ExecutionPreparationError as exc:
                result = self._build_lint_preparation_failure(
                    execution_id=execution_id,
                    code_candidate=request.code_candidate,
                    message=str(exc),
                    duration_ms=int((time.perf_counter() - started_at) * 1000),
                )
            finally:
                if not keep_workdir:
                    shutil.rmtree(workdir, ignore_errors=True)
            self._persist_result(request.job_id, result)
            logger.info(
                "executor_lint_finished execution_id=%s job_id=%s status=%s",
                execution_id, request.job_id, result.status.value,
            )
            return result

        case_ids = self._extract_case_ids(request.test_suite)
        timeout_seconds = int(request.timeout_seconds or self._config.default_timeout_seconds)
        memory_limit_mb = int(request.memory_limit_mb or self._config.default_memory_limit_mb)

        stdout = ""
        stderr = ""
        result: ExecutionResult

        try:
            self._materialize_suite(request.test_suite, workdir)
            prepared = self._prepare_candidate(request.code_candidate, resolved_mode, workdir)
            preflight = self._run_preflight(prepared, workdir)
            entrypoint = self._validate_suite_entrypoint(request.test_suite, workdir)
            command = [
                self._config.lua_binary,
                entrypoint.relative_argument,
                prepared.entry_argument,
            ]
            outcome = self._run_command(
                command,
                cwd=workdir,
                timeout_seconds=timeout_seconds,
                memory_limit_mb=memory_limit_mb,
            )
            stdout = self._merge_output(preflight.stdout, outcome.stdout)
            stderr = self._merge_output(preflight.stderr, outcome.stderr)
            result = self._build_execution_result(
                execution_id=execution_id,
                code_candidate=request.code_candidate,
                test_suite=request.test_suite,
                case_ids=case_ids,
                stdout=stdout,
                stderr=stderr,
                outcome=outcome,
                duration_ms=int((time.perf_counter() - started_at) * 1000),
                timeout_seconds=timeout_seconds,
            )
        except ExecutionPreparationError as exc:
            stderr = str(exc)
            result = self._build_preparation_failure(
                execution_id=execution_id,
                code_candidate=request.code_candidate,
                test_suite=request.test_suite,
                case_ids=case_ids,
                message=str(exc),
                duration_ms=int((time.perf_counter() - started_at) * 1000),
            )
        finally:
            if not keep_workdir:
                shutil.rmtree(workdir, ignore_errors=True)

        self._persist_result(request.job_id, result)
        logger.info(
            "executor_finished execution_id=%s job_id=%s mode=%s status=%s passed=%s failed=%s",
            execution_id,
            request.job_id,
            resolved_mode.value,
            result.status.value,
            result.tests_passed,
            result.tests_failed,
        )
        return result

    def validate_runtime(self) -> None:
        if self._runtime_validated:
            return

        lua_binary = self._resolve_required_binary(self._config.lua_binary)
        luac_binary = self._resolve_required_binary(self._config.luac_binary)
        expected_prefix = self._config.expected_lua_version_prefix

        lua_version = self._read_version_output(lua_binary)
        luac_version = self._read_version_output(luac_binary)
        if expected_prefix not in lua_version:
            raise ExecutionPreparationError(
                "executor runtime mismatch: "
                f"{Path(lua_binary).name} reported {lua_version!r}, expected prefix {expected_prefix!r}"
            )
        if expected_prefix not in luac_version:
            raise ExecutionPreparationError(
                "executor runtime mismatch: "
                f"{Path(luac_binary).name} reported {luac_version!r}, expected prefix {expected_prefix!r}"
            )
        luacheck_binary = self._resolve_optional_binary(self._config.luacheck_binary)
        if luacheck_binary is None:
            message = (
                "executor runtime degraded: optional luacheck binary "
                f"{self._config.luacheck_binary!r} is not available"
            )
            if self._config.require_luacheck:
                raise ExecutionPreparationError(message)
            logger.warning(message)
        self._runtime_validated = True

    def _create_workdir(self, job_id: UUID | None, execution_id: UUID) -> Path:
        root = Path(self._config.workdir_root)
        try:
            root.mkdir(parents=True, exist_ok=True)
        except OSError:
            fallback_root = Path("/tmp/skebot-executor")
            fallback_root.mkdir(parents=True, exist_ok=True)
            logger.warning("executor_workdir_fallback configured_root=%s fallback_root=%s", root, fallback_root)
            root = fallback_root
        workdir = root / (str(job_id) if job_id is not None else "ad-hoc") / str(execution_id)
        workdir.mkdir(parents=True, exist_ok=False)
        return workdir

    def _materialize_suite(self, test_suite: GeneratedTestSuite, workdir: Path) -> None:
        resolved_files = {
            item.path: self._resolve_workdir_child(workdir, item.path, "GeneratedTestFile.path")
            for item in test_suite.files
        }
        entrypoint = self._validate_suite_entrypoint(test_suite, workdir)
        if entrypoint.relative_argument not in {item.relative_argument for item in resolved_files.values()}:
            raise ExecutionPreparationError(
                f"GeneratedTestSuite does not contain entrypoint file {test_suite.entrypoint}"
            )
        for generated_file in test_suite.files:
            target_path = resolved_files[generated_file.path].target_path
            if target_path.exists() and target_path.is_symlink():
                raise ExecutionPreparationError(
                    f"GeneratedTestFile.path {generated_file.path!r} resolves to a symlink"
                )
            target_path.parent.mkdir(parents=True, exist_ok=True)
            target_path.write_text(generated_file.content, encoding="utf-8")

    def _validate_suite_entrypoint(self, test_suite: GeneratedTestSuite, workdir: Path) -> SafeWorkdirPath:
        return self._resolve_workdir_child(workdir, test_suite.entrypoint, "GeneratedTestSuite.entrypoint")

    def _resolve_workdir_child(self, workdir: Path, raw_path: str, label: str) -> SafeWorkdirPath:
        if raw_path == "":
            raise ExecutionPreparationError(f"{label} must not be empty")
        if raw_path.strip() != raw_path:
            raise ExecutionPreparationError(f"{label} must not contain leading or trailing whitespace")
        if raw_path.endswith("/") or "//" in raw_path:
            raise ExecutionPreparationError(f"{label} must not contain empty path segments")

        relative_path = Path(raw_path)
        if relative_path.is_absolute():
            raise ExecutionPreparationError(f"{label} must be relative to the executor workdir")
        if relative_path == Path(".") or any(part in {"", ".", ".."} for part in relative_path.parts):
            raise ExecutionPreparationError(f"{label} must not contain empty, current, or parent path segments")

        workdir_resolved = workdir.resolve(strict=True)
        target_path = (workdir_resolved / relative_path).resolve(strict=False)
        if not target_path.is_relative_to(workdir_resolved):
            raise ExecutionPreparationError(f"{label} escapes the executor workdir")

        current = workdir_resolved
        for part in relative_path.parts:
            current = current / part
            if current.exists() and current.is_symlink():
                raise ExecutionPreparationError(f"{label} must not reference symlinks")

        return SafeWorkdirPath(
            relative_argument=relative_path.as_posix(),
            target_path=target_path,
        )

    def _prepare_candidate(
        self,
        code_candidate: CodeCandidate,
        mode: ExecutionMode,
        workdir: Path,
    ) -> PreparedCandidate:
        if mode == ExecutionMode.PLAIN_LUA:
            candidate_path = workdir / "candidate.lua"
            candidate_path.write_text(code_candidate.code, encoding="utf-8")
            return PreparedCandidate(
                entry_argument=candidate_path.name,
                syntax_targets=[("candidate", candidate_path)],
            )

        if mode != ExecutionMode.LOWCODE_BINDING:
            raise ExecutionPreparationError(f"Unsupported execution mode: {mode}")

        try:
            payload = json.loads(code_candidate.code)
            if not isinstance(payload, dict):
                raise ValueError("JSON payload must be an object")
        except (json.JSONDecodeError, ValueError):
            # Fallback for normalized code: wrap it back into JSON for the harness
            if not code_candidate.interface_summary.output_binding_keys:
                raise ExecutionPreparationError("lowcode_binding candidate missing output_binding_keys")
            key = code_candidate.interface_summary.output_binding_keys[0]
            # We don't need to add lua{...}lua here because we'll add it to the payload
            # so that the next loop can strip it, OR we just handle it directly below.
            payload = {key: code_candidate.code}

        # Materialize candidate.json for the harness (it expects the wrapped format)
        materialized_payload = {}
        bindings_dir = workdir / "bindings"
        bindings_dir.mkdir(parents=True, exist_ok=True)
        syntax_targets: list[tuple[str, Path]] = []

        for binding_key, binding_value in payload.items():
            if not isinstance(binding_value, str):
                raise ExecutionPreparationError(
                    f"lowcode binding {binding_key!r} must be a string"
                )
            
            match = LOWCODE_BLOCK_RE.match(binding_value.strip())
            if match:
                code_body = match.group(1)
                wrapped_value = binding_value
            else:
                code_body = binding_value.strip()
                wrapped_value = f"lua{{{code_body}}}lua"
            
            materialized_payload[binding_key] = wrapped_value
            binding_path = bindings_dir / f"{self._slugify(binding_key)}.lua"
            binding_path.write_text(code_body, encoding="utf-8")
            syntax_targets.append((str(binding_key), binding_path))

        candidate_json_path = workdir / "candidate.json"
        candidate_json_path.write_text(
            json.dumps(materialized_payload, ensure_ascii=False), 
            encoding="utf-8"
        )

        return PreparedCandidate(
            entry_argument=candidate_json_path.name,
            syntax_targets=syntax_targets,
        )

    def _run_preflight(self, prepared: PreparedCandidate, workdir: Path) -> CommandOutcome:
        outputs: list[str] = []
        checker = self._resolve_optional_binary(self._config.luacheck_binary)
        compiler = self._resolve_required_binary(self._config.luac_binary)

        combined_returncode = 0
        for label, target_path in prepared.syntax_targets:
            compiler_outcome = subprocess.run(
                [compiler, "-p", str(target_path.name)],
                cwd=target_path.parent,
                env=self._lua_subprocess_env(),
                capture_output=True,
                text=True,
                check=False,
            )
            combined_returncode = max(combined_returncode, compiler_outcome.returncode)
            compiler_stdout = compiler_outcome.stdout.strip()
            compiler_stderr = compiler_outcome.stderr.strip()
            if compiler_stdout:
                outputs.append(f"[preflight:{label}:luac:stdout]\n{compiler_stdout}")
            if compiler_stderr:
                outputs.append(f"[preflight:{label}:luac:stderr]\n{compiler_stderr}")
            if compiler_outcome.returncode != 0 and not compiler_stdout and not compiler_stderr:
                outputs.append(
                    f"[preflight:{label}:luac:stderr]\nsyntax check failed with exit code {compiler_outcome.returncode}"
                )

            if checker is not None:
                checker_outcome = subprocess.run(
                    [checker, "--codes", "--no-color", str(target_path.name)],
                    cwd=target_path.parent,
                    env=self._lua_subprocess_env(),
                    capture_output=True,
                    text=True,
                    check=False,
                )
                combined_returncode = max(combined_returncode, checker_outcome.returncode)
                checker_stdout = checker_outcome.stdout.strip()
                checker_stderr = checker_outcome.stderr.strip()
                if checker_stdout:
                    outputs.append(f"[preflight:{label}:luacheck:stdout]\n{checker_stdout}")
                if checker_stderr:
                    outputs.append(f"[preflight:{label}:luacheck:stderr]\n{checker_stderr}")
                if checker_outcome.returncode != 0 and not checker_stdout and not checker_stderr:
                    outputs.append(
                        f"[preflight:{label}:luacheck:stderr]\nsyntax check failed with exit code {checker_outcome.returncode}"
                    )

        return CommandOutcome(
            returncode=combined_returncode,
            stdout="",
            stderr="\n".join(outputs).strip(),
        )

    def _build_lint_result(
        self,
        *,
        execution_id: UUID,
        code_candidate: CodeCandidate,
        preflight: CommandOutcome,
        duration_ms: int,
    ) -> ExecutionResult:
        lint_passed = preflight.returncode == 0
        return ExecutionResult(
            execution_id=execution_id,
            code_candidate_id=code_candidate.code_candidate_id,
            test_suite_id=uuid4(),
            status=ExecutionStatus.PASSED if lint_passed else ExecutionStatus.FAILED,
            tests_total=1,
            tests_passed=1 if lint_passed else 0,
            tests_failed=0 if lint_passed else 1,
            runtime_errors=[] if lint_passed else [
                RuntimeErrorEntry(
                    case_id="lint",
                    message=preflight.stderr or "luacheck/luac failed",
                    stderr_excerpt=(preflight.stderr or "")[:500],
                )
            ],
            failures=[],
            stdout=preflight.stdout,
            stderr=preflight.stderr,
            duration_ms=duration_ms,
        )

    def _build_lint_preparation_failure(
        self,
        *,
        execution_id: UUID,
        code_candidate: CodeCandidate,
        message: str,
        duration_ms: int,
    ) -> ExecutionResult:
        return ExecutionResult(
            execution_id=execution_id,
            code_candidate_id=code_candidate.code_candidate_id,
            test_suite_id=uuid4(),
            status=ExecutionStatus.FAILED,
            tests_total=1,
            tests_passed=0,
            tests_failed=1,
            runtime_errors=[RuntimeErrorEntry(case_id="lint_prep", message=message, stderr_excerpt=message[:500])],
            failures=[],
            stdout="",
            stderr=message,
            duration_ms=duration_ms,
        )

    def _lua_subprocess_env(self) -> dict[str, str]:
        env = os.environ.copy()
        env["LUA_PATH"] = env.get("LUA_PATH") or DEFAULT_LUA_PATH
        return env

    def _run_command(
        self,
        command: list[str],
        *,
        cwd: Path,
        timeout_seconds: int,
        memory_limit_mb: int,
    ) -> CommandOutcome:
        try:
            completed = subprocess.run(
                command,
                cwd=cwd,
                env=self._lua_subprocess_env(),
                capture_output=True,
                text=True,
                check=False,
                timeout=timeout_seconds,
                preexec_fn=self._build_limits(memory_limit_mb, timeout_seconds),
            )
            return CommandOutcome(
                returncode=completed.returncode,
                stdout=completed.stdout,
                stderr=completed.stderr,
            )
        except subprocess.TimeoutExpired as exc:
            return CommandOutcome(
                returncode=None,
                stdout=exc.stdout or "",
                stderr=exc.stderr or "",
                timed_out=True,
            )

    def _build_execution_result(
        self,
        *,
        execution_id: UUID,
        code_candidate: CodeCandidate,
        test_suite: GeneratedTestSuite,
        case_ids: list[str],
        stdout: str,
        stderr: str,
        outcome: CommandOutcome,
        duration_ms: int,
        timeout_seconds: int,
    ) -> ExecutionResult:
        if outcome.timed_out:
            message = f"Execution timed out after {timeout_seconds}s"
            runtime_errors = [
                RuntimeErrorEntry(
                    case_id=case_id,
                    message=message,
                    stderr_excerpt=stderr[:500] or message,
                )
                for case_id in (case_ids or ["suite_bootstrap"])
            ]
            return ExecutionResult(
                execution_id=execution_id,
                code_candidate_id=code_candidate.code_candidate_id,
                test_suite_id=test_suite.test_suite_id,
                status=ExecutionStatus.FAILED,
                tests_total=len(case_ids) or 1,
                tests_passed=0,
                tests_failed=len(case_ids) or 1,
                runtime_errors=runtime_errors,
                failures=[],
                stdout=stdout,
                stderr=self._merge_output(stderr, message),
                duration_ms=duration_ms,
            )

        summary = self._parse_summary(stdout)
        pass_ids = self._parse_pass_case_ids(stdout + "\n" + stderr)
        failure_lines = self._parse_failure_lines(stdout + "\n" + stderr)

        parsed_failure_case_ids = [case_id for case_id, _ in failure_lines]
        inferred_case_ids = case_ids or self._dedupe(pass_ids + parsed_failure_case_ids)
        tests_total = summary[2] if summary is not None else max(len(inferred_case_ids), len(pass_ids) + len(parsed_failure_case_ids), 1)
        tests_passed = summary[0] if summary is not None else len(pass_ids)
        tests_failed = summary[1] if summary is not None else max(tests_total - tests_passed, 0)

        runtime_errors: list[RuntimeErrorEntry] = []
        failures: list[FailureEntry] = []
        seen_failed_case_ids: list[str] = []
        for case_id, message in failure_lines:
            seen_failed_case_ids.append(case_id)
            if self._is_runtime_error(message):
                runtime_errors.append(
                    RuntimeErrorEntry(
                        case_id=case_id,
                        message=message,
                        stderr_excerpt=message[:500],
                    )
                )
            else:
                failures.append(
                    FailureEntry(
                        case_id=case_id,
                        kind=FailureKind.ASSERTION_FAILURE,
                        actual=message,
                    )
                )

        missing_failures = max(tests_failed - len(seen_failed_case_ids), 0)
        if missing_failures > 0:
            remaining_case_ids = [case_id for case_id in inferred_case_ids if case_id not in pass_ids and case_id not in seen_failed_case_ids]
            if not remaining_case_ids:
                remaining_case_ids = ["suite_bootstrap"]
            for case_id in remaining_case_ids[:missing_failures]:
                runtime_errors.append(
                    RuntimeErrorEntry(
                        case_id=case_id,
                        message="Test failed without explicit failure line",
                        stderr_excerpt=stderr[:500] or None,
                    )
                )

        status = ExecutionStatus.PASSED if tests_failed == 0 and outcome.returncode == 0 else ExecutionStatus.FAILED
        if status == ExecutionStatus.FAILED and not runtime_errors and not failures:
            runtime_errors.append(
                RuntimeErrorEntry(
                    case_id=(inferred_case_ids[0] if inferred_case_ids else "suite_bootstrap"),
                    message="Execution failed without explicit diagnostics",
                    stderr_excerpt=stderr[:500] or None,
                )
            )
            tests_total = max(tests_total, 1)
            tests_passed = 0
            tests_failed = tests_total

        return ExecutionResult(
            execution_id=execution_id,
            code_candidate_id=code_candidate.code_candidate_id,
            test_suite_id=test_suite.test_suite_id,
            status=status,
            tests_total=tests_total,
            tests_passed=tests_passed,
            tests_failed=tests_failed,
            runtime_errors=runtime_errors,
            failures=failures,
            stdout=stdout,
            stderr=stderr,
            duration_ms=duration_ms,
        )

    def _build_preparation_failure(
        self,
        *,
        execution_id: UUID,
        code_candidate: CodeCandidate,
        test_suite: GeneratedTestSuite,
        case_ids: list[str],
        message: str,
        duration_ms: int,
    ) -> ExecutionResult:
        failed_case_ids = case_ids or ["suite_bootstrap"]
        return ExecutionResult(
            execution_id=execution_id,
            code_candidate_id=code_candidate.code_candidate_id,
            test_suite_id=test_suite.test_suite_id,
            status=ExecutionStatus.FAILED,
            tests_total=len(failed_case_ids),
            tests_passed=0,
            tests_failed=len(failed_case_ids),
            runtime_errors=[
                RuntimeErrorEntry(
                    case_id=case_id,
                    message=message,
                    stderr_excerpt=message[:500],
                )
                for case_id in failed_case_ids
            ],
            failures=[],
            stdout="",
            stderr=message,
            duration_ms=duration_ms,
        )

    def _persist_result(self, job_id: UUID | None, result: ExecutionResult) -> None:
        if self._artifact_store is None or job_id is None:
            return
        self._artifact_store.save_execution_run(job_id, result)
        self._artifact_store.append_event(
            job_id,
            stage=WorkflowStage.EXECUTION,
            status=AgentEventStatus.COMPLETED if result.status == ExecutionStatus.PASSED else AgentEventStatus.FAILED,
            summary=(
                "Executor выполнил suite без ошибок"
                if result.status == ExecutionStatus.PASSED
                else "Executor завершил suite с ошибками"
            ),
            payload={
                "execution_id": str(result.execution_id),
                "status": result.status.value,
                "tests_passed": result.tests_passed,
                "tests_failed": result.tests_failed,
                "failure_signature": self._failure_signature(result) if result.status == ExecutionStatus.FAILED else None,
                "source": "executor",
            },
            created_at=datetime.now(timezone.utc),
        )
        self._artifact_store.update_job(
            job_id,
            status=AgentEventStatus.COMPLETED if result.status == ExecutionStatus.PASSED else AgentEventStatus.FAILED,
            current_stage=WorkflowStage.EXECUTION,
            updated_at=datetime.now(timezone.utc),
        )

    def _mode_from_candidate(self, code_candidate: CodeCandidate) -> ExecutionMode:
        if code_candidate.mode == TaskMode.PLAIN_LUA:
            return ExecutionMode.PLAIN_LUA
        return ExecutionMode.LOWCODE_BINDING

    def _extract_case_ids(self, test_suite: GeneratedTestSuite) -> list[str]:
        case_ids: list[str] = []
        for generated_file in test_suite.files:
            for case_id in CASE_ID_RE.findall(generated_file.content):
                case_ids.append(case_id)
        return self._dedupe(case_ids)

    def _parse_summary(self, output: str) -> tuple[int, int, int] | None:
        matches = SUMMARY_RE.findall(output)
        if not matches:
            return None
        passed, failed, total = matches[-1]
        return int(passed), int(failed), int(total)

    def _parse_pass_case_ids(self, output: str) -> list[str]:
        return self._dedupe([match.group(1) for line in output.splitlines() if (match := PASS_RE.match(line.strip()))])

    def _parse_failure_lines(self, output: str) -> list[tuple[str, str]]:
        failures: list[tuple[str, str]] = []
        for raw_line in output.splitlines():
            line = raw_line.strip()
            match = FAIL_RE.match(line)
            if match is None:
                continue
            case_id = match.group(1)
            tail = match.group(2)
            message = tail.split(": ", 1)[1] if ": " in tail else tail
            failures.append((case_id, message.strip() or "test failed"))
        return failures

    def _is_runtime_error(self, message: str) -> bool:
        lowered = message.casefold()
        return any(
            token in lowered
            for token in (
                "attempt to ",
                "syntax error",
                "unexpected symbol",
                "stack traceback",
                "timeout",
                "timed out",
                "missing code",
                "code block",
                "expected object",
                "unterminated",
                "invalid",
                "nil value",
                "failed to load candidate",
                "not found",
                "[string",
            )
        )

    def _merge_output(self, left: str, right: str) -> str:
        parts = [item.strip() for item in (left, right) if item and item.strip()]
        return "\n".join(parts)

    def _build_limits(self, memory_limit_mb: int, timeout_seconds: int):
        def apply_limits() -> None:
            import resource

            memory_bytes = memory_limit_mb * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_AS, (memory_bytes, memory_bytes))
            resource.setrlimit(resource.RLIMIT_CPU, (timeout_seconds, timeout_seconds + 1))
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

        return apply_limits

    def _dedupe(self, values: list[str]) -> list[str]:
        result: list[str] = []
        seen: set[str] = set()
        for item in values:
            if item in seen:
                continue
            seen.add(item)
            result.append(item)
        return result

    def _slugify(self, value: str) -> str:
        slug = re.sub(r"[^A-Za-z0-9_.-]+", "_", value).strip("_.")
        return slug or "binding"

    def _resolve_optional_binary(self, binary: str) -> str | None:
        if os.path.sep in binary:
            path = Path(binary)
            if path.exists() and os.access(path, os.X_OK):
                return str(path)
            return None
        return shutil.which(binary)

    def _resolve_required_binary(self, binary: str) -> str:
        resolved = self._resolve_optional_binary(binary)
        if resolved is None:
            raise ExecutionPreparationError(f"executor runtime mismatch: required binary {binary!r} is not available")
        return resolved

    def _read_version_output(self, binary: str) -> str:
        try:
            outcome = subprocess.run(
                [binary, "-v"],
                capture_output=True,
                text=True,
                check=False,
            )
        except OSError as exc:
            raise ExecutionPreparationError(
                f"executor runtime mismatch: failed to invoke {binary!r}: {exc}"
            ) from exc

        version_output = self._merge_output(outcome.stdout, outcome.stderr)
        normalized = " ".join(version_output.split()).strip()
        if outcome.returncode != 0 or not normalized:
            raise ExecutionPreparationError(
                f"executor runtime mismatch: {Path(binary).name} -v failed with exit code {outcome.returncode}"
            )
        return normalized

    def _failure_signature(self, result: ExecutionResult) -> str:
        fragments: list[str] = []
        for item in result.runtime_errors:
            if item.stderr_excerpt:
                fragments.append(item.stderr_excerpt)
            if item.message:
                fragments.append(item.message)
        for item in result.failures:
            if item.actual:
                fragments.append(item.actual)
            if item.expected:
                fragments.append(item.expected)
        if result.stderr:
            fragments.append(result.stderr)
        if result.stdout:
            fragments.append(result.stdout)

        for fragment in fragments:
            normalized = " ".join(fragment.split()).strip()
            if normalized:
                return normalized[:240]
        return "execution_failed_without_diagnostics"


def _positive_int_from_env(name: str, default: int) -> int:
    raw = os.getenv(name)

    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def _bool_from_env(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().casefold() in {"1", "true", "yes", "on"}


__all__ = [
    "ExecuteRequest",
    "ExecutionMode",
    "ExecutorConfig",
    "ExecutorService",
]
