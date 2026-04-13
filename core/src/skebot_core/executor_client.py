"""HTTP client for talking to the executor service."""

from __future__ import annotations

import json
import os
from typing import Protocol
from urllib import error, request

from pydantic import BaseModel, ConfigDict, PositiveInt

from executor.runtime import ExecuteRequest
from skebot_core.schemas import ExecutionResult


class ExecutorClientError(RuntimeError):
    """Raised when the executor service cannot process a request."""


class ExecutorClient(Protocol):
    """Shared interface used by the orchestrator."""

    def execute(self, request_payload: ExecuteRequest) -> ExecutionResult:
        """Run the generated suite in the executor sandbox."""


class ExecutorHTTPClientConfig(BaseModel):
    """Runtime configuration for HTTP access to the executor service."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    base_url: str = "http://executor:8001"
    request_timeout_seconds: PositiveInt = 120

    @classmethod
    def from_env(cls) -> ExecutorHTTPClientConfig:
        return cls(
            base_url=os.getenv("EXECUTOR_SERVICE_URL", cls.model_fields["base_url"].default),
            request_timeout_seconds=_positive_int_from_env(
                "EXECUTOR_REQUEST_TIMEOUT_SECONDS",
                cls.model_fields["request_timeout_seconds"].default,
            ),
        )


class ExecutorHTTPClient:
    """Thin JSON client over the executor FastAPI service."""

    def __init__(self, config: ExecutorHTTPClientConfig | None = None) -> None:
        self._config = config or ExecutorHTTPClientConfig.from_env()

    @property
    def config(self) -> ExecutorHTTPClientConfig:
        return self._config

    @classmethod
    def from_env(cls) -> ExecutorHTTPClient:
        return cls(ExecutorHTTPClientConfig.from_env())

    def execute(self, request_payload: ExecuteRequest) -> ExecutionResult:
        body = json.dumps(request_payload.model_dump(mode="json"), ensure_ascii=False).encode("utf-8")
        http_request = request.Request(
            url=f"{self._config.base_url.rstrip('/')}/execute",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with request.urlopen(http_request, timeout=self._config.request_timeout_seconds) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise ExecutorClientError(f"Executor HTTP {exc.code}: {detail}") from exc
        except error.URLError as exc:
            raise ExecutorClientError(f"Executor is unavailable: {exc.reason}") from exc

        return ExecutionResult.model_validate(payload)


def _positive_int_from_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value > 0 else default


__all__ = [
    "ExecutorClient",
    "ExecutorClientError",
    "ExecutorHTTPClient",
    "ExecutorHTTPClientConfig",
]
