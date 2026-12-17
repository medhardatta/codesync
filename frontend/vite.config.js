import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The browser only talks to this one port (5173). Vite forwards API and WebSocket
// traffic to the backend on this same computer, so other laptops (same Wi-Fi) or a
// tunnel only need to reach port 5173.
const backend = "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    host: true, // listen on the network, not only on localhost
    port: 5173,
    allowedHosts: true, // allow tunnel addresses such as *.trycloudflare.com
    proxy: {
      "/rooms": backend,
      "/sessions": backend,
      "/problems": backend,
      "/online": backend,
      "/languages": backend,
      "/ws": { target: backend, ws: true },
    },
  },
});
