import { defineConfig, loadEnv } from "vite";
import { session } from "./api/session.js";

export default defineConfig(({ mode }) => {
  const base = loadEnv(mode, process.cwd()).VITE_API_BASE_URL || "http://127.0.0.1:8000";
  function configure(server) {
    server.middlewares.use("/api/session", (req, res) => session(req, res, base));
  }
  return { plugins: [{ name: "eden-session", configureServer: configure, configurePreviewServer: configure }] };
});
