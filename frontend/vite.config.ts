/// <reference types="vitest" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/api": { target: process.env.API_TARGET ?? "http://localhost:8000", ws: true } },
  },
  test: { globals: true, environment: "jsdom", setupFiles: ["./src/setupTests.ts"], css: false },
});
