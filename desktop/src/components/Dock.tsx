import { useRef, useState } from "react";
import { socket } from "../lib/socket";
import type { AppState, Tab } from "../lib/types";

const TABS: Tab[] = ["HUD", "MAIL", "DIAG", "HOME", "CALENDAR", "BOTS", "CONFIG"];

export function CommandInput({ state, compact }: { state: AppState; compact?: boolean }) {
  const [text, setText] = useState("");
  const hist = useRef<string[]>([]);
  const idx = useRef(-1);
  const busy = state.pipeline.state === "THINKING" || state.pipeline.state === "SPEAKING";

  const send = () => {
    const t = text.trim();
    if (!t) return;
    socket.send("chat.send", { text: t });
    hist.current = [t, ...hist.current].slice(0, 50);
    idx.current = -1;
    setText("");
  };

  return (
    <div className="cmd">
      <span className="prompt">&gt;</span>
      <input
        value={text}
        placeholder={compact ? "COMMAND…" : "COMMAND OR QUESTION — try “go local”, “ask offline: …”, “set humor to 60”"}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") send();
          else if (e.key === "ArrowUp" && hist.current.length) {
            idx.current = Math.min(idx.current + 1, hist.current.length - 1);
            setText(hist.current[idx.current]);
          } else if (e.key === "ArrowDown") {
            idx.current = Math.max(idx.current - 1, -1);
            setText(idx.current === -1 ? "" : hist.current[idx.current]);
          }
        }}
        spellCheck={false}
      />
      {busy
        ? <button className="btn danger" onClick={() => socket.send("speech.stop")} title="Stop (Esc / Ctrl+Shift+S)">STOP</button>
        : <button className="btn" onClick={send}>SEND</button>}
    </div>
  );
}

const VOICE_LABEL: Record<string, string> = {
  listening: "[LISTENING — GO AHEAD]",
  capturing: "[HEARING YOU…]",
  transcribing: "[PROCESSING SPEECH…]",
  loading: "[LOADING SPEECH MODEL…]",
};

function transcriptText(state: AppState): string {
  const v = state.voice;
  if (state.settings?.mic_muted) return "[MIC MUTED]";
  if (VOICE_LABEL[v.state]) return VOICE_LABEL[v.state];
  if ((v.state === "error" || v.state === "off") && v.text) return `[${v.text.toUpperCase()}]`;
  if (v.state === "heard" && v.text) return v.text;
  const lastUser = [...state.chat].reverse().find((m) => m.role === "user");
  return lastUser?.text ?? "—";
}

export default function Dock({ state, tab, setTab }: { state: AppState; tab: Tab; setTab: (t: Tab) => void }) {
  const live = ["listening", "capturing", "transcribing"].includes(state.voice.state) && !state.settings?.mic_muted;
  return (
    <footer className="dock">
      <div className={`transcript ${live ? "live" : ""}`}>
        <span className="k">TRANSCRIPT</span>
        <span className="v">{transcriptText(state)}</span>
      </div>
      <CommandInput state={state} />
      <nav className="tabs">
        {TABS.map((t) => (
          <button key={t} className={tab === t ? "on" : ""} onClick={() => setTab(t)}>{t}</button>
        ))}
      </nav>
    </footer>
  );
}
