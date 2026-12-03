import { useCallback, useEffect, useMemo, useReducer, useState } from "react";
import { socket } from "./lib/socket";
import { initialState, reducer } from "./lib/store";
import { themeVars } from "./lib/themes";
import type { BrainMode, Preset, Tab } from "./lib/types";
import Header from "./components/Header";
import Viewport from "./components/Viewport";
import Dock from "./components/Dock";
import ConfirmOverlay from "./components/ConfirmOverlay";
import Notices from "./components/Notices";
import CompactView from "./components/CompactView";

export type Layout = "full" | "compact" | "minibar";
const NEXT_MODE: Record<BrainMode, BrainMode> = { AUTO: "ONLINE", ONLINE: "LOCAL", LOCAL: "AUTO" };

function useLayout(): Layout {
  const calc = (): Layout =>
    window.innerHeight < 120 ? "minibar" : window.innerWidth < 760 || window.innerHeight < 480 ? "compact" : "full";
  const [layout, setLayout] = useState<Layout>(calc);
  useEffect(() => {
    const on = () => setLayout(calc());
    window.addEventListener("resize", on);
    return () => window.removeEventListener("resize", on);
  }, []);
  return layout;
}

export default function App() {
  const [state, dispatch] = useReducer(reducer, initialState);
  const [tab, setTab] = useState<Tab>("HUD");
  const [win, setWin] = useState<{ preset: Preset; pinned: boolean }>({ preset: "FULL", pinned: false });
  const layout = useLayout();
  const s = state.settings;

  // ── socket wiring ────────────────────────────────────────
  useEffect(() => {
    const offE = socket.on(dispatch);
    const offS = socket.onStatus((status) => dispatch({ type: "_conn", status }));
    socket.connect();
    return () => { offE(); offS(); };
  }, []);

  // ── electron bridge ──────────────────────────────────────
  const setMode = useCallback((mode: BrainMode) => socket.send("brain.set", { mode }), []);
  const toggleMic = useCallback(() => {
    if (s) socket.send("settings.patch", { patch: { mic_muted: !s.mic_muted } });
  }, [s]);

  useEffect(() => {
    const offW = window.tars?.onWindowState(setWin);
    const offH = window.tars?.onHotkey((action) => {
      if (action === "brain.cycle" && s) setMode(NEXT_MODE[s.mode]);
      else if (action === "mic.toggle") toggleMic();
      else if (action === "speech.stop") socket.send("speech.stop");
      else if (action === "ptt") socket.send("plugin.action", { plugin: "stt_wakeword", action: "ptt", payload: {} });
    });
    return () => { offW?.(); offH?.(); };
  }, [s, setMode, toggleMic]);

  // Esc = barge-in (stop speaking) when no overlay is open
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      if (e.key === "Escape" && state.confirms.length === 0) socket.send("speech.stop");
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, [state.confirms.length]);

  const dismissNotice = useCallback((id: number) => dispatch({ type: "_dismiss_notice", id }), []);

  // ── theme + brain accent ─────────────────────────────────
  const effectiveLocal = !!s && (s.mode === "LOCAL" || !state.net.online || state.pipeline.brain === "local");
  const vars = useMemo(
    () => themeVars(s?.theme.preset ?? "deep-space-cyan", s?.theme.accent_override ?? null, effectiveLocal),
    [s?.theme.preset, s?.theme.accent_override, effectiveLocal],
  );
  useEffect(() => {
    const root = document.documentElement;
    Object.entries(vars).forEach(([k, v]) => root.style.setProperty(k, v));
    root.dataset.scanlines = String(s?.theme.scanlines ?? true);
    root.dataset.grid = String(s?.theme.grid ?? true);
    root.dataset.density = s?.theme.density ?? "comfortable";
    root.dataset.brain = effectiveLocal ? "local" : "cloud";
  }, [vars, s?.theme.scanlines, s?.theme.grid, s?.theme.density, effectiveLocal]);

  if (!s) {
    return (
      <div className="boot">
        <div className="boot-title">TARS</div>
        <div className="boot-sub">{state.conn === "open" ? "SYNCING…" : "ESTABLISHING LINK TO CORE…"}</div>
        <div className="boot-hint">Backend: <code>python -m tars</code> on 127.0.0.1:8765</div>
      </div>
    );
  }

  const common = { state, setMode, toggleMic, win };

  return (
    <div className={`app layout-${layout}`}>
      <div className="fx-grid" />
      <div className="fx-scan" />
      {layout === "full" ? (
        <>
          <Header {...common} openConfig={() => setTab("CONFIG")} />
          <main className="viewport">
            <Viewport state={state} tab={tab} />
          </main>
          <Dock state={state} tab={tab} setTab={setTab} />
        </>
      ) : (
        <CompactView {...common} layout={layout} />
      )}
      <ConfirmOverlay confirms={state.confirms} />
      <Notices notices={state.notices} dismiss={dismissNotice} />
      {state.conn !== "open" && <div className="link-lost">LINK TO CORE LOST — RECONNECTING</div>}
    </div>
  );
}
