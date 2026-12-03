# TARS: Phase 2 (Voice Input)

![TARS HUD in FULL mode](docs/screenshot.png)

A local-first desktop AI companion with an *Interstellar* aerospace HUD, a dual cloud/local brain,
and Fish Audio voice with offline Piper fallback. See **ARCHITECTURE.md** for the stack, the design and the roadmap.

## What works in Phase 1
- **HUD**: frameless, resizable window with **FULL / HALF / COMPACT / MINI-BAR** presets. Below 760 px wide it collapses to a single-card widget, and below 120 px tall to a one-row bar. Also: pin on top, edge snapping, and window size/position remembered between launches.
- **Brain pill**: `AUTO` / `ONLINE // CLOUD` / `OFFLINE // LOCAL-UNCENSORED`. Switch by click, typed command or **Ctrl+Shift+B**. The accent flips between ice-cyan and amber.
- **Dual-Brain Router**: cloud and local OpenAI-compatible endpoints, automatic failover, `ask offline: …` single-turn override, and **private turns that never reach the cloud**.
- **Voice**: Fish Audio streaming PCM, spoken sentence by sentence while the model is still writing. Falls back to **Piper** automatically in LOCAL mode, when offline, or if Fish errors. Speed, pitch, volume and a radio/comms filter are adjustable per voice, with multiple voice profiles and previews.
- **Personality dials**: humor, honesty and verbosity, injected live into both brains' system prompts.
- **Themes**: Classic Mono, Deep Space Cyan, Tactical Amber, High-Contrast Light and Minimalist Stealth, plus a custom accent, scanlines, grid and density.
- **Confirmation overlay**: every high-impact tool goes through it. Try *CONFIG → TEST CONFIRM OVERLAY*, or *DIAG → KILL*.
- **Plugin slots** for STT/wake word, Mail, Diagnostics (partly live), Home, Calendar and Bots.

## New in Phase 2: talk to TARS
- **"Hey TARS, what's the weather?"** in one breath, or "Hey TARS", a pause, then your question.
- **Ctrl+Shift+Space** to talk without the wake word. It also cuts TARS off if it's mid-sentence.
- **Follow-up:** after TARS answers you out loud, you can reply for a few seconds without saying "Hey TARS".
- **Say "confirm" or "cancel"** when a confirmation pops up. It never works on ones that need a PIN.
- **Barge-in** (talk over TARS) is **off by default**. Turn it on only with a headset, or TARS will interrupt itself.
- Everything runs on your PC. Whisper turns speech into text locally, and the MIC button really closes the mic.
- The settings are in **CONFIG → VOICE INPUT**, including wake mode, mic choice, sensitivity and follow-up time.

## Setup

### 0. Prerequisites
- Python **3.11+**, Node **20+**
- A local model server. With **Ollama**:
  ```bash
  ollama pull dolphin3          # or any uncensored/abliterated model you prefer
  ```
  LM Studio and llama.cpp-server work too. Set `LOCAL_LLM_BASE_URL` / `LOCAL_LLM_MODEL` in `.env`.

### 1. Configure
```bash
cp .env.example .env
```
Fill in `FISH_AUDIO_API_KEY`, `FISH_AUDIO_TARS_MODEL_ID` (the ID from `https://fish.audio/m/<ID>`),
`CLOUD_LLM_*`, and `LOCAL_LLM_*`.

