// TARS — Electron main process.
// Window modes (FULL | HALF | COMPACT | MINI-BAR), pin-on-top, edge snapping,
// window-state persistence, global hotkeys, and launching the Python core.
"use strict";

const { app, BrowserWindow, ipcMain, globalShortcut, screen, shell } = require("electron");
const { spawn } = require("node:child_process");
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");

const DEV = !!process.env.TARS_DEV;
const PORT = Number(process.env.TARS_PORT || 8765);
const SNAP_PX = 24;
const STATE_FILE = () => path.join(app.getPath("userData"), "window-state.json");

/** @type {BrowserWindow | null} */
let win = null;
let backend = null;
let sessionToken = "";
let state = { bounds: null, preset: "FULL", pinned: false, displayId: null };

// ─────────────────────────── persistence ───────────────────────────
function loadState() {
  try { state = { ...state, ...JSON.parse(fs.readFileSync(STATE_FILE(), "utf8")) }; } catch { /* first run */ }
}
let saveTimer = null;
function saveState() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => {
    try { fs.writeFileSync(STATE_FILE(), JSON.stringify(state, null, 2)); } catch (e) { console.error(e); }
  }, 300);
}
function captureBounds() {
  if (!win || win.isMinimized()) return;
  state.bounds = win.getBounds();
  state.displayId = screen.getDisplayMatching(state.bounds).id;
  saveState();
}
function boundsVisible(b) {
  return screen.getAllDisplays().some((d) => {
    const a = d.workArea;
    return b.x + 80 > a.x && b.y + 40 > a.y && b.x < a.x + a.width - 80 && b.y < a.y + a.height - 40;
  });
}

// ─────────────────────────── window presets ───────────────────────────
const MIN = { FULL: [900, 560], HALF: [640, 480], COMPACT: [340, 420], "MINI-BAR": [420, 64] };

function presetBounds(preset) {
  const d = win ? screen.getDisplayMatching(win.getBounds()) : screen.getPrimaryDisplay();
  const a = d.workArea;
  switch (preset) {
    case "HALF":
      return { x: a.x + Math.floor(a.width / 2), y: a.y, width: Math.ceil(a.width / 2), height: a.height };
    case "COMPACT": {
      const w = 420, h = Math.min(680, a.height - 40);
      return { x: a.x + a.width - w - 16, y: a.y + a.height - h - 16, width: w, height: h };
    }
    case "MINI-BAR": {
      const w = Math.min(720, a.width - 32), h = 64;
      return { x: a.x + a.width - w - 16, y: a.y + a.height - h - 16, width: w, height: h };
    }
    default:
      return { ...a };
  }
}

function applyPreset(preset) {
  if (!win || !MIN[preset]) return;
  state.preset = preset;
  if (win.isMaximized()) win.unmaximize();
  const [mw, mh] = MIN[preset];
  win.setMinimumSize(Math.min(mw, 340), Math.min(mh, 64));
  win.setBounds(presetBounds(preset), true);
  captureBounds();
  sendWindowState();
}

function setPinned(pinned) {
  state.pinned = !!pinned;
  // "screen-saver" level keeps TARS above full-screen apps on macOS
  win?.setAlwaysOnTop(state.pinned, process.platform === "darwin" ? "floating" : "screen-saver");
  win?.setVisibleOnAllWorkspaces?.(state.pinned, { visibleOnFullScreen: true });
  saveState();
  sendWindowState();
}

function snapToEdges() {
  if (!win || win.isMaximized() || win.isFullScreen()) return;
  const b = win.getBounds();
  const a = screen.getDisplayMatching(b).workArea;
  let { x, y } = b;
  if (Math.abs(b.x - a.x) < SNAP_PX) x = a.x;
  if (Math.abs(b.y - a.y) < SNAP_PX) y = a.y;
  if (Math.abs(a.x + a.width - (b.x + b.width)) < SNAP_PX) x = a.x + a.width - b.width;
  if (Math.abs(a.y + a.height - (b.y + b.height)) < SNAP_PX) y = a.y + a.height - b.height;
  if (x !== b.x || y !== b.y) win.setPosition(x, y, false);
}

function sendWindowState() {
  win?.webContents.send("tars:window-state", { preset: state.preset, pinned: state.pinned });
}

