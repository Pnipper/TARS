// Single WebSocket to the TARS core with auto-reconnect.
// audio.level events bypass React state (25 Hz) and go to `levels` subscribers.

type Listener = (e: any) => void;

class TarsSocket {
  private ws: WebSocket | null = null;
  private listeners = new Set<Listener>();
  private statusListeners = new Set<(s: "connecting" | "open" | "closed") => void>();
  private levelListeners = new Set<(source: string, level: number) => void>();
  private url = "";
  private retry = 0;
  private reqId = 0;
  private pending = new Map<string, (r: any) => void>();
  private outbox: string[] = [];

  connect() {
    if (this.url) return;   // already connected — React dev mode runs effects twice
    const cfg = window.tars?.config() ?? { port: 8765, token: "", platform: "web" };
    const q = cfg.token ? `?token=${encodeURIComponent(cfg.token)}` : "";
    this.url = `ws://127.0.0.1:${cfg.port}/ws${q}`;
    this.open();
  }

  private open() {
    this.emitStatus("connecting");
    const ws = new WebSocket(this.url);
    this.ws = ws;
    ws.onopen = () => {
      this.retry = 0;
      this.emitStatus("open");
      for (const m of this.outbox.splice(0)) ws.send(m);
    };
    ws.onmessage = (ev) => {
      let e: any;
      try { e = JSON.parse(ev.data); } catch { return; }
      if (e.type === "audio.level") {
        this.levelListeners.forEach((l) => l(e.source, e.level));
        return;
      }
      if ((e.type === "result" || e.type === "plugin.result") && e.req && this.pending.has(e.req)) {
        this.pending.get(e.req)!(e.result);
        this.pending.delete(e.req);
      }
      this.listeners.forEach((l) => l(e));
    };
    ws.onclose = () => {
      this.emitStatus("closed");
      const delay = Math.min(5000, 300 * 2 ** this.retry++);
      setTimeout(() => this.open(), delay);
    };
  }

  send(type: string, data: Record<string, unknown> = {}) {
    const msg = JSON.stringify({ type, ...data });
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(msg);
    else if (this.outbox.length < 50) this.outbox.push(msg);
  }

  request<T = unknown>(type: string, data: Record<string, unknown> = {}): Promise<T> {
    const req = `r${++this.reqId}`;
    return new Promise((resolve) => {
      this.pending.set(req, resolve);
      this.send(type, { ...data, req });
    });
  }

  on(l: Listener) { this.listeners.add(l); return () => { this.listeners.delete(l); }; }
  onStatus(l: (s: "connecting" | "open" | "closed") => void) { this.statusListeners.add(l); return () => { this.statusListeners.delete(l); }; }
  onLevel(l: (source: string, level: number) => void) { this.levelListeners.add(l); return () => { this.levelListeners.delete(l); }; }
  private emitStatus(s: "connecting" | "open" | "closed") { this.statusListeners.forEach((l) => l(s)); }
}

export const socket = new TarsSocket();
