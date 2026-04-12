"""Lua validator — luac syntax check + luacheck lint."""

from __future__ import annotations

import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
import os

@dataclass
class ValidationResult:
    valid: bool
    syntax_ok: bool = True
    lint_ok: bool = True
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class LuaValidator:
    def __init__(self, luac: str | None = None, luacheck: str | None = None):
        self.luac = luac or os.getenv("EXECUTOR_LUAC_BINARY", "luac5.5")
        self.luacheck = luacheck or os.getenv("EXECUTOR_LUACHECK_BINARY", "luacheck")

    def validate(self, code: str) -> ValidationResult:
        result = self._check_syntax(code)
        if not result.syntax_ok:
            return result
        lint = self._check_lint(code)
        result.lint_ok = lint.lint_ok
        result.warnings = lint.warnings
        result.errors.extend(lint.errors)
        if lint.errors:
            result.valid = False
        return result

    def _check_syntax(self, code: str) -> ValidationResult:
        r = ValidationResult(valid=True)
        tmp = self._write_tmp(code)
        try:
            proc = subprocess.run(
                [self.luac, "-p", tmp], capture_output=True, text=True, timeout=10
            )
            if proc.returncode != 0:
                r.syntax_ok = r.valid = False
                for line in proc.stderr.strip().splitlines():
                    r.errors.append("Syntax: " + re.sub(r"^.*?:\d+:\s*", "", line))
        except FileNotFoundError:
            r.errors.append(f"luac not found at '{self.luac}'. Install: apt install lua5.4")
            r.syntax_ok = r.valid = False
        except subprocess.TimeoutExpired:
            r.errors.append("Syntax check timed out")
            r.valid = False
        finally:
            Path(tmp).unlink(missing_ok=True)
        return r

    def _check_lint(self, code: str) -> ValidationResult:
        r = ValidationResult(valid=True, lint_ok=True)
        tmp = self._write_tmp(code)
        try:
            proc = subprocess.run(
                [self.luacheck, tmp, "--no-color", "--codes", "--ranges"],
                capture_output=True, text=True, timeout=10,
            )
            for line in proc.stdout.strip().splitlines():
                if line.startswith(("Total:", "Checking")) or not line.strip():
                    continue
                clean = re.sub(r"^.*?:\d+:\d+-\d+:\s*", "", line)
                if "(W" in line:
                    r.warnings.append(f"Lint: {clean}")
                elif "(E" in line:
                    r.errors.append(f"Lint: {clean}")
                    r.lint_ok = r.valid = False
        except FileNotFoundError:
            r.warnings.append(f"luacheck not found at '{self.luacheck}'")
        except subprocess.TimeoutExpired:
            r.warnings.append("Lint check timed out")
        finally:
            Path(tmp).unlink(missing_ok=True)
        return r

    @staticmethod
    def _write_tmp(code: str) -> str:
        f = tempfile.NamedTemporaryFile(suffix=".lua", mode="w", delete=False)
        f.write(code)
        f.close()
        return f.name