// ─────────────────────────── backend ───────────────────────────
function startBackend() {
  if (process.env.TARS_NO_BACKEND) return;           // you run `python -m tars` yourself
  const backendDir = app.isPackaged
    ? path.join(process.resourcesPath, "backend")
    : path.resolve(__dirname, "..", "..", "backend");
  const python = process.env.TARS_PYTHON ||
    (fs.existsSync(path.join(backendDir, ".venv")) ?
      path.join(backendDir, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python") :
      (process.platform === "win32" ? "python" : "python3"));
  sessionToken = crypto.randomBytes(24).toString("hex");
  backend = spawn(python, ["-m", "tars"], {
    cwd: backendDir,
    env: { ...process.env, TARS_SESSION_TOKEN: sessionToken, TARS_PORT: String(PORT) },
    stdio: ["ignore", "inherit", "inherit"],
    windowsHide: true,
  });
  backend.on("error", (e) => {
    console.error("[tars] backend failed to start:", e.message);
    sessionToken = "";        // fall back to an externally-run backend, if any
  });
  backend.on("exit", (code) => {
    console.log("[tars] backend exited", code);
    if (code !== 0) sessionToken = "";   // e.g. port taken by a backend you started manually
    backend = null;
  });
}

function stopBackend() {
  if (backend && !backend.killed) backend.kill();
}

// ─────────────────────────── window ───────────────────────────
function createWindow() {
  loadState();
  const initial = state.bounds && boundsVisible(state.bounds) ? state.bounds : presetBounds("COMPACT");

  win = new BrowserWindow({
    ...initial,
    minWidth: 340,
    minHeight: 64,
    frame: false,
    backgroundColor: "#000000",
    show: false,
    title: "TARS",
    icon: path.join(__dirname, "..", process.platform === "win32" ? "tars.ico" : "tars.png"),
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      spellcheck: false,
    },
  });

  if (DEV) win.loadURL("http://127.0.0.1:5173");
  else win.loadFile(path.join(__dirname, "..", "dist", "index.html"));

  win.once("ready-to-show", () => {
    win.show();
    if (state.pinned) setPinned(true);
    sendWindowState();
  });
  win.on("resize", captureBounds);
  win.on("move", captureBounds);
  win.on("moved", snapToEdges);          // fires on drag end (Win/macOS)
  win.on("close", captureBounds);

  // Never navigate the HUD away; open external links in the default browser.
  win.webContents.setWindowOpenHandler(({ url }) => { shell.openExternal(url); return { action: "deny" }; });
  win.webContents.on("will-navigate", (e) => e.preventDefault());
}

// ─────────────────────────── hotkeys ───────────────────────────
const HOTKEYS = {
  "CommandOrControl+Shift+B": "brain.cycle",
  "CommandOrControl+Shift+M": "mic.toggle",
  "CommandOrControl+Shift+S": "speech.stop",
  "CommandOrControl+Shift+Space": "ptt",          // Phase 2: push-to-talk
  "CommandOrControl+Shift+T": "window.toggle",
};

function registerHotkeys() {
  for (const [accel, action] of Object.entries(HOTKEYS)) {
    const ok = globalShortcut.register(accel, () => {
      if (action === "window.toggle") {
        if (win?.isVisible() && win.isFocused()) win.hide(); else { win?.show(); win?.focus(); }
        return;
      }
      win?.webContents.send("tars:hotkey", action);
    });
    if (!ok) console.warn(`[tars] hotkey ${accel} is taken by another app`);
  }
}

// ─────────────────────────── IPC ───────────────────────────
ipcMain.on("tars:config", (e) => { e.returnValue = { port: PORT, token: sessionToken, platform: process.platform }; });
ipcMain.on("tars:preset", (_e, preset) => applyPreset(preset));
ipcMain.on("tars:pin", (_e, pinned) => setPinned(pinned));
ipcMain.on("tars:minimize", () => win?.minimize());
ipcMain.on("tars:close", () => win?.close());
ipcMain.on("tars:toggle-max", () => { if (!win) return; win.isMaximized() ? win.unmaximize() : win.maximize(); });

// ─────────────────────────── lifecycle ───────────────────────────
if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => { if (win) { win.show(); win.focus(); } });
  app.setAppUserModelId("local.tars.hud");   // taskbar uses the TARS icon/shortcut
  app.whenReady().then(() => {
    startBackend();
    createWindow();
    registerHotkeys();
  });
  app.on("window-all-closed", () => app.quit());
  app.on("will-quit", () => { globalShortcut.unregisterAll(); stopBackend(); });
}