### 2. Backend
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate     macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```
**Piper (offline voice):**
```bash
pip install piper-tts
# Download a voice (.onnx + .onnx.json) from https://huggingface.co/rhasspy/piper-voices
# e.g. en_US/ryan/high or en_GB/alan/medium, then set PIPER_MODEL=/full/path/voice.onnx
```
If Piper complains about flags, switch `PIPER_RAW_FLAG` / `PIPER_LENGTH_FLAG` in `.env`
(older C++ builds use underscores: `--output_raw --length_scale`).

**Windows, if `pip install piper-tts` fails** (onnxruntime has no build yet for very new Python versions),
use the standalone Piper program instead. No Python is needed. In PowerShell:
```powershell
Invoke-WebRequest https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_windows_amd64.zip -OutFile $env:TEMP\piper.zip
Expand-Archive $env:TEMP\piper.zip C:\tars -Force          # -> C:\tars\piper\piper.exe
New-Item -ItemType Directory -Force C:\tars\piper\voices
$v = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/ryan/high/en_US-ryan-high.onnx"
Invoke-WebRequest $v -OutFile C:\tars\piper\voices\en_US-ryan-high.onnx
Invoke-WebRequest "$v.json" -OutFile C:\tars\piper\voices\en_US-ryan-high.onnx.json
```
Then in `.env`:
```
PIPER_BIN=C:\tars\piper\piper.exe
PIPER_MODEL=C:\tars\piper\voices\en_US-ryan-high.onnx
PIPER_RAW_FLAG=--output_raw
PIPER_LENGTH_FLAG=--length_scale
```
`piper/` is git-ignored, so the program and the voice files stay off GitHub.

**Voice input (Phase 2):**
```bash
pip install -r requirements-voice.txt
```
The first start downloads the Whisper model (`small.en`, about 250 MB). On a slower CPU, set
`TARS_STT_MODEL=base.en` in `.env` for faster replies. Without these packages TARS still runs;
voice input just shows **NEEDS SETUP**.

### 3. Desktop
```bash
cd desktop
npm install
npm run dev
```
Electron starts the backend for you (using `backend/.venv` if it exists) with a per-launch session token.
To run the backend yourself, for example to watch its logs:
```bash
cd backend && python -m tars                      # terminal 1
cd desktop && TARS_NO_BACKEND=1 npm run dev        # terminal 2  (PowerShell: $env:TARS_NO_BACKEND=1; npm run dev)
```
Production build: `npm run build && npm start`. Installer: `npm run dist`.

## Try it
| Type this | What happens |
|---|---|
| `What's your humor setting?` | Normal turn on the current brain |
| `go local` | Hard LOCAL lock. Amber UI, Piper voice, no outbound connections |
| `my locker code is 4242` → `go online` → `what's my locker code?` | The cloud brain never sees it |
| `ask offline: summarize this privately …` | One private local turn without changing the mode |
| `set humor to 100` / `verbosity 10` | Dials update live |
| `switch to offline voice` / `change your voice` | Voice switching |
| `stop` (or **Esc**, **Ctrl+Shift+S**, the STOP button) | Barge-in: speech stops within ~20 ms |
| *Say* "Hey TARS, what's your honesty setting?" | Spoken question, spoken answer |
| *Press* **Ctrl+Shift+Space**, *say* "go local" | Push-to-talk command |

**Hotkeys:** Ctrl+Shift+B cycle brain · Ctrl+Shift+M mic kill-switch · Ctrl+Shift+S stop speaking ·
Ctrl+Shift+T show/hide · Ctrl+Shift+Space push-to-talk. Use Cmd on macOS.

## Tests
```bash
cd backend && pytest -q
```
The tests cover the sentence chunker, the command parser, the router's privacy isolation and failover, and the voice input engine (wake phrase, push-to-talk, follow-up, barge-in, spoken confirm) with a scripted fake mic.

## Notes & limits
- **Pitch** works by resampling, with the TTS speed compensated so tempo matches the speed slider. Large shifts sound slightly synthetic.
- **CPU temperature** comes from psutil and is only available on Linux. Windows and macOS show `--` until the Phase 3 Diagnostics module adds LibreHardwareMonitor / powermetrics.
- **Wake word accuracy**: the default "Hey TARS" check runs Whisper on each thing you say, which costs some CPU while you talk (none while it's quiet). For a dedicated, lighter detector, train an openWakeWord model and set `TARS_WAKEWORD_MODEL`.
- **Voice on an AMD GPU**: Whisper's GPU mode needs NVIDIA CUDA, so it runs on the CPU there.
- Conversation history is in memory for now. It resets when the backend restarts.
- The Fish "LIST MY FISH MODELS" button calls Fish's model-listing API. If it errors, paste the ID from the model page URL instead.

## License

MIT. See [LICENSE](LICENSE).
