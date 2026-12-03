import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

const backend = `http://localhost:${process.env.BACKEND_PORT || 8010}`;

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { host: true, port: 5173, proxy: { "/api": { target: backend, changeOrigin: true }, "/health": { target: backend, changeOrigin: true } } },
});
