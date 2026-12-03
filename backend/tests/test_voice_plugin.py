"""Plugin glue: mic follows the mute switch, follow-up window after a spoken
reply, spoken confirm answers the open overlay, PTT. No real audio."""
import asyncio
from types import SimpleNamespace

import numpy as np
import pytest

from tars.config import Settings
from tars.plugins.base import PluginContext
from tars.plugins.builtin import stt_wakeword
from tars.voice.stt import backends
from tars.voice.stt.vad import FRAME


class FakeHub:
    def __init__(self):
        self.events = []

    def emit(self, type_, **data):
        self.events.append({"type": type_, **data})


class FakeConfirm:
    def __init__(self):
        self.answers = []

    def respond(self, cid, approved, pin=None):
        self.answers.append((cid, approved))


class FakeMic:
    opened = 0

    def __init__(self, device, on_level=None):
        self.q: asyncio.Queue = asyncio.Queue()
        FakeMic.opened += 1
        FakeMic.last = self

    def start(self):
        pass

    def stop(self):
        self.stopped = True

    async def frames(self):
        while True:
            yield await self.q.get()


class FakeWhisper:
    def __init__(self, *a):
        self.loaded = False
        self.texts = []

    async def load(self):
        self.loaded = True

    async def __call__(self, audio):
        return self.texts.pop(0) if self.texts else ""


@pytest.fixture
def rig(monkeypatch):
    monkeypatch.setattr(backends, "missing_packages", lambda: [])
    monkeypatch.setattr(backends, "MicStream", FakeMic)
    monkeypatch.setattr(backends, "resolve_device", lambda spec: None)
    monkeypatch.setattr(backends, "WhisperTranscriber", FakeWhisper)
    import tars.voice.stt.vad as vad
    monkeypatch.setattr(vad, "load_vad", lambda path="": (lambda f: float(np.abs(f).max() > 0.5)))

    settings = {"s": Settings()}
    submitted, listening = [], []

    async def submit(text, source):
        submitted.append((text, source))

    env = SimpleNamespace(stt_model="small.en", stt_device="cpu", stt_compute="int8",
                          wakeword_model="", vad_model="")
    ctx = PluginContext(env=env, hub=FakeHub(), confirm=FakeConfirm(), settings=lambda: settings["s"],
                        say=lambda t: None, data_dir=None, submit_text=submit,
                        stop_speech=lambda: None, set_listening=listening.append)
    return SimpleNamespace(ctx=ctx, settings=settings, submitted=submitted, listening=listening)


async def speak(plugin, text):
    plugin.transcriber.texts.append(text)
    mic = FakeMic.last
    for v in [1.0] * 25 + [0.0] * 30:
        await mic.q.put(np.full(FRAME, v, dtype=np.float32))
    for _ in range(200):
        await asyncio.sleep(0)
    await plugin.engine.drain()
    for _ in range(20):
        await asyncio.sleep(0)


def test_voice_plugin_flow(rig):
    async def go():
        p = stt_wakeword.PLUGIN()
        await p.start(rig.ctx)
        await p._start_task                  # mic opens in the background
        assert p.status == "READY" and p.mic is not None

        await speak(p, "Hey TARS, what's the time?")
        assert rig.submitted == [("what's the time?", "voice")]

        # TARS answers out loud, then the follow-up window opens
        await p.on_event({"type": "chat.user", "source": "voice"})
        await p.on_event({"type": "pipeline", "state": "SPEAKING"})
        await p.on_event({"type": "pipeline", "state": "STANDBY"})
        assert p.engine.is_armed()
        await speak(p, "and the date?")
        assert rig.submitted[-1] == ("and the date?", "voice")

        # spoken confirm goes to the open overlay; PIN overlays are skipped
        await p.on_event({"type": "confirm.request", "id": "pin1", "require_pin": True})
        assert not p.engine.confirm_pending
        await p.on_event({"type": "confirm.request", "id": "c1", "require_pin": False})
        await speak(p, "Confirm.")
        assert rig.ctx.confirm.answers == [("c1", True)]
        await p.on_event({"type": "confirm.resolved", "id": "c1"})
        assert not p.engine.confirm_pending

        # mute closes the mic stream; unmute reopens it
        rig.settings["s"] = rig.settings["s"].model_copy(update={"mic_muted": True})
        await p.on_event({"type": "settings"})
        assert p.mic is None and p.status == "MUTED"
        res = await p.ui_action("ptt", {})
        assert res == {"listening": False}
        rig.settings["s"] = rig.settings["s"].model_copy(update={"mic_muted": False})
        await p.on_event({"type": "settings"})
        assert p.mic is not None

        # push-to-talk arms without the wake word
        assert (await p.ui_action("ptt", {}))["listening"] is True
        await speak(p, "lights off")
        assert rig.submitted[-1] == ("lights off", "voice")
        await p.stop()

    asyncio.run(go())


def test_missing_packages_leaves_tars_running(rig, monkeypatch):
    monkeypatch.setattr(backends, "missing_packages", lambda: ["faster-whisper"])

    async def go():
        p = stt_wakeword.PLUGIN()
        await p.start(rig.ctx)
        assert p.status == "NEEDS SETUP" and p.engine is None
        assert "error" in await p.ui_action("ptt", {})
    asyncio.run(go())
