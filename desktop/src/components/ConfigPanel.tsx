import { useEffect, useRef, useState } from "react";
import { socket } from "../lib/socket";
import { THEMES } from "../lib/themes";
import type { AppState, Personality, VoiceInputSettings, VoiceProfile } from "../lib/types";

const patch = (p: Record<string, unknown>) => socket.send("settings.patch", { patch: p });

function useDebounced<T>(value: T, ms: number, commit: (v: T) => void) {
  const first = useRef(true);
  useEffect(() => {
    if (first.current) { first.current = false; return; }
    const t = setTimeout(() => commit(value), ms);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value]);
}

function Slider({ label, value, min = 0, max = 100, step = 1, fmt, onChange, left, right }: {
  label: string; value: number; min?: number; max?: number; step?: number;
  fmt?: (v: number) => string; onChange: (v: number) => void; left?: string; right?: string;
}) {
  return (
    <label className="slider">
      <div className="slider-h"><span>{label}</span><span className="v">{fmt ? fmt(value) : value}</span></div>
      <input type="range" min={min} max={max} step={step} value={value} onChange={(e) => onChange(Number(e.target.value))} />
      {(left || right) && <div className="slider-ends"><span>{left}</span><span>{right}</span></div>}
    </label>
  );
}

function PersonalityDials({ value }: { value: Personality }) {
  const [p, setP] = useState(value);
  useEffect(() => setP(value), [value.humor, value.honesty, value.verbosity]);
  useDebounced(p, 250, (v) => patch({ personality: v }));
  return (
    <div className="cfg-block">
      <Slider label="HUMOR" value={p.humor} fmt={(v) => `${v}%`} onChange={(humor) => setP({ ...p, humor })} />
      <Slider label="HONESTY / DIRECTNESS" value={p.honesty} fmt={(v) => `${v}%`} onChange={(honesty) => setP({ ...p, honesty })} />
      <Slider label="VERBOSITY" value={p.verbosity} left="TERSE" right="DETAILED" onChange={(verbosity) => setP({ ...p, verbosity })} />
    </div>
  );
}

function VoiceEditor({ state }: { state: AppState }) {
  const s = state.settings!;
  const [selId, setSelId] = useState(s.active_voice_id);
  const sel = s.voices.find((v) => v.id === selId) ?? s.voices[0];
  const [draft, setDraft] = useState<VoiceProfile>(sel);
  const [fishModels, setFishModels] = useState<{ id: string; title: string }[]>([]);
  useEffect(() => { if (sel) setDraft(sel); }, [sel?.id, JSON.stringify(sel)]);

  const dirty = JSON.stringify(draft) !== JSON.stringify(sel);
  const save = () => socket.send("voice.upsert", { voice: draft });
  const set = (k: keyof VoiceProfile, v: unknown) => setDraft({ ...draft, [k]: v });

  const addVoice = (engine: "fish" | "piper") => {
    const id = `${engine}-${Math.random().toString(36).slice(2, 7)}`;
    const v: VoiceProfile = { id, name: engine === "fish" ? "NEW FISH VOICE" : "NEW LOCAL VOICE", engine,
                              model_id: "", speed: 1, pitch: 1, volume: 1, radio_fx: false };
    socket.send("voice.upsert", { voice: v });
    setSelId(id);
  };

  return (
    <div className="cfg-block voices">
      <div className="voice-list">
        {s.voices.map((v) => (
          <button key={v.id} className={`voice-item ${v.id === selId ? "on" : ""}`} onClick={() => setSelId(v.id)}>
            <span>{v.name}</span>
            <span className="tags">
              <span className="tag">{v.engine === "fish" ? "FISH" : "LOCAL"}</span>
              {v.id === s.active_voice_id && <span className="tag on">ACTIVE</span>}
              {v.id === s.offline_voice_id && <span className="tag">OFFLINE FALLBACK</span>}
            </span>
          </button>
        ))}
        <div className="row">
          <button className="btn sm" onClick={() => addVoice("fish")}>+ FISH VOICE</button>
          <button className="btn sm" onClick={() => addVoice("piper")}>+ LOCAL VOICE</button>
        </div>
      </div>

      {sel && (
        <div className="voice-form">
          <label className="field"><span>NAME</span>
            <input value={draft.name} onChange={(e) => set("name", e.target.value)} /></label>
          <label className="field"><span>ENGINE</span>
            <select value={draft.engine} onChange={(e) => set("engine", e.target.value)}>
              <option value="fish">FISH AUDIO (CLOUD)</option>
              <option value="piper">PIPER (LOCAL)</option>
            </select></label>
          <label className="field">
            <span>{draft.engine === "fish" ? "FISH MODEL ID (blank = FISH_AUDIO_TARS_MODEL_ID)" : "PIPER .ONNX PATH (blank = PIPER_MODEL)"}</span>
            <input value={draft.model_id} spellCheck={false} onChange={(e) => set("model_id", e.target.value.trim())} />
          </label>
          {draft.engine === "fish" && (
            <div className="row">
              <button className="btn sm" onClick={async () =>
                setFishModels(await socket.request<{ id: string; title: string }[]>("fish.models"))}>
                LIST MY FISH MODELS</button>
              {fishModels.length > 0 && (
                <select onChange={(e) => set("model_id", e.target.value)} value="">
                  <option value="" disabled>PICK…</option>
                  {fishModels.map((m) => <option key={m.id} value={m.id}>{m.title}</option>)}
                </select>
              )}
            </div>
          )}
          <Slider label="SPEED" value={draft.speed} min={0.5} max={2} step={0.05} fmt={(v) => `${v.toFixed(2)}×`} onChange={(v) => set("speed", v)} />
          <Slider label="PITCH" value={draft.pitch} min={0.75} max={1.33} step={0.01} fmt={(v) => `${v.toFixed(2)}×`} onChange={(v) => set("pitch", v)} />
          <Slider label="VOLUME" value={draft.volume} min={0} max={1.5} step={0.05} fmt={(v) => `${Math.round(v * 100)}%`} onChange={(v) => set("volume", v)} />
          <label className="check"><input type="checkbox" checked={draft.radio_fx} onChange={(e) => set("radio_fx", e.target.checked)} />
            RADIO / INTERCOM COMMS FILTER</label>
          <div className="row">
            <button className="btn" disabled={!dirty} onClick={save}>SAVE</button>
            <button className="btn" onClick={() => { if (dirty) save(); setTimeout(() => socket.send("voice.preview", { id: draft.id }), 50); }}>▶ PREVIEW</button>
            <button className="btn" onClick={() => patch({ active_voice_id: draft.id })}>SET ACTIVE</button>
            {draft.engine === "piper" && <button className="btn" onClick={() => patch({ offline_voice_id: draft.id })}>SET AS OFFLINE FALLBACK</button>}
            <button className="btn danger" disabled={s.voices.length < 2 || draft.id === s.offline_voice_id}
                    onClick={() => { socket.send("voice.delete", { id: draft.id }); setSelId(s.active_voice_id); }}>DELETE</button>
          </div>
          {s.mode === "LOCAL" && draft.engine === "fish" &&
            <div className="muted warn">LOCAL MODE: Fish Audio is blocked. Previews use the offline voice.</div>}
        </div>
      )}
    </div>
  );
}

