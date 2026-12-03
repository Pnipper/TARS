// Corner widget / side panel (COMPACT) and single-row MINI-BAR layouts.
// Secondary panels collapse; only brain badge, waveform, critical alerts and
// the quick-command input remain.
import type { Layout } from "../App";
import type { AppState, BrainMode, Preset } from "../lib/types";
import ChatLog from "./ChatLog";
import { CommandInput } from "./Dock";
import { BrainPill, WindowControls } from "./Header";
import { PipelineBadge } from "./Viewport";
import Visualizer from "./Visualizer";

interface Props {
  state: AppState;
  setMode: (m: BrainMode) => void;
  toggleMic: () => void;
  win: { preset: Preset; pinned: boolean };
  layout: Layout;
}

export default function CompactView({ state, setMode, toggleMic, win, layout }: Props) {
  const s = state.settings!;
  const alert = [...state.notices].reverse().find((n) => n.level !== "info");

  if (layout === "minibar") {
    return (
      <div className="minibar drag">
        <span className="logo">TARS</span>
        <button className={`mini-brain no-drag mode-${s.mode.toLowerCase()}`}
                onClick={() => setMode(s.mode === "AUTO" ? "ONLINE" : s.mode === "ONLINE" ? "LOCAL" : "AUTO")}
                title="Cycle brain (Ctrl+Shift+B)">
          {s.mode === "LOCAL" ? "LOCAL" : s.mode}
        </button>
        <div className="mini-wave"><Visualizer state={state.pipeline.state} height={40} slabs={false} /></div>
        <PipelineBadge state={state} />
        <div className="no-drag mini-cmd"><CommandInput state={state} compact /></div>
        <button className={`mic no-drag ${s.mic_muted ? "muted" : ""}`} onClick={toggleMic}>{s.mic_muted ? "MUTED" : "MIC"}</button>
        <WindowControls win={win} />
      </div>
    );
  }

  return (
    <div className="compact">
      <div className="compact-h drag">
        <span className="logo">TARS</span>
        <WindowControls win={win} />
      </div>
      <div className="no-drag compact-brain"><BrainPill mode={s.mode} setMode={setMode} compact /></div>
      <section className="panel">
        <div className="panel-h">
          <span>{s.voices.find((v) => v.id === s.active_voice_id)?.name ?? "VOICE"}</span>
          <PipelineBadge state={state} />
        </div>
        <div className="panel-b"><Visualizer state={state.pipeline.state} height={130} /></div>
      </section>
      {alert && <div className={`notice lvl-${alert.level} inline`}>{alert.text}</div>}
      <section className="panel grow">
        <div className="panel-h"><span>COMMS</span>
          <button className={`mic sm ${s.mic_muted ? "muted" : ""}`} onClick={toggleMic}>{s.mic_muted ? "MIC MUTED" : "MIC LIVE"}</button>
        </div>
        <div className="panel-b"><ChatLog chat={state.chat} limit={6} /></div>
      </section>
      <CommandInput state={state} compact />
    </div>
  );
}
