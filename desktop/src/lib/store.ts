import type { AppState, ChatMsg, ConfirmCard, Notice } from "./types";

export const initialState: AppState = {
  conn: "connecting",
  settings: null,
  net: { online: true, local_ok: false, probing: true },
  pipeline: { state: "STANDBY", brain: null },
  telemetry: {},
  speech: null,
  plugins: [],
  cards: {},
  confirms: [],
  brains: {},
  chat: [],
  notices: [],
  voiceEngine: null,
  voice: { state: "idle", text: "" },
};

let noticeId = 0;
const MAX_CHAT = 200;

function pushChat(chat: ChatMsg[], m: ChatMsg) {
  const next = [...chat, m];
  return next.length > MAX_CHAT ? next.slice(-MAX_CHAT) : next;
}

// Index of the assistant message for this turn id, searching from the newest end.
function findAssistant(chat: ChatMsg[], id: string) {
  for (let i = chat.length - 1; i >= 0; i--) {
    if (chat[i].id === id && chat[i].role === "assistant") return i;
  }
  return -1;
}

function patchMsg(chat: ChatMsg[], id: string, f: (m: ChatMsg) => ChatMsg) {
  const i = findAssistant(chat, id);
  if (i === -1) return chat;
  const next = chat.slice();
  next[i] = f(next[i]);
  return next;
}

export function reducer(s: AppState, e: any): AppState {
  switch (e.type) {
    case "_conn":
      return { ...s, conn: e.status };
    case "_dismiss_notice":
      return { ...s, notices: s.notices.filter((n) => n.id !== e.id) };

    case "state":
      return {
        ...s,
        settings: e.settings ?? s.settings,
        net: e.net ?? s.net,
        pipeline: e.pipeline ?? s.pipeline,
        telemetry: e.telemetry ?? s.telemetry,
        speech: e.speech ?? s.speech,
        plugins: e.plugins ?? s.plugins,
        confirms: (e.confirms ?? []).map((c: ConfirmCard) => ({ ...c, receivedAt: Date.now() })),
        brains: e.brains ?? s.brains,
        chat: (e.history ?? []).map((t: any) => ({
          id: `${t.id}-${t.role}`, role: t.role, text: t.text, brain: t.brain, private: t.private, ts: t.ts * 1000,
        })),
      };
    case "settings":
      return { ...s, settings: e.settings };
    case "pipeline":
      return { ...s, pipeline: { state: e.state, brain: e.brain } };
    case "net":
      return { ...s, net: { online: e.online, local_ok: e.local_ok, probing: e.probing } };
    case "telemetry": {
      const { type: _t, ...rest } = e;
      return { ...s, telemetry: rest };
    }
    case "voice.engine":
      return { ...s, voiceEngine: { engine: e.engine, voice: e.voice } };
    case "voice.state":
      return { ...s, voice: { state: e.state, text: e.text ?? "" } };

    case "chat.user":
      return { ...s, chat: pushChat(s.chat, { id: `${e.id}-user`, role: "user", text: e.text, ts: Date.now(),
                                               private: e.override === "local" }) };
    case "chat.command":
      return { ...s, chat: pushChat(s.chat, { id: `cmd-${Date.now()}`, role: "user", text: e.text, ts: Date.now() }) };
    case "chat.start":
      // On failover the router starts the same turn again on the other brain. Re-label the
      // existing bubble instead of adding a second one with the same id: a duplicate left the
      // reply streaming into the first (wrong-brain) bubble and an empty one stuck after it.
      if (findAssistant(s.chat, e.id) !== -1) {
        return { ...s, chat: patchMsg(s.chat, e.id, (m) => ({ ...m, brain: e.brain, private: e.private,
                                                                  streaming: true })) };
      }
      return { ...s, chat: pushChat(s.chat, { id: e.id, role: "assistant", text: "", brain: e.brain,
                                               private: e.private, streaming: true, ts: Date.now() }) };
    case "chat.delta":
      return { ...s, chat: patchMsg(s.chat, e.id, (m) => ({ ...m, text: m.text + e.text })) };
    case "chat.done":
      return { ...s, chat: patchMsg(s.chat, e.id, (m) => ({ ...m, streaming: false, interrupted: !!e.interrupted })) };
    case "chat.error":
      return { ...s, chat: pushChat(s.chat, { id: `err-${Date.now()}`, role: "error", text: e.text, ts: Date.now() }) };
    case "chat.system":
      return { ...s, chat: pushChat(s.chat, { id: `sys-${Date.now()}`, role: "system", text: e.text, ts: Date.now() }) };

    case "notice": {
      const n: Notice = { id: ++noticeId, level: e.level ?? "info", text: e.text, ts: Date.now() };
      return { ...s, notices: [...s.notices.slice(-4), n] };
    }
    case "confirm.request":
      return { ...s, confirms: [...s.confirms, { ...(e as ConfirmCard), receivedAt: Date.now() }] };
    case "confirm.resolved":
      return { ...s, confirms: s.confirms.filter((c) => c.id !== e.id) };
    case "plugin.card": {
      const { type: _t, plugin, ...rest } = e;
      return { ...s, cards: { ...s.cards, [plugin]: { ...(s.cards[plugin] ?? {}), ...rest } } };
    }
    default:
      return s;
  }
}