function ThemeBlock({ state }: { state: AppState }) {
  const th = state.settings!.theme;
  return (
    <div className="cfg-block">
      <div className="theme-grid">
        {THEMES.map((t) => (
          <button key={t.id} className={`theme-swatch ${th.preset === t.id ? "on" : ""}`}
                  style={{ background: t.bg, color: t.fg, borderColor: th.preset === t.id ? t.cloud : t.line }}
                  onClick={() => patch({ theme: { preset: t.id } })}>
            <span>{t.label}</span>
            <span className="sw"><i style={{ background: t.cloud }} /><i style={{ background: t.local }} /></span>
          </button>
        ))}
      </div>
      <div className="row">
        <label className="field inline"><span>CLOUD ACCENT</span>
          <input type="color" value={th.accent_override ?? "#7fe7ff"}
                 onChange={(e) => patch({ theme: { accent_override: e.target.value } })} /></label>
        <button className="btn sm" onClick={() => patch({ theme: { accent_override: null } })}>RESET</button>
        <label className="check"><input type="checkbox" checked={th.scanlines} onChange={(e) => patch({ theme: { scanlines: e.target.checked } })} />SCANLINES</label>
        <label className="check"><input type="checkbox" checked={th.grid} onChange={(e) => patch({ theme: { grid: e.target.checked } })} />GRID</label>
        <label className="field inline"><span>DENSITY</span>
          <select value={th.density} onChange={(e) => patch({ theme: { density: e.target.value } })}>
            <option value="comfortable">COMFORTABLE</option><option value="compact">COMPACT</option>
          </select></label>
      </div>
    </div>
  );
}

