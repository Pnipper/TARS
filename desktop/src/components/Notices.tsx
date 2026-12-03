import { useEffect } from "react";
import type { Notice } from "../lib/types";

export default function Notices({ notices, dismiss }: { notices: Notice[]; dismiss: (id: number) => void }) {
  useEffect(() => {
    const timers = notices.map((n) => {
      const life = n.level === "error" ? 9000 : 5000;
      return setTimeout(() => dismiss(n.id), Math.max(0, life - (Date.now() - n.ts)));
    });
    return () => timers.forEach(clearTimeout);
  }, [notices, dismiss]);
  return (
    <div className="notices">
      {notices.map((n) => (
        <div key={n.id} className={`notice lvl-${n.level}`} onClick={() => dismiss(n.id)}>
          <span className="k">{n.level.toUpperCase()}</span> {n.text}
        </div>
      ))}
    </div>
  );
}
