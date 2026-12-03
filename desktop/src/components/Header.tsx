import { useEffect, useState } from "react";
import { socket } from "../lib/socket";
import type { AppState, BrainMode, Preset } from "../lib/types";

interface Props {
  state: AppState;
  setMode: (m: BrainMode) => void;
  toggleMic: () => void;
  win: { preset: Preset; pinned: boolean };
  openConfig?: () => void;
  compact?: boolean;
}

export const MODE_LABEL: Record<BrainMode, string> = {
  AUTO: "AUTO",
  ONLINE: "ONLINE // CLOUD",
  LOCAL: "OFFLINE // LOCAL-UNCENSORED",
};

export function BrainPill({ mode, setMode, compact }: { mode: BrainMode; setMode: (m: BrainMode) => void; compact?: boolean }) {
  const modes: BrainMode[] = ["AUTO", "ONLINE", "LOCAL"];
  return (
    <div className="brain-pill" role="radiogroup" aria-label="Active brain">
      {modes.map((m) => (
        <button key={m} role="radio" aria-checked={mode === m}
                className={`seg ${mode === m ? "on" : ""} seg-${m.toLowerCase()}`}
                onClick={() => setMode(m)} title={MODE_LABEL[m]}>
          {compact ? (m === "LOCAL" ? "LOCAL" : m) : MODE_LABEL[m]}
        </button>
      ))}
    </div>
  );
}

export function VoiceBadge({ state }: { state: AppState }) {
  const s = state.settings!;
  const active = s.voices.find((v) => v.id === s.active_voice_id);
  const engine = state.voiceEngine?.engine;
  const fellBack = active?.engine === "fish" && engine === "piper";
  return (
    <label className="voice-badge" title="Active voice">
      <span className="k">VOICE</span>
      <select value={s.active_voice_id}
              onChange={(e) => socket.send("settings.patch", { patch: { active_voice_id: e.target.value } })}>
        {s.voices.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
      </select>
      {fellBack && <span className="tag warn" title="Fish Audio unavailable or blocked by LOCAL mode">LOCAL FALLBACK</span>}
    </label>
  );
}

function Clock() {
  const [now, setNow] = useState(new Date());
  useEffect(() => { const t = setInterval(() => setNow(new Date()), 1000); return () => clearInterval(t); }, []);
  return <span className="clock">{now.toLocaleTimeString([], { hour12: false })}</span>;
}

function Tick({ k, v, warn }: { k: string; v: string; warn?: boolean }) {
  return <span className={`tick ${warn ? "warn" : ""}`}><span className="k">{k}</span><span className="v">{v}</span></span>;
}

export function WindowControls({ win }: { win: { preset: Preset; pinned: boolean } }) {
  if (!window.tars) return null;
  const presets: Preset[] = ["FULL", "HALF", "COMPACT", "MINI-BAR"];
  return (
    <div className="win-ctl no-drag">
      {presets.map((p) => (
        <button key={p} className={win.preset === p ? "on" : ""} onClick={() => window.tars!.setPreset(p)} title={`Window: ${p}`}>
          {p === "MINI-BAR" ? "BAR" : p.slice(0, 4)}
        </button>
      ))}
      <button className={win.pinned ? "on" : ""} onClick={() => window.tars!.setPinned(!win.pinned)} title="Pin on top">PIN</button>
      <button onClick={() => window.tars!.minimize()} title="Minimize">—</button>
      <button className="close" onClick={() => window.tars!.close()} title="Close">✕</button>
    </div>
  );
}

export default function Header({ state, setMode, toggleMic, win, openConfig }: Props) {
  const s = state.settings!;
  const t = state.telemetry;
  const p = s.personality;
  const net = state.net;
  const netLabel = s.mode === "LOCAL" ? "AIR-GAP" : net.online ? "NET OK" : "NET DOWN";

  return (
    <header className="header drag">
      <div className="h-left no-drag">
        <span className="logo">TARS</span>
        <BrainPill mode={s.mode} setMode={setMode} />
        <VoiceBadge state={state} />
      </div>

      <div className="h-mid">
        <Tick k="CPU" v={t.cpu != null ? `${t.cpu.toFixed(0)}%` : "--"} warn={(t.cpu ?? 0) > 90} />
        <Tick k="RAM" v={t.ram != null ? `${t.ram.toFixed(0)}%` : "--"} warn={(t.ram ?? 0) > 90} />
        <Tick k="TEMP" v={t.temp != null ? `${t.temp.toFixed(0)}°` : "--"} warn={(t.temp ?? 0) > 85} />
        <Tick k="LINK" v={netLabel} warn={s.mode !== "LOCAL" && !net.online} />
        <Tick k="LOCAL LLM" v={net.local_ok ? "UP" : "DOWN"} warn={!net.local_ok} />
        <button className={`mic no-drag ${s.mic_muted ? "muted" : ""}`} onClick={toggleMic}
                title="Mic kill-switch (Ctrl+Shift+M)">
          {s.mic_muted ? "MIC MUTED" : "MIC LIVE"}
        </button>
        <button className="dials no-drag" onClick={openConfig} title="Personality dials">
          <span>HUM {p.humor}</span><span>HON {p.honesty}</span><span>VERB {p.verbosity}</span>
        </button>
        <Clock />
      </div>

      <WindowControls win={win} />
    </header>
  );
}
