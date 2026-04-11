"""Unified adapter for local LLM access through Ollama."""

from __future__ import annotations

import json
import logging
import os
import re
from json import JSONDecodeError
from typing import Any, Protocol, TypeVar
from urllib import error, request

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, TypeAdapter, ValidationError


logger = logging.getLogger(__name__)

JsonResultT = TypeVar("JsonResultT")

CODE_BLOCK_RE = re.compile(r"```[a-zA-Z0-9_-]*\s*(.*?)```", re.DOTALL)

JSON_PROMPT_PREFIX = (
    "Return exactly one valid JSON value that matches the provided schema. "
    "Do not include markdown fences, explanations, or comments."
)

JSON_REPAIR_PROMPT_TEMPLATE = (
    "The previous response was invalid. Return exactly one valid JSON value that matches the schema.\n"
    "Validation error:\n"
    "{error}\n\n"
    "JSON schema:\n"
    "{schema}\n\n"
    "Original task:\n"
    "{task}\n\n"
    "Previous invalid response:\n"
    "{response}"
)

CODE_PROMPT_PREFIX = (
    "Return only executable code. Do not add markdown fences, explanations, or prose."
)


class LLMAdapterError(RuntimeError):
    """Base adapter error."""


class LLMRequestError(LLMAdapterError):
    """Raised when Ollama cannot be reached or returns an invalid envelope."""


class LLMJSONValidationError(LLMAdapterError):
    """Raised when JSON generation cannot be validated after retries."""


class OllamaGenerateResponse(BaseModel):
    """Minimal response envelope returned by Ollama /api/generate."""

    model_config = ConfigDict(extra="allow")

    response: str


class OllamaAdapterConfig(BaseModel):
    """Runtime configuration for the Ollama adapter."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    base_url: str = "http://host.docker.internal:11434"
    model: str = "qwen2.5-coder:3b"
    num_ctx: PositiveInt = 4096
    num_predict: PositiveInt = 256
    num_batch: PositiveInt = 1
    request_timeout_seconds: PositiveInt = 120

    @classmethod
    def from_env(cls) -> OllamaAdapterConfig:
        base_url = os.getenv("LLM_SERVER_URL") or os.getenv("OLLAMA_URL") or cls.model_fields["base_url"].default
        model = os.getenv("OLLAMA_MODEL") or cls.model_fields["model"].default
        num_ctx = _safe_positive_int(os.getenv("OLLAMA_NUM_CTX"), cls.model_fields["num_ctx"].default)
        num_predict = _safe_positive_int(
            os.getenv("OLLAMA_NUM_PREDICT"),
            cls.model_fields["num_predict"].default,
        )
        num_batch = _safe_positive_int(os.getenv("OLLAMA_NUM_BATCH"), cls.model_fields["num_batch"].default)

        return cls(
            base_url=base_url,
            model=model,
            num_ctx=num_ctx,
            num_predict=num_predict,
            num_batch=num_batch,
        )


class GenerationSettings(BaseModel):
    """Per-request generation settings shared by all agent roles."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    prompt_template_id: str = Field(min_length=1)
    temperature: float | None = Field(default=0.0, ge=0.0)
    num_predict: PositiveInt | None = None
    num_ctx: PositiveInt | None = None
    num_batch: PositiveInt | None = None
    stop: list[str] = Field(default_factory=list)
    request_timeout_seconds: PositiveInt | None = None
    json_retries: int = Field(default=2, ge=0, le=2)
    log_prompt: bool = False


class LLMAdapter(Protocol):
    """Single interface used by all agents."""

    def generate_text(self, prompt: str, settings: GenerationSettings) -> str:
        """Generate plain text."""

    def generate_json(
        self,
        prompt: str,
        schema: type[JsonResultT] | TypeAdapter[JsonResultT],
        settings: GenerationSettings,
    ) -> JsonResultT:
        """Generate validated structured output."""

    def generate_code(self, prompt: str, settings: GenerationSettings) -> str:
        """Generate code only."""


