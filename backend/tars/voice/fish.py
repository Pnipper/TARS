"""Fish Audio streaming TTS driver.

``POST https://api.fish.audio/v1/tts`` with a JSON body, ``model`` header and
``format: pcm``. The response body streams raw PCM as it is generated, which we
forward straight to the player, so playback starts before synthesis finishes.
"""
from __future__ import annotations

import logging
from collections.abc import AsyncIterator

import httpx

from ..config import Env, VoiceProfile
from .tts_base import TTSDriver, TTSError

log = logging.getLogger("tars.tts.fish")

FISH_TTS_URL = "https://api.fish.audio/v1/tts"
FISH_RATE = 44100


class FishAudioTTS(TTSDriver):
    name = "fish"
    is_cloud = True

    def __init__(self, env: Env):
        self.env = env
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=4.0))

    def available(self) -> bool:
        return self.env.fish_configured

    def sample_rate(self, voice: VoiceProfile) -> int:
        return FISH_RATE

    def _reference_id(self, voice: VoiceProfile) -> str:
        return voice.model_id or self.env.fish_model_id

    async def synthesize(self, text: str, voice: VoiceProfile, speed: float) -> AsyncIterator[bytes]:
        if not self.available():
            raise TTSError("FISH_AUDIO_API_KEY not set")
        body: dict = {
            "text": text,
            "format": "pcm",
            "sample_rate": FISH_RATE,
            "latency": self.env.fish_latency,
            "normalize": True,
            "prosody": {"speed": round(max(0.5, min(2.0, speed)), 2), "volume": 0},
        }
        ref = self._reference_id(voice)
        if ref:
            body["reference_id"] = ref
        headers = {
            "Authorization": f"Bearer {self.env.fish_api_key}",
            "Content-Type": "application/json",
            "model": self.env.fish_backend,
        }
        carry = b""
        try:
            async with self._client.stream("POST", FISH_TTS_URL, json=body, headers=headers) as r:
                if r.status_code >= 400:
                    detail = (await r.aread()).decode("utf-8", "replace")[:300]
                    raise TTSError(f"Fish Audio HTTP {r.status_code}: {detail}")
                async for chunk in r.aiter_bytes():
                    data = carry + chunk
                    cut = len(data) - (len(data) % 2)      # keep 16-bit frames aligned
                    carry = data[cut:]
                    if cut:
                        yield data[:cut]
        except httpx.HTTPError as exc:
            raise TTSError(f"Fish Audio: {type(exc).__name__}: {exc}") from exc

    async def list_models(self, self_only: bool = True) -> list[dict]:
        """Helper for the CONFIG UI: list your Fish voice models."""
        if not self.available():
            return []
        r = await self._client.get(
            "https://api.fish.audio/model",
            params={"self": str(self_only).lower(), "page_size": 50},
            headers={"Authorization": f"Bearer {self.env.fish_api_key}"},
        )
        r.raise_for_status()
        return [{"id": m.get("_id"), "title": m.get("title")} for m in r.json().get("items", [])]

    async def aclose(self) -> None:
        await self._client.aclose()
