# TARS: Architecture & Build Plan

## 1. Recommended tech stack

| Layer | Choice | Why |
|---|---|---|
| **Desktop shell** | **Electron 33** (frameless window) | Cross-platform always-on-top (incl. over full-screen apps), global hotkeys, per-display work-area math for presets and edge snapping, identical Chromium rendering on Win/macOS/Linux. No Rust toolchain needed. The HUD only talks to the core over a WebSocket, so swapping to **Tauri 2** later is a shell-only change. |
| **HUD** | **React 18 + TypeScript + Vite**, plain CSS variables | Theme presets and the cloud↔local accent flip are just CSS variables. The waveform is a raw `<canvas>` at 60 fps that never touches React state. Fonts are bundled locally (no CDN), and a strict CSP is applied in production. |
| **Core / backend** | **Python 3.11+ · FastAPI · asyncio** | Python has the local-audio and ML ecosystem TARS needs: faster-whisper, openWakeWord, silero-vad, Piper, psutil, Home Assistant and Gmail clients. FastAPI gives one async process with a WebSocket for the HUD. |
| **Audio out** | `sounddevice` (PortAudio) in the **backend**, 48 kHz float32, 20 ms blocks | Playback lives in the same process that will own the mic in Phase 2. That makes barge-in (cutting audio within one block) and echo-reference handling straightforward. The browser never touches audio. |
| **Primary TTS** | **Fish Audio** `POST /v1/tts`, `format: pcm`, streamed | PCM chunks are piped straight to the player as they arrive. |
| **Fallback TTS** | **Piper** (local ONNX) via CLI subprocess | Offline, fast, no GPU. The driver interface makes Kokoro a drop-in. |
| **Brains** | One **OpenAI-compatible streaming client** for both | Cloud: OpenAI, OpenRouter, Anthropic (OpenAI-compatible endpoint), etc. Local: Ollama, LM Studio, llama.cpp-server. |
| **STT (Phase 2)** | faster-whisper + silero-vad (ONNX) + optional openWakeWord | Fully offline. Whisper only runs on speech segments, so idle CPU stays near zero. |

## 2. System architecture

```
┌──────────────────────── Electron (desktop/) ────────────────────────┐
│ main.cjs: window presets · pin-on-top · edge snap · bounds persist  │
│           global hotkeys · spawns backend with a session token      │
│ preload.cjs: narrow IPC bridge (window.tars)                        │
│ React HUD: Header · Viewport(tabs) · Dock · Config · Overlays        │
└───────────────────────────────┬─────────────────────────────────────┘
                                │ ws://127.0.0.1:8765/ws  (JSON events)
┌───────────────────────────────▼──────── Python core (backend/tars) ─┐
│ server.py ── handle(msg) ──► Conversation                           │
│                               │ 1. commands.parse()  (local only)   │
│                               │ 2. BrainRouter.stream()             │
│                               │      ├─ cloud ChatProvider ──► API  │
│                               │      └─ local ChatProvider ─► Ollama│
│                               │ 3. SentenceChunker → SpeechEngine   │
│                               ▼                                     │
│ SpeechEngine: [sentence queue] → Fish | Piper → VoiceFX → AudioPlayer│
│ Pipeline (STANDBY/LISTENING/THINKING/SPEAKING/MUTED)                │
│ NetMonitor · Telemetry · ConfirmBroker · SettingsStore              │
│ PluginRegistry ─► stt_wakeword · email · diagnostics · home ·       │
│                   calendar · bots      (Tool + permission contract) │
│ Hub (bus): every event fans out to the HUD + plugin on_event()      │
└─────────────────────────────────────────────────────────────────────┘
```

### Turn lifecycle
1. Text arrives from the HUD input or from voice input (`source="voice"`). **Any new input barges in**: the current turn is cancelled and audio flushed.
2. `commands.parse` handles control phrases (`go local`, `ask offline: …`, `stop`, `mute mic`, `set humor to 60`, voice switching) on the machine. They never reach a brain.
3. `BrainRouter.plan()` picks the brain order and the `private` flag:
   * `LOCAL` mode or `ask offline:` → `[local]`, **private**
   * `AUTO`/`ONLINE` while online → `[cloud, local]`, with failover to local if the cloud errors before the first token
   * offline → `[local]` (failover, not private)
4. Tokens stream to the HUD (`chat.delta`) and into `SentenceChunker`. Each finished sentence goes to `SpeechEngine.say()` right away, so the first audio starts while the model is still writing.
5. `SpeechEngine` picks Fish or Piper **per sentence**. Fish is never used when the turn is private, the mode is LOCAL, the network is down or Fish is benched after an error. If Fish fails before producing audio, the sentence is retried on Piper.
6. An end-of-turn marker in the audio queue flips the pipeline back to `STANDBY`.

### Privacy guarantees (enforced in code, covered by tests)
* Every `Turn` records `brain` and `private`. `BrainRouter.context_for("cloud")` **drops private turns entirely**, both the user's prompt and the reply. The cloud isn't told they existed.
* Private text is never sent to Fish Audio. Mode acknowledgements in LOCAL mode are spoken by Piper.
* In LOCAL mode, `NetMonitor` stops probing the cloud host, so TARS makes **zero** outbound connections.
* The HUD loads nothing remotely: fonts are bundled and the production build has a CSP that allows only `ws://127.0.0.1`.
* Secrets live only in `.env`. They are never written to `settings.json` and never sent to the HUD.
* The WebSocket binds to `127.0.0.1`, rejects foreign browser origins and requires a per-launch session token when Electron starts the core.

