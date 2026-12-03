"""Per-voice audio post-processing: volume, pitch, radio/intercom filter.

Pitch is done by resampling (which also changes tempo); ``SpeechEngine``
compensates by asking the TTS engine for ``speed / pitch`` so the perceived
tempo still matches the speed slider.
"""
from __future__ import annotations

import numpy as np

try:
    from scipy.signal import butter, lfilter, lfilter_zi
except ImportError:  # radio FX simply disabled without scipy
    butter = None  # type: ignore


class VoiceFX:
    """Stateful per-utterance processor (filter state carries across chunks)."""

    def __init__(self, in_rate: int, out_rate: int, pitch: float, volume: float, radio: bool):
        self.in_rate = in_rate
        self.out_rate = out_rate
        self.pitch = pitch
        self.volume = volume
        self.radio = radio and butter is not None
        self._ratio = in_rate * pitch / out_rate   # source samples consumed per output sample
        self._phase = 0.0
        self._tail = np.zeros(0, dtype=np.float32)
        if self.radio:
            nyq = out_rate / 2
            self._b, self._a = butter(4, [300 / nyq, 3400 / nyq], btype="band")
            self._zi = lfilter_zi(self._b, self._a) * 0.0

    def process(self, pcm: bytes) -> np.ndarray:
        x = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        x = self._resample(x)
        if self.radio and x.size:
            x, self._zi = lfilter(self._b, self._a, x, zi=self._zi)
            x = np.tanh(x * 2.2) * 0.75                      # light saturation
            x += np.random.normal(0, 0.004, x.size).astype(np.float32)  # faint hiss
        x = np.clip(x * self.volume, -1.0, 1.0)
        return x.astype(np.float32)

    def _resample(self, x: np.ndarray) -> np.ndarray:
        if abs(self._ratio - 1.0) < 1e-6:
            return x
        src = np.concatenate([self._tail, x])
        if src.size < 2:
            self._tail = src
            return np.zeros(0, dtype=np.float32)
        positions = np.arange(self._phase, src.size - 1, self._ratio)
        out = np.interp(positions, np.arange(src.size), src).astype(np.float32)
        next_pos = positions[-1] + self._ratio if positions.size else self._phase
        keep_from = int(next_pos)
        self._phase = next_pos - keep_from
        self._tail = src[keep_from:]
        return out
