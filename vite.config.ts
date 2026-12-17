import path from "node:path";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": path.resolve(__dirname, "src") } },
  // playground.json (every toggle combination, precomputed by the engine) is ~680 KB.
  build: { chunkSizeWarningLimit: 1600 },
});