### Voice input (Phase 2)
```
mic (sounddevice, 16 kHz, 32 ms frames) ─► VAD (silero ONNX | energy) ─► segmenter
   └─ dropped while TARS is SPEAKING (no barge-in) so TARS never hears itself
segment ─► worth transcribing? (armed | confirm open | phrase mode) ─► faster-whisper (worker thread)
   ├─ confirm overlay open + "confirm"/"cancel"  → ConfirmBroker.respond   (never PIN overlays)
   ├─ armed (wake alone, wake model, PTT, follow-up, barge-in) → Conversation.handle_text(source="voice")
   ├─ "Hey TARS <command>"                                    → Conversation.handle_text(source="voice")
   └─ "Hey TARS" alone                                        → arm for command_window_s
```
The state machine (`voice/stt/engine.py`) has no hardware dependencies and is unit-tested with a scripted
VAD and transcriber. In push-to-talk and wake-model modes, speech is not sent to Whisper unless TARS is armed.

### WebSocket protocol
Client → core: `chat.send`, `speech.stop`, `brain.set`, `settings.patch`, `voice.upsert|delete|preview`,
`confirm.respond`, `plugin.action`, `history.clear`, `fish.models`, `debug.confirm`.

Core → client: `state` (full snapshot on connect), `settings`, `pipeline`, `net`, `telemetry`, `audio.level`, `voice.state`,
`chat.user|start|delta|done|error|system|command`, `notice`, `voice.engine`, `confirm.request|resolved`,
`plugin.card`, `plugin.result`, `result`.

### Plugin contract (`backend/tars/plugins/base.py`)
```python
class MyPlugin(TarsPlugin):
    id = "email"; tab = "MAIL"; permissions = {"email.read", "email.send"}
    async def start(self, ctx): ...            # ctx: hub, confirm, settings, say(), data_dir
    def tools(self): return [Tool(name, description, json_schema, handler,
                                   permission="email.send", impact="high")]
    async def on_event(self, event): ...      # every bus event (transcripts, pipeline…)
    async def ui_action(self, action, payload): ...   # HUD panel buttons
PLUGIN = MyPlugin
```
`PluginRegistry.call_tool()` is the only way tools run. It enforces the caller's permission allow-list, which gives sub-agents least privilege, and it **forces every `impact="high"` tool through the confirmation overlay**. A plugin can't skip that step. `diagnostics.py` is a working reference: read-only `top_processes`, plus a high-impact `kill_process` that needs your approval.

## 3. Folder structure
```
tars/
├─ .env.example                 secrets + endpoints (copy to .env)
├─ ARCHITECTURE.md · README.md
├─ backend/
│  ├─ requirements.txt
│  ├─ tars/
│  │  ├─ __main__.py            python -m tars
│  │  ├─ server.py              FastAPI + WebSocket protocol + origin/token guard
│  │  ├─ app_state.py           Core: wires all services
│  │  ├─ conversation.py        utterance → command | turn → HUD + speech
│  │  ├─ config.py              Env (.env) + persisted Settings
│  │  ├─ bus.py · pipeline.py · confirm.py · net.py · telemetry.py
│  │  ├─ brain/   providers.py · router.py · persona.py · commands.py
│  │  ├─ voice/   speech.py · fish.py · piper.py · player.py · fx.py · text.py · tts_base.py
│  │  └─ plugins/ base.py · registry.py · builtin/{stt_wakeword,email,diagnostics,home,calendar,bots}.py
│  └─ tests/                    chunker, command parser, router privacy
└─ desktop/
   ├─ electron/ main.cjs · preload.cjs
   └─ src/  App.tsx · styles.css · lib/{socket,store,themes,types}.ts
            components/{Header,Viewport,Visualizer,ChatLog,Dock,ConfigPanel,ConfirmOverlay,Notices,CompactView}.tsx
```

## 4. Phase roadmap
| Phase | Scope |
|---|---|
| **1 (done)** | HUD shell (FULL/HALF/COMPACT/MINI-BAR, pin, snap, persistence, 5 themes, dials, voice manager, confirm overlay), Dual-Brain Router with privacy isolation and failover, Fish streaming TTS + Piper fallback, voice FX, plugin contract, header telemetry, DIAG process view |
| **2** | ✅ Voice input (`stt_wakeword`): mic capture, silero-vad, "Hey TARS" via Whisper or an openWakeWord model, faster-whisper, push-to-talk (Ctrl+Shift+Space), follow-up window, opt-in barge-in, spoken "confirm/cancel". ⏳ Still to do: full DIAG (GPU, S.M.A.R.T., fans, logs, DNS). |
| **3** | Email (Gmail/Graph/IMAP), Calendar (Google/Outlook/CalDAV + encrypted cache + Up Next), Home (Home Assistant local WS + MQTT, PIN-gated security actions). LLM tool-calling loop in the router using `registry.all_tools()`. |
| **4** | Little Bots: BotSpec/Runner/Supervisor, per-bot brain + permission allow-list, cron/event triggers, limits, HUD roster with PAUSE/STOP/DELETE. |
