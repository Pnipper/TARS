import type { ReactNode } from "react";
import { socket } from "../lib/socket";
import type { AppState, Tab } from "../lib/types";
import ChatLog from "./ChatLog";
import ConfigPanel from "./ConfigPanel";
import Visualizer from "./Visualizer";

function Panel({ title, right, children, className = "" }:
  { title: string; right?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`panel ${className}`}>
      <div className="panel-h"><span>{title}</span>{right && <span className="panel-r">{right}</span>}</div>
      <div className="panel-b">{children}</div>
    </section>
  );
}

export function PipelineBadge({ state }: { state: AppState }) {
  const p = state.pipeline;
  const label = p.state === "THINKING" ? `THINKING [${p.brain === "local" ? "LOCAL" : "ONLINE"}]` : p.state;
  return <span className={`pipe pipe-${p.state.toLowerCase()}`}>{label}</span>;
}

function UpNext({ state }: { state: AppState }) {
  const items = (state.cards.calendar?.up_next as { title: string; start: string }[] | undefined) ?? [];
  if (!items.length) return <div className="muted">CALENDAR MODULE — PHASE 3</div>;
  return (
    <ul className="list">
      {items.map((e, i) => <li key={i}><span className="k">{e.start}</span> {e.title}</li>)}
    </ul>
  );
}

function SystemsPanel({ state }: { state: AppState }) {
  const sp = state.speech;
  const b = state.brains;
  const rows: [string, string, boolean][] = [
    ["CLOUD BRAIN", b.cloud ? `${b.cloud.model}${b.cloud.configured ? "" : " (NO KEY)"}` : "--", !!b.cloud?.configured && state.net.online],
    ["LOCAL BRAIN", b.local ? b.local.model : "--", state.net.local_ok],
    ["FISH AUDIO", sp?.fish_configured ? (sp.fish_benched ? "BENCHED 30s" : "READY") : "NO KEY", !!sp?.fish_configured && !sp.fish_benched],
    ["PIPER (LOCAL TTS)", sp?.piper_configured ? "READY" : "NOT CONFIGURED", !!sp?.piper_configured],
    ["AUDIO OUT", sp?.virtual_audio ? "VIRTUAL (NO DEVICE)" : "LIVE", !sp?.virtual_audio],
  ];
  return (
    <ul className="sys">
      {rows.map(([k, v, ok]) => (
        <li key={k}><span className={`dot ${ok ? "ok" : "bad"}`} /><span className="k">{k}</span><span className="v">{v}</span></li>
      ))}
      {state.plugins.map((p) => (
        <li key={p.id}><span className={`dot ${p.status === "READY" ? "ok" : "idle"}`} />
          <span className="k">{p.title.toUpperCase()}</span><span className="v">{p.status}</span></li>
      ))}
    </ul>
  );
}

function HudView({ state }: { state: AppState }) {
  return (
    <div className="hud-grid">
      <Panel title="TARS // TELEMETRY" right={<PipelineBadge state={state} />} className="span-viz">
        <Visualizer state={state.pipeline.state} height={240} />
      </Panel>
      <Panel title="COMMS LOG" className="span-chat"><ChatLog chat={state.chat} /></Panel>
      <Panel title="UP NEXT"><UpNext state={state} /></Panel>
      <Panel title="SUBSYSTEMS"><SystemsPanel state={state} /></Panel>
    </div>
  );
}

function DiagView({ state }: { state: AppState }) {
  const top = (state.cards.diagnostics?.top_processes as { pid: number; name: string; cpu: number; mem: number }[]) ?? [];
  const t = state.telemetry;
  return (
    <div className="hud-grid">
      <Panel title="VITALS">
        <ul className="sys">
          <li><span className="k">CPU</span><span className="v">{t.cpu ?? "--"}%</span></li>
          <li><span className="k">RAM</span><span className="v">{t.ram_used_gb ?? "--"} / {t.ram_total_gb ?? "--"} GB</span></li>
          <li><span className="k">CPU TEMP</span><span className="v">{t.temp ?? "N/A"}</span></li>
          <li><span className="k">NET ↓/↑</span><span className="v">{t.net_down_kbps ?? 0} / {t.net_up_kbps ?? 0} KB/s</span></li>
        </ul>
        <div className="muted">GPU, S.M.A.R.T., FANS, POWER, LOGS — PHASE 2</div>
      </Panel>
      <Panel title="TOP PROCESSES" className="span-chat">
        <table className="tbl">
          <thead><tr><th>PID</th><th>NAME</th><th>CPU%</th><th>MEM%</th><th /></tr></thead>
          <tbody>
            {top.map((p) => (
              <tr key={p.pid}>
                <td>{p.pid}</td><td>{p.name}</td><td>{p.cpu}</td><td>{p.mem}</td>
                <td><button className="btn danger sm"
                  onClick={() => socket.request("plugin.action", { plugin: "diagnostics", action: "kill", payload: { pid: p.pid } })}>
                  KILL</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </div>
  );
}

function Placeholder({ title, phase }: { title: string; phase: string }) {
  return (
    <div className="placeholder">
      <div className="ph-title">{title}</div>
      <div className="ph-sub">MODULE OFFLINE // {phase}</div>
      <div className="muted">The plugin slot is wired. Implement it in backend/tars/plugins/builtin/.</div>
    </div>
  );
}

export default function Viewport({ state, tab }: { state: AppState; tab: Tab }) {
  switch (tab) {
    case "HUD": return <HudView state={state} />;
    case "DIAG": return <DiagView state={state} />;
    case "CONFIG": return <ConfigPanel state={state} />;
    case "MAIL": return <Placeholder title="MAIL" phase="PHASE 3" />;
    case "HOME": return <Placeholder title="HOME AUTOMATION" phase="PHASE 3" />;
    case "CALENDAR": return <Placeholder title="CALENDAR" phase="PHASE 3" />;
    case "BOTS": return <Placeholder title="LITTLE BOTS" phase="PHASE 4" />;
  }
}
