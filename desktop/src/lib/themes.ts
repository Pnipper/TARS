// Theme presets. Each defines its own CLOUD and LOCAL accent so the brain
// switch is always visible: ice-cyan/white online, tactical amber offline.

export interface ThemePreset {
  id: string;
  label: string;
  bg: string;
  panel: string;
  fg: string;
  dim: string;
  line: string;
  cloud: string;
  local: string;
  danger: string;
  ok: string;
}

export const THEMES: ThemePreset[] = [
  { id: "classic-mono", label: "Classic Monochrome", bg: "#000000", panel: "#07080A", fg: "#E6E9EC",
    dim: "#7B828A", line: "#1E2328", cloud: "#F2F5F7", local: "#FFB000", danger: "#FF4040", ok: "#9BE89B" },
  { id: "deep-space-cyan", label: "Deep Space Cyan", bg: "#080A0C", panel: "#0B0F13", fg: "#D8E4EA",
    dim: "#6A7C86", line: "#16232B", cloud: "#7FE7FF", local: "#FF9F1C", danger: "#FF4D4D", ok: "#5CF2B4" },
  { id: "tactical-amber", label: "Tactical Amber", bg: "#050403", panel: "#0C0906", fg: "#EDE3CF",
    dim: "#8A7A60", line: "#2A2015", cloud: "#E8E2D0", local: "#FF7A00", danger: "#FF3B30", ok: "#B8E07A" },
  { id: "high-contrast-light", label: "High-Contrast Light", bg: "#F4F6F7", panel: "#FFFFFF", fg: "#0A0C0E",
    dim: "#5A626A", line: "#C9D0D6", cloud: "#0077A8", local: "#C25E00", danger: "#C8102E", ok: "#167A3E" },
  { id: "stealth", label: "Minimalist Stealth", bg: "#000000", panel: "#030303", fg: "#8A9299",
    dim: "#4A5056", line: "#121416", cloud: "#5FA8B8", local: "#A8743A", danger: "#A83A3A", ok: "#4F8A64" },
];

export function themeVars(presetId: string, accentOverride: string | null, local: boolean): Record<string, string> {
  const t = THEMES.find((x) => x.id === presetId) ?? THEMES[1];
  const accent = local ? t.local : accentOverride || t.cloud;
  return {
    "--bg": t.bg,
    "--panel": t.panel,
    "--fg": t.fg,
    "--dim": t.dim,
    "--line": t.line,
    "--accent": accent,
    "--accent-cloud": accentOverride || t.cloud,
    "--accent-local": t.local,
    "--danger": t.danger,
    "--ok": t.ok,
  };
}
