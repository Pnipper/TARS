import { Fragment, useEffect, useRef } from "react";
import type { ChatMsg } from "../lib/types";

// Minimal, safe markdown-ish rendering: code fences → <pre>, inline `code`, **bold**.
// (Swap for react-markdown later if you want tables etc.)
function renderText(text: string) {
  const parts = text.split(/```(?:[\w+-]*)\n?/);
  return parts.map((part, i) =>
    i % 2 === 1 ? (
      <pre key={i} className="code">{part.replace(/\n$/, "")}</pre>
    ) : (
      <Fragment key={i}>
        {part.split(/(`[^`]+`|\*\*[^*]+\*\*)/).map((seg, j) =>
          seg.startsWith("`") && seg.endsWith("`") ? <code key={j}>{seg.slice(1, -1)}</code>
          : seg.startsWith("**") && seg.endsWith("**") ? <strong key={j}>{seg.slice(2, -2)}</strong>
          : <Fragment key={j}>{seg}</Fragment>,
        )}
      </Fragment>
    ),
  );
}

function tag(m: ChatMsg) {
  if (m.role === "user") return m.private ? "YOU → LOCAL" : "YOU";
  if (m.role === "system") return "SYS";
  if (m.role === "error") return "ERR";
  return m.brain === "local" ? "TARS·LOCAL" : "TARS·CLOUD";
}

export default function ChatLog({ chat, limit }: { chat: ChatMsg[]; limit?: number }) {
  const end = useRef<HTMLDivElement>(null);
  const shown = limit ? chat.slice(-limit) : chat;
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [shown.length, shown[shown.length - 1]?.text]);

  if (!shown.length) {
    return <div className="chat empty">NO TRAFFIC. TYPE BELOW OR SAY “HEY TARS” (PHASE 2).</div>;
  }
  return (
    <div className="chat">
      {shown.map((m) => (
        <div key={m.id} className={`msg role-${m.role} ${m.brain === "local" ? "b-local" : ""} ${m.private ? "private" : ""}`}>
          <div className="msg-meta">
            <span className="who">{tag(m)}</span>
            {m.private && <span className="tag">PRIVATE</span>}
            {m.interrupted && <span className="tag warn">INTERRUPTED</span>}
            <span className="ts">{new Date(m.ts).toLocaleTimeString([], { hour12: false })}</span>
          </div>
          <div className="msg-body">
            {renderText(m.text)}
            {m.streaming && <span className="caret">▍</span>}
          </div>
        </div>
      ))}
      <div ref={end} />
    </div>
  );
}
