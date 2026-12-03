"""Piper local neural TTS driver (offline fallback).

Runs the ``piper`` CLI as a subprocess with raw PCM on stdout. Fully offline.
Typical first-audio latency is well under 200 ms on a modern CPU for a
"medium" voice.
"""
from __future__ import annotations

import asyncio
import json
import logging
import shutil
from collections.abc import AsyncIterator
from pathlib import Path

from ..config import Env, VoiceProfile
from .tts_base import TTSDriver, TTSError

log = logging.getLogger("tars.tts.piper")


class PiperTTS(TTSDriver):
    name = "piper"
    is_cloud = False

    def __init__(self, env: Env):
        self.env = env
        self._rates: dict[str, int] = {}

    def _model(self, voice: VoiceProfile) -> str:
        return voice.model_id if voice.engine == "piper" and voice.model_id else self.env.piper_model

    def available(self) -> bool:
        model = self.env.piper_model
        return bool(model) and Path(model).exists() and shutil.which(self.env.piper_bin) is not None

    def sample_rate(self, voice: VoiceProfile) -> int:
        model = self._model(voice)
        if model not in self._rates:
            rate = 22050
            cfg = Path(model + ".json")
            try:
                rate = int(json.loads(cfg.read_text("utf-8"))["audio"]["sample_rate"])
            except (OSError, KeyError, ValueError):
                log.debug("no sample_rate in %s, assuming 22050", cfg)
            self._rates[model] = rate
        return self._rates[model]

    async def synthesize(self, text: str, voice: VoiceProfile, speed: float) -> AsyncIterator[bytes]:
        model = self._model(voice)
        if not model:
            raise TTSError("PIPER_MODEL not set")
        length_scale = 1.0 / max(0.5, min(2.0, speed))
        cmd = [self.env.piper_bin, "--model", model, self.env.piper_raw_flag,
               self.env.piper_length_flag, f"{length_scale:.3f}"]
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE)
        except FileNotFoundError as exc:
            raise TTSError(f"piper not found: {self.env.piper_bin}") from exc

        assert proc.stdin and proc.stdout
        proc.stdin.write(text.replace("\n", " ").encode("utf-8") + b"\n")
        await proc.stdin.drain()
        proc.stdin.close()

        carry = b""
        try:
            while True:
                chunk = await proc.stdout.read(4096)
                if not chunk:
                    break
                data = carry + chunk
                cut = len(data) - (len(data) % 2)
                carry = data[cut:]
                if cut:
                    yield data[:cut]
            rc = await proc.wait()
            if rc != 0:
                err = (await proc.stderr.read()).decode("utf-8", "replace")[-300:] if proc.stderr else ""
                raise TTSError(f"piper exited {rc}: {err}")
        finally:
            if proc.returncode is None:
                proc.kill()
