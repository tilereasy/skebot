from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from pydantic import BaseModel, ConfigDict

from skebot_core.llm_adapter import (
    GenerationSettings,
    LLMJSONValidationError,
    OllamaAdapterConfig,
    OllamaLLMAdapter,
)


class ResponsePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: str


class MockOllamaHandler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        content_length = int(self.headers["Content-Length"])
        body = self.rfile.read(content_length).decode("utf-8")
        self.server.requests.append(json.loads(body))  # type: ignore[attr-defined]

        if not self.server.responses:  # type: ignore[attr-defined]
            self.send_error(500, "No more mock responses configured")
            return

        response = self.server.responses.pop(0)  # type: ignore[attr-defined]
        encoded = json.dumps(response).encode("utf-8")

        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
        return


class MockOllamaServer:
    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), MockOllamaHandler)
        self._httpd.responses = list(responses)  # type: ignore[attr-defined]
        self._httpd.requests = []  # type: ignore[attr-defined]
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)

    @property
    def base_url(self) -> str:
        host, port = self._httpd.server_address
        return f"http://{host}:{port}"

    @property
    def requests(self) -> list[dict[str, Any]]:
        return self._httpd.requests  # type: ignore[attr-defined]

    def __enter__(self) -> MockOllamaServer:
        self._thread.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()
        self._thread.join(timeout=2)


class OllamaLLMAdapterTest(unittest.TestCase):
    def build_adapter(self, base_url: str) -> OllamaLLMAdapter:
        return OllamaLLMAdapter(
            OllamaAdapterConfig(
                base_url=base_url,
                model="demo-model",
                num_ctx=4096,
                num_predict=128,
                num_batch=1,
                request_timeout_seconds=5,
            )
        )

    def test_generate_text_uses_single_generate_endpoint_and_logs_template_id(self) -> None:
        with MockOllamaServer([{"response": "hello from model"}]) as server:
            adapter = self.build_adapter(server.base_url)
            settings = GenerationSettings(prompt_template_id="contract-builder.v1")

            with self.assertLogs("skebot_core.llm_adapter", level="INFO") as captured:
                result = adapter.generate_text("Say hello", settings)

        self.assertEqual(result, "hello from model")
        self.assertEqual(len(server.requests), 1)
        self.assertEqual(server.requests[0]["model"], "demo-model")
        self.assertEqual(server.requests[0]["prompt"], "Say hello")
        self.assertFalse(server.requests[0]["stream"])
        self.assertIn("contract-builder.v1", "\n".join(captured.output))
        self.assertNotIn("Say hello", "\n".join(captured.output))

    def test_generate_code_strips_markdown_fences(self) -> None:
        with MockOllamaServer([{"response": "```lua\nreturn 42\n```"}]) as server:
            adapter = self.build_adapter(server.base_url)
            settings = GenerationSettings(prompt_template_id="coder.v1")

            result = adapter.generate_code("Write Lua code that returns 42", settings)

        self.assertEqual(result, "return 42")
        self.assertIn("Return only executable code", server.requests[0]["prompt"])

    def test_generate_json_retries_after_invalid_json(self) -> None:
        with MockOllamaServer(
            [
                {"response": '{"value": "broken"'},
                {"response": '{"value": "fixed"}'},
            ]
        ) as server:
            adapter = self.build_adapter(server.base_url)
            settings = GenerationSettings(prompt_template_id="reviewer.v1", json_retries=2)

            result = adapter.generate_json("Return the result payload", ResponsePayload, settings)

        self.assertEqual(result.value, "fixed")
        self.assertEqual(len(server.requests), 2)
        self.assertIsInstance(server.requests[0]["format"], dict)
        self.assertEqual(server.requests[0]["format"]["type"], "object")
        self.assertIn("The previous response was invalid", server.requests[1]["prompt"])

    def test_generate_json_retries_after_schema_validation_failure(self) -> None:
        with MockOllamaServer(
            [
                {"response": '{"unexpected": "field"}'},
                {"response": '{"value": "validated"}'},
            ]
        ) as server:
            adapter = self.build_adapter(server.base_url)
            settings = GenerationSettings(prompt_template_id="tester.v1", json_retries=1)

            result = adapter.generate_json("Return the validated payload", ResponsePayload, settings)

        self.assertEqual(result.value, "validated")
        self.assertEqual(len(server.requests), 2)

    def test_generate_json_raises_after_retry_budget_is_exhausted(self) -> None:
        with MockOllamaServer(
            [
                {"response": "not json"},
                {"response": "still not json"},
            ]
        ) as server:
            adapter = self.build_adapter(server.base_url)
            settings = GenerationSettings(prompt_template_id="planner.v1", json_retries=1)

            with self.assertRaises(LLMJSONValidationError):
                adapter.generate_json("Return valid JSON", ResponsePayload, settings)

        self.assertEqual(len(server.requests), 2)


if __name__ == "__main__":
    unittest.main()
