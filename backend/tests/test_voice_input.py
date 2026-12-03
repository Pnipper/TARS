import asyncio

import numpy as np
import pytest

from tars.voice.stt import Callbacks, EngineConfig, VoiceInputEngine, parse_confirm, strip_wake
from tars.voice.stt.phrases import is_noise
from tars.voice.stt.vad import FRAME, EnergyVAD

SPEECH, SILENCE = 1.0, 0.0


# ── phrases ─────────────────────────────────────────────────
@pytest.mark.parametrize("text,rest", [
    ("Hey TARS, what's the weather?", "what's the weather?"),
    ("TARS turn on the lights", "turn on the lights"),
    ("Okay, Tars. Set humor to 60.", "Set humor to 60."),
    ("hey tarz open my mail", "open my mail"),
    ("Hey TARS.", ""),
    ("Hey Taurus what time is it", "what time is it"),
])
def test_strip_wake_matches(text, rest):
    assert strip_wake(text, ["tars"]) == rest


@pytest.mark.parametrize("text", [
    "What's the weather like?", "I saw the stars last night", "", "hey there how are you",
    "the TARS robot is in the movie",
])
def test_strip_wake_ignores(text):
    assert strip_wake(text, ["tars"]) is None


def test_multi_word_wake_word():
    assert strip_wake("Hey Jarvis lights on", ["hey jarvis"]) == "lights on"


@pytest.mark.parametrize("text,expected", [
    ("Confirm.", True), ("yes", True), ("Affirmative!", True), ("go ahead", True), ("TARS, confirm", True),
    ("Cancel", False), ("No.", False), ("negative", False), ("abort", False),
    ("yes but only if the door is locked and the alarm is armed", None), ("what time is it", None),
])
def test_parse_confirm(text, expected):
    assert parse_confirm(text) is expected


def test_whisper_noise():
    assert is_noise("Thank you.") and is_noise(" [BLANK_AUDIO] ") and not is_noise("thank you TARS")


def test_energy_vad_separates_speech_from_hum():
    vad = EnergyVAD()
    rng = np.random.default_rng(0)
    hum = [vad((rng.standard_normal(FRAME) * 0.003).astype(np.float32)) for _ in range(50)]
    loud = vad((rng.standard_normal(FRAME) * 0.1).astype(np.float32))
    assert max(hum[10:]) < 0.5 < loud


# ── engine ──────────────────────────────────────────────────
class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class Rig:
    """Engine wired to a scripted VAD and transcriber."""

    def __init__(self, transcripts, **cfg):
        self.cfg = EngineConfig(**cfg)
        self.clock = Clock()
        self.transcripts = list(transcripts)
        self.commands, self.confirms, self.states, self.listening = [], [], [], []
        self.barged = 0
        self.next_prob = SILENCE
        cb = Callbacks(command=self.commands.append, confirm=self.confirms.append,
                       barge_in=self._barge, state=lambda s, t: self.states.append((s, t)),
                       listening=self.listening.append)
        self.engine = VoiceInputEngine(lambda: self.cfg, lambda _f: self.next_prob, self._transcribe, cb,
                                       clock=self.clock)
        self.transcribed = 0

    def _barge(self):
        self.barged += 1

    async def _transcribe(self, audio):
        self.transcribed += 1
        return self.transcripts.pop(0) if self.transcripts else ""

    async def frames(self, prob, seconds):
        self.next_prob = prob
        for _ in range(int(seconds / 0.032)):
            self.clock.t += 0.032
            await self.engine.feed(np.zeros(FRAME, dtype=np.float32))

    async def utter(self, seconds=1.0):
        await self.frames(SPEECH, seconds)
        await self.frames(SILENCE, 1.0)
        await self.engine.drain()


def run(coro):
    return asyncio.run(coro)


def test_wake_phrase_with_command():
    async def go():
        r = Rig(["Hey TARS, open my mail."])
        await r.utter()
        return r
    r = run(go())
    assert r.commands == ["open my mail."]


def test_speech_without_wake_phrase_is_ignored():
    async def go():
        r = Rig(["What a nice day."])
        await r.utter()
        return r
    r = run(go())
    assert r.commands == [] and r.transcribed == 1


def test_wake_alone_then_command_without_wake():
    async def go():
        r = Rig(["Hey TARS.", "what's on my calendar"])
        await r.utter()
        assert r.engine.is_armed()
        await r.utter()
        return r
    r = run(go())
    assert r.commands == ["what's on my calendar"]
    assert True in r.listening      # pipeline showed LISTENING for the armed command


def test_command_window_expires():
    async def go():
        r = Rig(["Hey TARS.", "talking to someone else"], command_window_s=3.0)
        await r.utter()
        await r.frames(SILENCE, 4.0)
        await r.utter()
        return r
    r = run(go())
    assert r.commands == []


def test_ptt_mode_skips_transcription_until_hotkey():
    async def go():
        r = Rig(["Hey TARS do something", "lights off"], wake_mode="ptt")
        await r.utter()
        assert r.transcribed == 0          # never even sent to Whisper
        assert r.engine.toggle_ptt() is True
        await r.utter()
        return r
    r = run(go())
    assert r.commands == ["do something"]   # the wake phrase is stripped from PTT input too


def test_ptt_toggle_twice_cancels():
    async def go():
        r = Rig(["lights off"], wake_mode="ptt")
        r.engine.toggle_ptt()
        assert r.engine.toggle_ptt() is False
        await r.utter()
        return r
    r = run(go())
    assert r.commands == []


def test_ptt_pressed_mid_sentence_uses_that_sentence():
    async def go():
        r = Rig(["lights off"], wake_mode="ptt")
        await r.frames(SPEECH, 0.5)
        assert r.engine.toggle_ptt() is True
        await r.frames(SPEECH, 0.5)
        await r.frames(SILENCE, 1.0)
        await r.engine.drain()
        return r
    r = run(go())
    assert r.commands == ["lights off"]


def test_follow_up_window():
    async def go():
        r = Rig(["and tomorrow?"])
        r.engine.arm(6.0)
        await r.utter()
        return r
    r = run(go())
    assert r.commands == ["and tomorrow?"]


def test_own_voice_ignored_while_speaking():
    async def go():
        r = Rig(["Hey TARS, this is TARS talking"])
        r.engine.speaking = True
        await r.utter()
        return r
    r = run(go())
    assert r.commands == [] and r.transcribed == 0 and r.barged == 0


def test_barge_in_stops_tars_and_takes_command():
    async def go():
        r = Rig(["wait, stop"], barge_in=True)
        r.engine.speaking = True
        await r.utter()
        return r
    r = run(go())
    assert r.barged == 1 and r.commands == ["wait, stop"]


def test_spoken_confirm_and_cancel():
    async def go():
        r = Rig(["Confirm.", "cancel"])
        r.engine.confirm_pending = True
        await r.utter()
        await r.utter()
        return r
    r = run(go())
    assert r.confirms == [True, False] and r.commands == []


def test_short_blips_are_dropped():
    async def go():
        r = Rig(["Hey TARS lights"])
        await r.frames(SPEECH, 0.12)     # a cough
        await r.frames(SILENCE, 1.0)
        await r.engine.drain()
        return r
    r = run(go())
    assert r.transcribed == 0


def test_whisper_noise_never_becomes_a_command():
    async def go():
        r = Rig(["Thank you."])
        r.engine.arm(6.0)
        await r.utter()
        return r
    r = run(go())
    assert r.commands == []
