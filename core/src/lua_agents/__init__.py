"""LLM client — uses the same Ollama env vars as the rest of skebot."""

from __future__ import annotations

import os
import httpx


OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5-coder:7b")
OLLAMA_NUM_CTX = int(os.getenv("OLLAMA_NUM_CTX", "4096"))
OLLAMA_NUM_PREDICT = int(os.getenv("OLLAMA_NUM_PREDICT", "1024"))


class LLMClient:
    """Thin Ollama wrapper. Shares env config with skebot services."""

    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
    ):
        self.base_url = (base_url or OLLAMA_URL).rstrip("/")
        self.model = model or OLLAMA_MODEL
        self._client = httpx.Client(timeout=120.0)

    def generate(
        self,
        prompt: str,
        system: str = "",
        temperature: float = 0.2,
    ) -> str:
        """Single-shot completion, returns text."""
        body: dict = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": OLLAMA_NUM_PREDICT,
                "num_ctx": OLLAMA_NUM_CTX,
            },
        }
        if system:
            body["system"] = system

        resp = self._client.post(f"{self.base_url}/api/generate", json=body)
        resp.raise_for_status()
        return resp.json().get("response", "")

    def is_available(self) -> bool:
        try:
            resp = self._client.get(f"{self.base_url}/api/tags")
            models = [m["name"] for m in resp.json().get("models", [])]
            return any(self.model in m for m in models)
        except Exception:
            return False
