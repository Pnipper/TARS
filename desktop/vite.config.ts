import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

// Production builds get a strict local-only CSP: no remote scripts, styles,
// fonts or connections, except the TARS core on localhost. (Not applied in dev
// because Vite's HMR preamble is an inline script.)
const CSP =
  "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; " +
  "font-src 'self' data:; img-src 'self' data:; " +
  "connect-src 'self' ws://127.0.0.1:* ws://localhost:* http://127.0.0.1:* http://localhost:*";

const cspPlugin = (): Plugin => ({
  name: "tars-csp",
  apply: "build",
  transformIndexHtml: (html) =>
    html.replace("<head>", `<head>\n    <meta http-equiv="Content-Security-Policy" content="${CSP}" />`),
});

// base "./" so the built HUD loads from file:// inside Electron
export default defineConfig({
  plugins: [react(), cspPlugin()],
  base: "./",
  server: { port: 5173, strictPort: true, host: "127.0.0.1" },
  build: { outDir: "dist", emptyOutDir: true },
});
