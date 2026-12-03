export type BrainMode = "AUTO" | "ONLINE" | "LOCAL";
export type Brain = "cloud" | "local";
export type PipelineState = "STANDBY" | "LISTENING" | "THINKING" | "SPEAKING" | "MUTED";
export type Tab = "HUD" | "MAIL" | "DIAG" | "HOME" | "CALENDAR" | "BOTS" | "CONFIG";
export type Preset = "FULL" | "HALF" | "COMPACT" | "MINI-BAR";

export interface VoiceProfile {
  id: string;
  name: string;
  engine: "fish" | "piper";
  model_id: string;
  speed: number;
  pitch: number;
  volume: number;
  radio_fx: boolean;
}

export interface ThemeSettings {
  preset: string;
  accent_override: string | null;
  scanlines: boolean;
  grid: boolean;
  density: "compact" | "comfortable";
}

export interface Personality { humor: number; honesty: number; verbosity: number }

export interface VoiceInputSettings {
  enabled: boolean;
  wake_mode: "phrase" | "model" | "ptt";
  wake_words: string[];
  command_window_s: number;
  follow_up_s: number;
  barge_in: boolean;
  vad_threshold: number;
  end_silence_ms: number;
  wake_threshold: number;
  input_device: string;
}

// idle · listening (armed) · capturing · transcribing · heard · loading · off · error
export interface VoiceState { state: string; text: string }

export interface Settings {
  mode: BrainMode;
  theme: ThemeSettings;
  personality: Personality;
  voices: VoiceProfile[];
  active_voice_id: string;
  offline_voice_id: string;
  speak_replies: boolean;
  mic_muted: boolean;
  voice_input: VoiceInputSettings;
  history_limit: number;
  enabled_plugins: string[];
}

export interface NetState { online: boolean; local_ok: boolean; probing: boolean }

export interface Telemetry {
  cpu?: number; ram?: number; ram_used_gb?: number; ram_total_gb?: number;
  temp?: number | null; net_down_kbps?: number; net_up_kbps?: number;
}

export interface SpeechStatus {
  fish_configured: boolean; piper_configured: boolean; fish_benched: boolean;
  virtual_audio: boolean; last_engine: string | null; active_voice_id: string;
}

export interface PluginInfo {
  id: string; title: string; tab: string | null; status: string; phase: number;
  permissions: string[]; tools: string[];
}

export interface ConfirmCard {
  id: string; title: string; detail: string; severity: "info" | "warn" | "danger";
  source: string; require_pin: boolean; timeout: number; receivedAt?: number;
}

export interface ChatMsg {
  id: string;
  role: "user" | "assistant" | "system" | "error";
  text: string;
  brain?: Brain | null;
  private?: boolean;
  streaming?: boolean;
  interrupted?: boolean;
  ts: number;
}

export interface Notice { id: number; level: "info" | "warn" | "error"; text: string; ts: number }

export interface BrainInfo { model: string; configured: boolean; base_url: string }

export interface AppState {
  conn: "connecting" | "open" | "closed";
  settings: Settings | null;
  net: NetState;
  pipeline: { state: PipelineState; brain: Brain | null };
  telemetry: Telemetry;
  speech: SpeechStatus | null;
  plugins: PluginInfo[];
  cards: Record<string, Record<string, unknown>>;
  confirms: ConfirmCard[];
  brains: { cloud?: BrainInfo; local?: BrainInfo };
  chat: ChatMsg[];
  notices: Notice[];
  voiceEngine: { engine: string; voice: string } | null;
  voice: VoiceState;
}

export interface TarsBridge {
  config(): { port: number; token: string; platform: string };
  setPreset(p: Preset): void;
  setPinned(p: boolean): void;
  minimize(): void;
  close(): void;
  toggleMax(): void;
  onHotkey(cb: (action: string) => void): () => void;
  onWindowState(cb: (s: { preset: Preset; pinned: boolean }) => void): () => void;
}

declare global {
  interface Window { tars?: TarsBridge }
}
