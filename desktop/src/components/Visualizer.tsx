// TARS geometric visualizer: four monolith slabs + a live waveform driven by
// output (TARS) and input (mic, Phase 2) levels. Renders on a canvas at 60 fps
// without touching React state.
import { useEffect, useRef } from "react";
import { socket } from "../lib/socket";
import type { PipelineState } from "../lib/types";

export default function Visualizer({ state, height = 220, slabs = true }:
  { state: PipelineState; height?: number; slabs?: boolean }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const target = useRef({ tars: 0, mic: 0 });
  const stateRef = useRef(state);
  stateRef.current = state;

  useEffect(() => socket.onLevel((source, level) => {
    if (source === "mic") target.current.mic = level; else target.current.tars = level;
  }), []);

  useEffect(() => {
    const c = canvas.current!;
    const ctx = c.getContext("2d")!;
    let raf = 0;
    let level = 0;
    let t = 0;
    const history: number[] = new Array(160).fill(0);

    const draw = () => {
      const dpr = window.devicePixelRatio || 1;
      const w = c.clientWidth, h = c.clientHeight;
      if (c.width !== w * dpr || c.height !== h * dpr) { c.width = w * dpr; c.height = h * dpr; }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, w, h);

      const css = getComputedStyle(document.documentElement);
      const accent = css.getPropertyValue("--accent").trim() || "#7FE7FF";
      const dim = css.getPropertyValue("--line").trim() || "#16232B";
      const st = stateRef.current;

      const tgt = Math.max(target.current.tars, target.current.mic);
      level += (tgt - level) * 0.25;
      t += 1 / 60;
      const idle = st === "THINKING" ? 0.18 + 0.12 * Math.sin(t * 6) : st === "STANDBY" ? 0.03 : 0;
      const amp = Math.max(level, idle);
      history.push(amp); history.shift();

      // center line
      ctx.strokeStyle = dim; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(0, h / 2 + 0.5); ctx.lineTo(w, h / 2 + 0.5); ctx.stroke();

      // monolith slabs
      if (slabs) {
        const slabW = Math.min(34, w / 14), gap = slabW * 0.25;
        const total = slabW * 4 + gap * 3;
        const x0 = (w - total) / 2;
        for (let i = 0; i < 4; i++) {
          const phase = Math.sin(t * 3 + i * 1.3) * 0.5 + 0.5;
          const sh = h * (0.45 + 0.4 * amp * (0.6 + 0.4 * phase));
          const x = x0 + i * (slabW + gap);
          const y = (h - sh) / 2;
          ctx.fillStyle = "rgba(255,255,255,0.02)";
          ctx.fillRect(x, y, slabW, sh);
          ctx.strokeStyle = accent; ctx.globalAlpha = 0.35 + 0.65 * amp;
          ctx.strokeRect(x + 0.5, y + 0.5, slabW - 1, sh - 1);
          // segment ticks
          ctx.globalAlpha = 0.25 + amp * 0.5;
          for (let k = 1; k < 4; k++) {
            const yy = y + (sh * k) / 4;
            ctx.beginPath(); ctx.moveTo(x + 3, yy + 0.5); ctx.lineTo(x + slabW - 3, yy + 0.5); ctx.stroke();
          }
          ctx.globalAlpha = 1;
        }
      }

      // waveform (mirrored history bars)
      const n = history.length;
      const bw = w / n;
      ctx.fillStyle = accent;
      for (let i = 0; i < n; i++) {
        const v = history[i];
        const jitter = 0.65 + 0.35 * Math.sin(i * 0.7 + t * 9);
        const bh = Math.max(1, v * h * 0.42 * jitter);
        ctx.globalAlpha = 0.15 + 0.85 * (i / n);
        ctx.fillRect(i * bw, h / 2 - bh, Math.max(1, bw - 1), bh * 2);
      }
      ctx.globalAlpha = 1;
      raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [slabs]);

  return <canvas ref={canvas} className="visualizer" style={{ height }} />;
}