function VoiceInputBlock({ state }: { state: AppState }) {
  const vi = state.settings!.voice_input;
  const set = (p: Partial<VoiceInputSettings>) => patch({ voice_input: p });
  const plugin = state.plugins.find((p) => p.id === "stt_wakeword");
  const [devices, setDevices] = useState<{ index: number; name: string; default: boolean }[] | null>(null);
  const [words, setWords] = useState(vi.wake_words.join(", "));

  const loadDevices = async () => {
    const r = await socket.request<{ devices?: typeof devices; error?: string }>(
      "plugin.action", { plugin: "stt_wakeword", action: "devices", payload: {} });
    setDevices(r?.devices ?? []);
  };

  return (
    <div className="cfg-block">
      <div className="muted">STATUS: {plugin?.status ?? "—"} · PUSH-TO-TALK: CTRL+SHIFT+SPACE</div>
      {plugin?.status === "NEEDS SETUP" &&
        <div className="muted">Install the speech packages, then restart TARS:<br />
          <code>pip install -r backend/requirements-voice.txt</code></div>}
      <label className="check"><input type="checkbox" checked={vi.enabled}
        onChange={(e) => set({ enabled: e.target.checked })} />VOICE INPUT ON</label>
      <label className="field"><span>WAKE MODE</span>
        <select value={vi.wake_mode} onChange={(e) => set({ wake_mode: e.target.value as VoiceInputSettings["wake_mode"] })}>
          <option value="phrase">SAY “HEY TARS …”</option>
          <option value="model">WAKE-WORD MODEL (.env)</option>
          <option value="ptt">PUSH-TO-TALK ONLY</option>
        </select></label>
      <label className="field"><span>WAKE WORDS</span>
        <input value={words} onChange={(e) => setWords(e.target.value)}
               onBlur={() => set({ wake_words: words.split(",").map((w) => w.trim()).filter(Boolean) })} /></label>
      <Slider label="FOLLOW-UP WINDOW" value={vi.follow_up_s} min={0} max={20} step={1}
              fmt={(v) => (v ? `${v}s` : "OFF")} onChange={(v) => set({ follow_up_s: v })} />
      <Slider label="COMMAND WINDOW" value={vi.command_window_s} min={2} max={20} step={1}
              fmt={(v) => `${v}s`} onChange={(v) => set({ command_window_s: v })} />
      <Slider label="MIC SENSITIVITY" value={Math.round((1 - vi.vad_threshold) * 100)} min={5} max={90} step={5}
              fmt={(v) => `${v}%`} onChange={(v) => set({ vad_threshold: Math.round((1 - v / 100) * 100) / 100 })} />
      <Slider label="END-OF-SPEECH PAUSE" value={vi.end_silence_ms} min={300} max={2000} step={100}
              fmt={(v) => `${v}ms`} onChange={(v) => set({ end_silence_ms: v })} />
      <label className="check"><input type="checkbox" checked={vi.barge_in}
        onChange={(e) => set({ barge_in: e.target.checked })} />BARGE-IN: TALK OVER TARS (HEADSET ONLY)</label>
      <label className="field"><span>MICROPHONE</span>
        {devices
          ? <select value={vi.input_device} onChange={(e) => set({ input_device: e.target.value })}>
              <option value="">SYSTEM DEFAULT</option>
              {devices.map((d) => <option key={d.index} value={d.name}>{d.name}{d.default ? " (default)" : ""}</option>)}
            </select>
          : <button className="btn" onClick={loadDevices}>{vi.input_device || "SYSTEM DEFAULT"} — CHANGE</button>}
      </label>
      <div className="muted">Speech is turned into text on this PC by Whisper. Audio never leaves the machine.</div>
    </div>
  );
}

export default function ConfigPanel({ state }: { state: AppState }) {
  const s = state.settings!;
  return (
    <div className="config">
      <section className="panel"><div className="panel-h"><span>PERSONALITY DIALS</span></div>
        <div className="panel-b"><PersonalityDials value={s.personality} /></div></section>

      <section className="panel span-2"><div className="panel-h"><span>VOICE PROFILES</span></div>
        <div className="panel-b"><VoiceEditor state={state} /></div></section>

      <section className="panel"><div className="panel-h"><span>VOICE INPUT</span></div>
        <div className="panel-b"><VoiceInputBlock state={state} /></div></section>

      <section className="panel span-2"><div className="panel-h"><span>THEME & SKIN</span></div>
        <div className="panel-b"><ThemeBlock state={state} /></div></section>

      <section className="panel"><div className="panel-h"><span>SYSTEM</span></div>
        <div className="panel-b cfg-block">
          <label className="check"><input type="checkbox" checked={s.speak_replies}
            onChange={(e) => patch({ speak_replies: e.target.checked })} />SPEAK REPLIES ALOUD</label>
          <Slider label="CONTEXT WINDOW (TURNS)" value={s.history_limit} min={4} max={200} step={2}
                  onChange={(v) => patch({ history_limit: v })} />
          <div className="row">
            <button className="btn" onClick={() => socket.send("history.clear")}>CLEAR CONVERSATION</button>
            <button className="btn" onClick={() => socket.send("debug.confirm")}>TEST CONFIRM OVERLAY</button>
          </div>
          <div className="muted">
            CLOUD: {state.brains.cloud?.model} @ {state.brains.cloud?.base_url}<br />
            LOCAL: {state.brains.local?.model} @ {state.brains.local?.base_url}<br />
            API keys live in .env only and never reach this screen.
          </div>
        </div></section>
    </div>
  );
}
