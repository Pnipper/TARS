// Narrow, typed bridge between the HUD and the Electron main process.
"use strict";
const { contextBridge, ipcRenderer } = require("electron");

const listen = (channel) => (cb) => {
  const h = (_e, data) => cb(data);
  ipcRenderer.on(channel, h);
  return () => ipcRenderer.removeListener(channel, h);
};

contextBridge.exposeInMainWorld("tars", {
  config: () => ipcRenderer.sendSync("tars:config"),
  setPreset: (preset) => ipcRenderer.send("tars:preset", preset),
  setPinned: (pinned) => ipcRenderer.send("tars:pin", !!pinned),
  minimize: () => ipcRenderer.send("tars:minimize"),
  close: () => ipcRenderer.send("tars:close"),
  toggleMax: () => ipcRenderer.send("tars:toggle-max"),
  onHotkey: listen("tars:hotkey"),
  onWindowState: listen("tars:window-state"),
});