class OllamaLLMAdapter:
    """Unified adapter over the Ollama native generate endpoint."""

    def __init__(self, config: OllamaAdapterConfig | None = None) -> None:
        self._config = config or OllamaAdapterConfig.from_env()

    @property
    def config(self) -> OllamaAdapterConfig:
        return self._config

    @classmethod
    def from_env(cls) -> OllamaLLMAdapter:
        return cls(OllamaAdapterConfig.from_env())

    def generate_text(self, prompt: str, settings: GenerationSettings) -> str:
        return self._generate(
            prompt=prompt,
            settings=settings,
            kind="text",
        ).strip()

    def generate_json(
        self,
        prompt: str,
        schema: type[JsonResultT] | TypeAdapter[JsonResultT],
        settings: GenerationSettings,
    ) -> JsonResultT:
        adapter = _ensure_type_adapter(schema)
        response_format: str | dict[str, Any] = adapter.json_schema()
        schema_json = json.dumps(response_format, ensure_ascii=False, sort_keys=True)
        base_prompt = self._build_json_prompt(prompt, schema_json)

        last_error: Exception | None = None
        previous_response = ""
        total_attempts = settings.json_retries + 1

        for attempt in range(1, total_attempts + 1):
            current_prompt = base_prompt
            if attempt > 1:
                current_prompt = JSON_REPAIR_PROMPT_TEMPLATE.format(
                    error=str(last_error),
                    schema=schema_json,
                    task=prompt,
                    response=previous_response,
                )

            try:
                raw_response = self._generate(
                    prompt=current_prompt,
                    settings=settings,
                    kind="json",
                    response_format=response_format,
                )
            except LLMRequestError as exc:
                if isinstance(response_format, dict) and "HTTP 400" in str(exc):
                    logger.warning(
                        "llm_json_format_fallback template_id=%s model=%s reason=%s",
                        settings.prompt_template_id,
                        self._config.model,
                        exc,
                    )
                    response_format = "json"
                    raw_response = self._generate(
                        prompt=current_prompt,
                        settings=settings,
                        kind="json",
                        response_format=response_format,
                    )
                else:
                    raise
            previous_response = raw_response

            try:
                parsed = self._parse_json_response(raw_response)
                return adapter.validate_python(parsed)
            except (JSONDecodeError, ValidationError, ValueError) as exc:
                last_error = exc
                logger.warning(
                    "llm_json_validation_failed template_id=%s model=%s attempt=%s/%s error=%s",
                    settings.prompt_template_id,
                    self._config.model,
                    attempt,
                    total_attempts,
                    exc,
                )

        raise LLMJSONValidationError(
            f"Failed to produce valid JSON after {total_attempts} attempts for "
            f"template_id={settings.prompt_template_id}: {last_error}"
        )

    def generate_code(self, prompt: str, settings: GenerationSettings) -> str:
        response = self._generate(
            prompt=self._build_code_prompt(prompt),
            settings=settings,
            kind="code",
        )
        return self._strip_code_fences(response).strip()

    def _generate(
        self,
        prompt: str,
        settings: GenerationSettings,
        kind: str,
        response_format: str | dict[str, Any] | None = None,
    ) -> str:
        normalized_prompt = prompt.strip()
        if not normalized_prompt:
            raise ValueError("prompt must not be empty")

        payload = {
            "model": self._config.model,
            "prompt": normalized_prompt,
            "stream": False,
            "options": self._build_options(settings),
        }
        if response_format is not None:
            payload["format"] = response_format

        logger.info(
            "llm_generate kind=%s template_id=%s model=%s",
            kind,
            settings.prompt_template_id,
            self._config.model,
        )
        if settings.log_prompt:
            logger.debug("llm_prompt template_id=%s prompt=%s", settings.prompt_template_id, normalized_prompt)

        envelope = self._post_generate_request(
            payload,
            timeout_seconds=settings.request_timeout_seconds or self._config.request_timeout_seconds,
        )
        return envelope.response

    def _post_generate_request(
        self,
        payload: dict[str, Any],
        timeout_seconds: int,
    ) -> OllamaGenerateResponse:
        url = f"{self._config.base_url.rstrip('/')}/api/generate"
        encoded = json.dumps(payload).encode("utf-8")
        http_request = request.Request(
            url,
            data=encoded,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            with request.urlopen(http_request, timeout=timeout_seconds) as response:
                raw_body = response.read().decode("utf-8")
        except error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise LLMRequestError(
                f"Ollama request failed with HTTP {exc.code} for {url}: {body}"
            ) from exc
        except error.URLError as exc:
            raise LLMRequestError(f"Failed to reach Ollama at {url}: {exc}") from exc
        except TimeoutError as exc:
            raise LLMRequestError(f"Request to {url} timed out") from exc

        try:
            decoded = json.loads(raw_body)
        except JSONDecodeError as exc:
            raise LLMRequestError("Ollama returned a non-JSON envelope") from exc

        try:
            return OllamaGenerateResponse.model_validate(decoded)
        except ValidationError as exc:
            raise LLMRequestError("Ollama response envelope is missing the `response` field") from exc

    def _build_options(self, settings: GenerationSettings) -> dict[str, Any]:
        options: dict[str, Any] = {
            "num_ctx": settings.num_ctx or self._config.num_ctx,
            "num_predict": settings.num_predict or self._config.num_predict,
            "num_batch": settings.num_batch or self._config.num_batch,
        }
        if settings.temperature is not None:
            options["temperature"] = settings.temperature
        if settings.stop:
            options["stop"] = settings.stop
        return options

    def _build_json_prompt(self, prompt: str, schema_json: str) -> str:
        return (
            f"{JSON_PROMPT_PREFIX}\n\n"
            f"JSON schema:\n{schema_json}\n\n"
            f"Task:\n{prompt.strip()}"
        )

    def _build_code_prompt(self, prompt: str) -> str:
        return f"{CODE_PROMPT_PREFIX}\n\nTask:\n{prompt.strip()}"

    def _parse_json_response(self, response_text: str) -> Any:
        last_error: JSONDecodeError | ValueError | None = None
        for candidate in self._json_candidates(response_text):
            try:
                return json.loads(candidate)
            except JSONDecodeError as exc:
                last_error = exc

        raise ValueError(f"Unable to decode JSON from model response: {last_error}")

    def _json_candidates(self, response_text: str) -> list[str]:
        stripped = response_text.strip()
        if not stripped:
            return []

        candidates: list[str] = [stripped]
        for match in CODE_BLOCK_RE.finditer(stripped):
            candidate = match.group(1).strip()
            if candidate:
                candidates.append(candidate)

        decoder = json.JSONDecoder()
        for index, char in enumerate(stripped):
            if char not in "[{":
                continue
            try:
                _, end = decoder.raw_decode(stripped[index:])
            except JSONDecodeError:
                continue
            candidate = stripped[index : index + end].strip()
            if candidate:
                candidates.append(candidate)

        unique_candidates: list[str] = []
        seen: set[str] = set()
        for candidate in candidates:
            if candidate in seen:
                continue
            seen.add(candidate)
            unique_candidates.append(candidate)
        return unique_candidates

    def _strip_code_fences(self, response_text: str) -> str:
        match = CODE_BLOCK_RE.search(response_text.strip())
        if match:
            return match.group(1)
        return response_text


def _ensure_type_adapter(
    schema: type[JsonResultT] | TypeAdapter[JsonResultT],
) -> TypeAdapter[JsonResultT]:
    if isinstance(schema, TypeAdapter):
        return schema
    return TypeAdapter(schema)


def _safe_positive_int(value: str | None, default: int) -> int:
    if value is None:
        return default
    try:
        parsed = int(value)
    except ValueError as exc:
        raise ValueError(f"Expected a positive integer, got {value!r}") from exc
    if parsed <= 0:
        raise ValueError(f"Expected a positive integer, got {value!r}")
    return parsed


__all__ = [
    "GenerationSettings",
    "LLMAdapter",
    "LLMAdapterError",
    "LLMJSONValidationError",
    "LLMRequestError",
    "OllamaAdapterConfig",
    "OllamaLLMAdapter",
]
