"""Phase 2 voice input: mic → VAD → wake phrase / push-to-talk → Whisper."""
from .engine import Callbacks, EngineConfig, VoiceInputEngine
from .phrases import is_noise, parse_confirm, strip_wake

__all__ = ["Callbacks", "EngineConfig", "VoiceInputEngine", "is_noise", "parse_confirm", "strip_wake"]
