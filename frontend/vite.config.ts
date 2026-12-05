import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// `npm run dev` serves the UI on :5173 and forwards API/media calls to a
// running `dcc-segment web` (port 8765). `npm run build` writes the bundle
// into the Python package so `dcc-segment web` serves it with no Node needed.
export default defineConfig({
  plugins: [react()],
  build: {
    outDir: "../src/dcc_segmenter/web/static",
    emptyOutDir: true,
  },
  server: {
    proxy: {
      "/api": "http://127.0.0.1:8765",
      "/media": "http://127.0.0.1:8765",
    },
  },
});
