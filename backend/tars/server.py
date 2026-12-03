"""FastAPI app: one WebSocket (`/ws`) carries everything between HUD and core.

Client → server messages
------------------------
chat.send        {text}
speech.stop      {}
brain.set        {mode: AUTO|ONLINE|LOCAL}
settings.patch   {patch: {...}}            (whitelisted keys only)
voice.upsert     {voice: VoiceProfile}
voice.delete     {id}
voice.preview    {id}
confirm.respond  {id, approved, pin?}
plugin.action    {req, plugin, action, payload}
history.clear    {}
fish.models      {req}
debug.confirm    {}                         (shows a test overlay)

Server → client events: state, settings, pipeline, net, telemetry, audio.level, voice.state,
chat.user/start/delta/done/error/system/command, notice, voice.engine,
confirm.request/resolved, plugin.card, plugin.result, result.

Security: binds to 127.0.0.1, rejects browser origins other than the HUD's,
and requires TARS_SESSION_TOKEN when Electron launched the backend.
"""
from __future__ import annotations

import asyncio
import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from .app_state import Core
from .config import VoiceProfile

log = logging.getLogger("tars.server")

ALLOWED_ORIGINS = {None, "null", "file://", "app://tars",
                   "http://localhost:5173", "http://127.0.0.1:5173"}
PATCHABLE = {"theme", "personality", "speak_replies", "mic_muted", "active_voice_id",
             "offline_voice_id", "history_limit", "mode", "voice_input"}

core = Core()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await core.start()
    yield
    await core.stop()


app = FastAPI(title="TARS core", lifespan=lifespan)


@app.get("/health")
async def health():
    return {"ok": True, "pipeline": core.pipeline.snapshot(), "net": core.net.snapshot()}


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    origin = ws.headers.get("origin")
    token = ws.query_params.get("token", "")
    if origin not in ALLOWED_ORIGINS or (core.env.session_token and token != core.env.session_token):
        log.warning("rejected ws origin=%s", origin)
        await ws.close(code=4403)
        return
    await ws.accept()
    await core.hub.add(ws)
    await core.hub.send(ws, core.snapshot())
    try:
        while True:
            raw = await ws.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue
            try:
                await handle(ws, msg)
            except Exception as exc:
                log.exception("handler failed for %s", msg.get("type"))
                await core.hub.send(ws, {"type": "notice", "level": "error", "text": str(exc)})
    except WebSocketDisconnect:
        pass
    finally:
        core.hub.remove(ws)


async def handle(ws: WebSocket, msg: dict) -> None:
    t = msg.get("type")
    s = core.settings

    if t == "chat.send":
        await core.conversation.handle_text(str(msg.get("text", ""))[:8000], source=msg.get("source", "text"))

    elif t == "speech.stop":
        core.conversation.stop()

    elif t == "brain.set":
        mode = msg.get("mode")
        if mode in ("AUTO", "ONLINE", "LOCAL"):
            core.set_mode(mode, announce=bool(msg.get("announce", True)))

    elif t == "settings.patch":
        patch = {k: v for k, v in (msg.get("patch") or {}).items() if k in PATCHABLE}
        if patch:
            try:
                core.update_settings(patch)
            except ValidationError as exc:
                await core.hub.send(ws, {"type": "notice", "level": "error", "text": f"Invalid setting: {exc.errors()[0]['msg']}"})
            if "mode" in patch:
                core.net.poke()

    elif t == "voice.upsert":
        v = VoiceProfile.model_validate(msg["voice"])
        voices = [x for x in s.voices if x.id != v.id] + [v]
        order = {x.id: i for i, x in enumerate(s.voices)}
        voices.sort(key=lambda x: order.get(x.id, 1_000))
        core.update_settings({"voices": [x.model_dump() for x in voices]})

    elif t == "voice.delete":
        vid = msg.get("id")
        voices = [x.model_dump() for x in s.voices if x.id != vid]
        if voices and vid not in (s.offline_voice_id,):
            patch: dict = {"voices": voices}
            if s.active_voice_id == vid:
                patch["active_voice_id"] = voices[0]["id"]
            core.update_settings(patch)

    elif t == "voice.preview":
        core.conversation.stop()
        v = s.voice(msg.get("id"))
        if v:
            core.speech.say(f"This is {v.name}. Humor setting {s.personality.humor} percent.",
                            private=s.mode == "LOCAL", voice_id=v.id)
            core.speech.end_turn()

    elif t == "confirm.respond":
        core.confirm.respond(msg.get("id", ""), bool(msg.get("approved")), msg.get("pin"))

    elif t == "plugin.action":
        plugin = core.plugins.plugins.get(msg.get("plugin", ""))
        result: object = {"error": "no such plugin"}
        if plugin:
            try:
                result = await plugin.ui_action(msg.get("action", ""), msg.get("payload") or {})
            except Exception as exc:
                result = {"error": str(exc)}
        await core.hub.send(ws, {"type": "plugin.result", "req": msg.get("req"), "result": result})

    elif t == "history.clear":
        core.router.clear()
        core.hub.emit("state", **{k: v for k, v in core.snapshot().items() if k != "type"})

    elif t == "fish.models":
        try:
            models = await core.speech.fish.list_models()
        except Exception as exc:
            models = []
            await core.hub.send(ws, {"type": "notice", "level": "warn", "text": f"Fish model list failed: {exc}"})
        await core.hub.send(ws, {"type": "result", "req": msg.get("req"), "result": models})

    elif t == "debug.confirm":
        async def demo():
            ok = await core.confirm.request("TEST: UNLOCK FRONT DOOR",
                                            "This is a test overlay. Nothing will actually happen.",
                                            severity="danger", source="CONFIG")
            core.conversation.ack("Confirmed. Test complete." if ok else "Cancelled.")
        asyncio.create_task(demo())
