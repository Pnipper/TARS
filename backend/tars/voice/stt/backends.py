"""Hardware and model adapters for voice input. Each import is optional and
checked by ``missing_packages()`` so TARS still starts without them.

* ``MicStream``          sounddevice input → 16 kHz mono float32 frames of 512
* ``WhisperTranscriber`` faster-whisper, loaded lazily in a worker thread
* ``WakeWordModel``      openWakeWord, for a trained "hey TARS" model file
"""
from __future__ import annotations

import asyncio
import importlib.util
import logging
from collections.abc import AsyncIterator, Callable

import numpy as np

from .vad import FRAME, SAMPLE_RATE

log = logging.getLogger("tars.stt")


def missing_packages() -> list[str]:
    missing = []
    for mod, pkg in (("faster_whisper", "faster-whisper"), ("onnxruntime", "onnxruntime")):
        if importlib.util.find_spec(mod) is None:
            missing.append(pkg)
    try:
        import sounddevice  # noqa: F401  (raises OSError when PortAudio is missing)
    except Exception:
        missing.append("sounddevice")
    return missing


# ─────────────────────────────── microphone ───────────────────────────────

def list_input_devices() -> list[dict]:
    import sounddevice as sd
    out = []
    default_in = sd.default.device[0] if isinstance(sd.default.device, (list, tuple)) else sd.default.device
    for i, d in enumerate(sd.query_devices()):
        if d.get("max_input_channels", 0) > 0:
            out.append({"index": i, "name": d["name"], "default": i == default_in,
                        "samplerate": int(d.get("default_samplerate") or 0)})
    return out


def resolve_device(spec: str) -> int | None:
    """"" → default device; a number → that index; text → first input whose name contains it."""
    spec = (spec or "").strip()
    if not spec:
        return None
    if spec.isdigit():
        return int(spec)
    for d in list_input_devices():
        if spec.lower() in d["name"].lower():
            return d["index"]
    log.warning("mic %r not found, using the default input", spec)
    return None


class MicStream:
    """Opens the mic at 16 kHz if the device allows it, otherwise at its own
    rate with a light resampler. Frames are handed to the event loop."""

    def __init__(self, device: int | None, on_level: Callable[[float], None] | None = None):
        self.device = device
        self.on_level = on_level
        self._stream = None
        self._queue: asyncio.Queue[np.ndarray] = asyncio.Queue(maxsize=200)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._carry = np.zeros(0, dtype=np.float32)
        self._rate = SAMPLE_RATE
        self._level_tick = 0

    def start(self) -> None:
        import sounddevice as sd
        self._loop = asyncio.get_running_loop()
        try:
            self._open(sd, SAMPLE_RATE)
        except Exception as exc:
            info = sd.query_devices(self.device, "input")
            native = int(info["default_samplerate"])
            log.info("mic refused 16 kHz (%s); opening at %d Hz and resampling", exc, native)
            self._open(sd, native)

    def _open(self, sd, rate: int) -> None:
        self._rate = rate
        block = int(round(FRAME * rate / SAMPLE_RATE))
        self._stream = sd.InputStream(samplerate=rate, channels=1, dtype="float32", blocksize=block,
                                      device=self.device, callback=self._callback)
        self._stream.start()

    def _callback(self, indata, _frames, _time, status) -> None:   # audio thread
        if status:
            log.debug("mic status: %s", status)
        data = indata[:, 0].copy()
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._push, data)

    def _push(self, data: np.ndarray) -> None:                    # event loop
        if self._rate != SAMPLE_RATE:
            n = int(round(len(data) * SAMPLE_RATE / self._rate))
            data = np.interp(np.linspace(0, len(data) - 1, n), np.arange(len(data)), data).astype(np.float32)
        buf = np.concatenate([self._carry, data])
        while len(buf) >= FRAME:
            frame, buf = buf[:FRAME], buf[FRAME:]
            if self._queue.full():
                self._queue.get_nowait()        # drop the oldest rather than lag behind
            self._queue.put_nowait(frame)
            self._level_tick += 1
            if self.on_level and self._level_tick % 2 == 0:
                rms = float(np.sqrt(np.mean(frame * frame)))
                self.on_level(min(1.0, rms * 8))
        self._carry = buf

    async def frames(self) -> AsyncIterator[np.ndarray]:
        while True:
            yield await self._queue.get()

    def stop(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                log.exception("mic close failed")
            self._stream = None
        if self.on_level:
            self.on_level(0.0)


# ─────────────────────────────── speech-to-text ───────────────────────────

class WhisperTranscriber:
    def __init__(self, model: str = "small.en", device: str = "auto", compute_type: str = "int8"):
        self.model_name, self.device, self.compute_type = model, device, compute_type
        self._model = None
        self._lock = asyncio.Lock()

    @property
    def loaded(self) -> bool:
        return self._model is not None

    async def load(self) -> None:
        async with self._lock:
            if self._model is None:
                self._model = await asyncio.to_thread(self._load_sync)

    def _load_sync(self):
        from faster_whisper import WhisperModel
        try:
            return WhisperModel(self.model_name, device=self.device, compute_type=self.compute_type)
        except Exception as exc:
            if self.device == "cpu":
                raise
            log.warning("Whisper on %s failed (%s); using CPU", self.device, exc)
            return WhisperModel(self.model_name, device="cpu", compute_type="int8")

    async def __call__(self, audio: np.ndarray) -> str:
        await self.load()
        return await asyncio.to_thread(self._run, audio)

    def _run(self, audio: np.ndarray) -> str:
        lang = "en" if self.model_name.endswith(".en") else None
        segments, _info = self._model.transcribe(
            audio, language=lang, beam_size=1, vad_filter=False,
            condition_on_previous_text=False, without_timestamps=True)
        return " ".join(s.text.strip() for s in segments).strip()


# ─────────────────────────────── wake-word model ──────────────────────────

class WakeWordModel:
    """openWakeWord with one model (e.g. a trained ``hey_tars.onnx``, or a
    built-in name like ``hey_jarvis``). Scores every 80 ms."""

    CHUNK = 1280

    def __init__(self, model: str, threshold: Callable[[], float]):
        from openwakeword.model import Model
        kwargs = {"wakeword_models": [model]}
        if model.endswith(".onnx"):
            kwargs["inference_framework"] = "onnx"
        self._model = Model(**kwargs)
        self._threshold = threshold
        self._buf = np.zeros(0, dtype=np.int16)
        self._cooldown = 0

    def __call__(self, frame: np.ndarray) -> bool:
        pcm = (np.clip(frame, -1, 1) * 32767).astype(np.int16)
        self._buf = np.concatenate([self._buf, pcm])
        hit = False
        while len(self._buf) >= self.CHUNK:
            chunk, self._buf = self._buf[:self.CHUNK], self._buf[self.CHUNK:]
            scores = self._model.predict(chunk)
            if self._cooldown > 0:
                self._cooldown -= 1
                continue
            if scores and max(scores.values()) >= self._threshold():
                hit = True
                self._cooldown = 12          # ~1 s, so one "hey TARS" fires once
        return hit
