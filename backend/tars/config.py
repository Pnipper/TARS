"""Configuration.

Two layers, deliberately separate:

* ``Env``      — secrets + endpoints, read from ``.env``. Never persisted to disk by
                 TARS, never sent to the HUD.
* ``Settings`` — user preferences (mode, theme, dials, voice profiles...). Persisted
                 to ``<data_dir>/settings.json`` and mirrored live to the HUD.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    def load_dotenv(*_a, **_k):  # type: ignore
        return False

log = logging.getLogger("tars.config")

REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env")

BrainMode = Literal["AUTO", "ONLINE", "LOCAL"]
Brain = Literal["cloud", "local"]
VoiceEngine = Literal["fish", "piper"]


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


@dataclass(frozen=True)
class Env:
    fish_api_key: str = field(default_factory=lambda: _env("FISH_AUDIO_API_KEY"))
    fish_model_id: str = field(default_factory=lambda: _env("FISH_AUDIO_TARS_MODEL_ID"))
    fish_backend: str = field(default_factory=lambda: _env("FISH_AUDIO_BACKEND", "s2.1-pro-free"))
    fish_latency: str = field(default_factory=lambda: _env("FISH_AUDIO_LATENCY", "balanced"))

    piper_bin: str = field(default_factory=lambda: _env("PIPER_BIN", "piper"))
    piper_model: str = field(default_factory=lambda: _env("PIPER_MODEL"))
    piper_raw_flag: str = field(default_factory=lambda: _env("PIPER_RAW_FLAG", "--output-raw"))
    piper_length_flag: str = field(default_factory=lambda: _env("PIPER_LENGTH_FLAG", "--length-scale"))

    cloud_base_url: str = field(default_factory=lambda: _env("CLOUD_LLM_BASE_URL", "https://api.openai.com/v1"))
    cloud_api_key: str = field(default_factory=lambda: _env("CLOUD_LLM_API_KEY"))
    cloud_model: str = field(default_factory=lambda: _env("CLOUD_LLM_MODEL", "gpt-4o"))

    local_base_url: str = field(default_factory=lambda: _env("LOCAL_LLM_BASE_URL", "http://127.0.0.1:11434/v1"))
    local_api_key: str = field(default_factory=lambda: _env("LOCAL_LLM_API_KEY", "local"))
    local_model: str = field(default_factory=lambda: _env("LOCAL_LLM_MODEL", "dolphin3"))

    # Voice input (Phase 2)
    stt_model: str = field(default_factory=lambda: _env("TARS_STT_MODEL", "small.en"))
    stt_device: str = field(default_factory=lambda: _env("TARS_STT_DEVICE", "auto"))
    stt_compute: str = field(default_factory=lambda: _env("TARS_STT_COMPUTE", "int8"))
    wakeword_model: str = field(default_factory=lambda: _env("TARS_WAKEWORD_MODEL"))
    vad_model: str = field(default_factory=lambda: _env("TARS_VAD_MODEL"))

    host: str = field(default_factory=lambda: _env("TARS_HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: int(_env("TARS_PORT", "8765")))
    session_token: str = field(default_factory=lambda: _env("TARS_SESSION_TOKEN"))
    data_dir: Path = field(default_factory=lambda: Path(_env("TARS_DATA_DIR") or REPO_ROOT / ".tars-data"))

    @property
    def fish_configured(self) -> bool:
        return bool(self.fish_api_key)

    @property
    def piper_configured(self) -> bool:
        return bool(self.piper_model)


# ─────────────────────────── persisted user settings ────────────────────────────


class Personality(BaseModel):
    humor: int = Field(75, ge=0, le=100)       # TARS canon: 75%
    honesty: int = Field(90, ge=0, le=100)     # TARS canon: 90%
    verbosity: int = Field(35, ge=0, le=100)   # 0 = terse, 100 = detailed


class VoiceProfile(BaseModel):
    id: str
    name: str
    engine: VoiceEngine
    model_id: str = ""            # Fish reference_id, or Piper .onnx path ("" = use .env default)
    speed: float = Field(1.0, ge=0.5, le=2.0)
    pitch: float = Field(1.0, ge=0.75, le=1.33)
    volume: float = Field(1.0, ge=0.0, le=1.5)
    radio_fx: bool = False


class Theme(BaseModel):
    preset: str = "deep-space-cyan"   # classic-mono | deep-space-cyan | tactical-amber | high-contrast-light | stealth
    accent_override: str | None = None
    scanlines: bool = True
    grid: bool = True
    density: Literal["compact", "comfortable"] = "comfortable"


class VoiceInput(BaseModel):
    """How TARS listens (Phase 2)."""
    enabled: bool = True
    # phrase: say "Hey TARS ..." (Whisper hears it) · model: openWakeWord file in .env
    # ptt: only listen after the push-to-talk hotkey (Ctrl+Shift+Space)
    wake_mode: Literal["phrase", "model", "ptt"] = "phrase"
    wake_words: list[str] = Field(default_factory=lambda: ["tars"])
    command_window_s: float = Field(6.0, ge=2.0, le=30.0)    # after the wake word / hotkey
    follow_up_s: float = Field(6.0, ge=0.0, le=30.0)         # after a spoken reply; 0 = off
    barge_in: bool = False                                    # talk over TARS (use a headset)
    vad_threshold: float = Field(0.5, ge=0.1, le=0.95)
    end_silence_ms: int = Field(700, ge=300, le=3000)
    wake_threshold: float = Field(0.5, ge=0.1, le=0.95)
    input_device: str = ""                                    # "" = system default


def _default_voices() -> list[VoiceProfile]:
    return [
        VoiceProfile(id="tars-fish", name="TARS [FISH AUDIO]", engine="fish"),
        VoiceProfile(id="tars-fish-comms", name="TARS COMMS [FISH]", engine="fish", radio_fx=True),
        VoiceProfile(id="tars-local", name="TARS [LOCAL PIPER]", engine="piper"),
    ]


class Settings(BaseModel):
    mode: BrainMode = "AUTO"
    theme: Theme = Field(default_factory=Theme)
    personality: Personality = Field(default_factory=Personality)
    voices: list[VoiceProfile] = Field(default_factory=_default_voices)
    active_voice_id: str = "tars-fish"
    offline_voice_id: str = "tars-local"     # used whenever Fish can't/mustn't be used
    speak_replies: bool = True
    mic_muted: bool = False
    voice_input: VoiceInput = Field(default_factory=VoiceInput)
    history_limit: int = Field(40, ge=4, le=400)
    enabled_plugins: list[str] = Field(
        default_factory=lambda: ["stt_wakeword", "email", "diagnostics", "home", "calendar", "bots"]
    )

    def voice(self, voice_id: str | None) -> VoiceProfile | None:
        return next((v for v in self.voices if v.id == voice_id), None)


class SettingsStore:
    """Thread-safe load/patch/save of ``settings.json``."""

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self.settings = self._load()

    def _load(self) -> Settings:
        if self.path.exists():
            try:
                return Settings.model_validate_json(self.path.read_text("utf-8"))
            except (ValidationError, ValueError) as exc:
                log.warning("settings.json invalid (%s) — backing up and using defaults", exc)
                self.path.rename(self.path.with_suffix(".bad.json"))
        return Settings()

    def save(self) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(self.settings.model_dump_json(indent=2), "utf-8")
            tmp.replace(self.path)

    def patch(self, data: dict) -> Settings:
        """Deep-merge ``data`` into current settings, validate, persist."""
        with self._lock:
            merged = _deep_merge(self.settings.model_dump(), data)
            self.settings = Settings.model_validate(merged)
        self.save()
        return self.settings


def _deep_merge(base: dict, patch: dict) -> dict:
    out = dict(base)
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def dumps(obj) -> str:
    return json.dumps(obj, separators=(",", ":"), default=str)
