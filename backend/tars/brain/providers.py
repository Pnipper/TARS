"""OpenAI-compatible streaming chat client.

Both brains speak the same wire protocol (``POST {base}/chat/completions`` with
``stream: true``), so Ollama, LM Studio, llama.cpp-server, OpenAI, OpenRouter and
Anthropic's OpenAI-compatible endpoint all work through this one class.
"""
from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from urllib.parse import urlparse

import httpx

log = logging.getLogger("tars.brain")


class ProviderError(RuntimeError):
    pass


class ChatProvider:
    def __init__(self, name: str, base_url: str, api_key: str, model: str,
                 connect_timeout: float = 4.0, read_timeout: float = 120.0):
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self._timeout = httpx.Timeout(read_timeout, connect=connect_timeout)
        self._client = httpx.AsyncClient(timeout=self._timeout)

    @property
    def host(self) -> tuple[str, int]:
        u = urlparse(self.base_url)
        return u.hostname or "localhost", u.port or (443 if u.scheme == "https" else 80)

    def _headers(self) -> dict[str, str]:
        h = {"Content-Type": "application/json"}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

    async def ping(self, timeout: float = 1.5) -> bool:
        """Cheap health check: GET /models."""
        try:
            r = await self._client.get(f"{self.base_url}/models", headers=self._headers(), timeout=timeout)
            return r.status_code < 500
        except httpx.HTTPError:
            return False

    async def stream(self, messages: list[dict], temperature: float = 0.7,
                     max_tokens: int | None = None) -> AsyncIterator[str]:
        body: dict = {"model": self.model, "messages": messages, "stream": True, "temperature": temperature}
        if max_tokens:
            body["max_tokens"] = max_tokens
        url = f"{self.base_url}/chat/completions"
        try:
            async with self._client.stream("POST", url, headers=self._headers(), json=body) as r:
                if r.status_code >= 400:
                    detail = (await r.aread()).decode("utf-8", "replace")[:300]
                    raise ProviderError(f"{self.name}: HTTP {r.status_code} {detail}")
                async for line in r.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    text = delta.get("content")
                    if text:
                        yield text
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.name}: {type(exc).__name__}: {exc}") from exc

    async def aclose(self) -> None:
        await self._client.aclose()
