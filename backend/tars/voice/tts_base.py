"""TTS driver interface.

Every driver yields raw **16-bit signed little-endian mono PCM** at
``sample_rate``. The player handles resampling and FX, so drivers stay dumb.
To add Kokoro, ElevenLabs, etc., subclass ``TTSDriver`` and register it in
``SpeechEngine.drivers``.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator

from ..config import VoiceProfile


class TTSError(RuntimeError):
    pass


class TTSDriver(ABC):
    name: str = "base"
    #: True if this engine sends text off the machine. Private turns never use it.
    is_cloud: bool = False

    @abstractmethod
    def available(self) -> bool:
        """Configured and plausibly usable right now (no network call)."""

    @abstractmethod
    def sample_rate(self, voice: VoiceProfile) -> int: ...

    @abstractmethod
    def synthesize(self, text: str, voice: VoiceProfile, speed: float) -> AsyncIterator[bytes]:
        """Yield PCM chunks as soon as they are available."""
