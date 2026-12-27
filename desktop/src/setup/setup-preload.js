const { contextBridge, ipcRenderer } = require("electron");

/** Bridge for the first-run setup page only. */
contextBridge.exposeInMainWorld("setup", {
  systemInfo: () => ipcRenderer.invoke("setup:system-info"),
  checkKey: (provider, key) => ipcRenderer.invoke("setup:check-key", provider, key),
  finish: (payload) => ipcRenderer.invoke("setup:finish", payload),
  packs: () => ipcRenderer.invoke("setup:packs"),
});
