"""Voice activity detection on 16 kHz mono float32 frames of 512 samples.

* ``SileroVAD``  — the silero-vad ONNX model run with onnxruntime (v4 and v5
  model formats). The model file ships inside faster-whisper / openWakeWord,
  or can be pointed to with TARS_VAD_MODEL.
* ``EnergyVAD``  — dependency-free fallback with an adaptive noise floor. Less
  accurate in noisy rooms, but always available.

Both return a speech probability in [0, 1] per frame.
"""
from __future__ import annotations

import importlib.util
import logging
from pathlib import Path

import numpy as np

log = logging.getLogger("tars.stt.vad")

SAMPLE_RATE = 16_000
FRAME = 512          # 32 ms — the frame size silero-vad expects at 16 kHz


class EnergyVAD:
    name = "energy"

    def __init__(self, ratio: float = 3.0, floor: float = 0.004):
        self.ratio = ratio
        self.floor = floor
        self.noise = 0.01

    def __call__(self, frame: np.ndarray) -> float:
        rms = float(np.sqrt(np.mean(np.square(frame), dtype=np.float64))) if frame.size else 0.0
        threshold = max(self.noise * self.ratio, self.floor)
        prob = float(np.clip((rms - self.noise) / max(threshold - self.noise, 1e-6), 0.0, 1.0))
        if prob < 0.5:   # only learn the noise floor from non-speech
            self.noise = 0.95 * self.noise + 0.05 * max(rms, 1e-4)
        return prob

    def reset(self) -> None:
        pass


class SileroVAD:
    name = "silero"
    _CONTEXT = 64    # v5 wants the last 64 samples of the previous frame prepended

    def __init__(self, path: Path):
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 1
        self.session = ort.InferenceSession(str(path), sess_options=opts, providers=["CPUExecutionProvider"])
        names = {i.name for i in self.session.get_inputs()}
        if {"input", "state", "sr"} <= names:
            self.version = 5
        elif {"input", "h", "c", "sr"} <= names:
            self.version = 4
        else:
            raise ValueError(f"unknown silero-vad model inputs: {sorted(names)}")
        self.path = path
        self.reset()

    def reset(self) -> None:
        self._state = np.zeros((2, 1, 128), dtype=np.float32)
        self._h = np.zeros((2, 1, 64), dtype=np.float32)
        self._c = np.zeros((2, 1, 64), dtype=np.float32)
        self._context = np.zeros((1, self._CONTEXT), dtype=np.float32)

    def __call__(self, frame: np.ndarray) -> float:
        x = frame.astype(np.float32, copy=False).reshape(1, -1)
        sr = np.array(SAMPLE_RATE, dtype=np.int64)
        if self.version == 5:
            inp = np.concatenate([self._context, x], axis=1)
            out, self._state = self.session.run(None, {"input": inp, "state": self._state, "sr": sr})
            self._context = x[:, -self._CONTEXT:]
        else:
            out, self._h, self._c = self.session.run(None, {"input": x, "h": self._h, "c": self._c, "sr": sr})
        return float(np.asarray(out).reshape(-1)[0])


def _candidate_models(explicit: str) -> list[Path]:
    paths: list[Path] = []
    if explicit:
        paths.append(Path(explicit))
    for pkg, sub in (("faster_whisper", "assets"), ("openwakeword", "resources/models")):
        spec = importlib.util.find_spec(pkg)
        if spec and spec.submodule_search_locations:
            base = Path(list(spec.submodule_search_locations)[0]) / sub
            paths.extend(sorted(base.glob("silero_vad*.onnx")))
    return paths


def load_vad(explicit_path: str = "") -> EnergyVAD | SileroVAD:
    for path in _candidate_models(explicit_path):
        if not path.is_file():
            continue
        try:
            vad = SileroVAD(path)
            vad(np.zeros(FRAME, dtype=np.float32))   # smoke test
            vad.reset()
            log.info("VAD: silero v%s (%s)", vad.version, path.name)
            return vad
        except Exception as exc:
            log.info("VAD: skipping %s (%s)", path.name, exc)
    log.info("VAD: no silero model found, using the energy detector")
    return EnergyVAD()
