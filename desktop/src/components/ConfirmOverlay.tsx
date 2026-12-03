import { useEffect, useState } from "react";
import { socket } from "../lib/socket";
import type { ConfirmCard } from "../lib/types";

function Card({ c }: { c: ConfirmCard }) {
  const [pin, setPin] = useState("");
  const [left, setLeft] = useState(c.timeout);
  useEffect(() => {
    const t = setInterval(() => {
      setLeft(Math.max(0, Math.round(c.timeout - (Date.now() - (c.receivedAt ?? Date.now())) / 1000)));
    }, 500);
    return () => clearInterval(t);
  }, [c.timeout, c.receivedAt]);

  const respond = (approved: boolean) => socket.send("confirm.respond", { id: c.id, approved, pin: pin || undefined });

  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      if (e.key === "Escape") respond(false);
      // Enter approves only for non-danger cards; danger requires a deliberate click
      if (e.key === "Enter" && c.severity !== "danger" && !c.require_pin) respond(true);
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  });

  return (
    <div className={`confirm sev-${c.severity}`} role="alertdialog" aria-labelledby={`cf-${c.id}`}>
      <div className="confirm-h">
        <span>ACTION REQUIRES APPROVAL</span>
        <span>SRC: {c.source} · T-{left}s</span>
      </div>
      <div className="confirm-title" id={`cf-${c.id}`}>{c.title}</div>
      {c.detail && <div className="confirm-detail">{c.detail}</div>}
      {c.require_pin && (
        <input className="pin" type="password" inputMode="numeric" autoFocus placeholder="SECURITY PIN"
               value={pin} onChange={(e) => setPin(e.target.value)} />
      )}
      <div className="row end">
        <button className="btn" onClick={() => respond(false)}>DENY [ESC]</button>
        <button className="btn approve" onClick={() => respond(true)} disabled={c.require_pin && !pin}>APPROVE</button>
      </div>
    </div>
  );
}

export default function ConfirmOverlay({ confirms }: { confirms: ConfirmCard[] }) {
  if (!confirms.length) return null;
  return (
    <div className="overlay">
      <Card key={confirms[0].id} c={confirms[0]} />
      {confirms.length > 1 && <div className="overlay-more">+{confirms.length - 1} MORE QUEUED</div>}
    </div>
  );
}
