import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The development server of scripts/dev/dev.py
const server = "http://127.0.0.1:8090";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: {
    outDir: "../backend/src/pfm/web",
    emptyOutDir: true,
    // The content policy allows only separate files.
    assetsInlineLimit: 0,
    // The files come from this computer, so one large file is not slow.
    chunkSizeWarningLimit: 2000,
  },
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    // The user guide is a part of the interface.
    fs: { allow: [".", "../docs"] },
    // The server accepts only its own address, so the requests must look as if they came from there.
    proxy: { "/api": { target: server, changeOrigin: true, headers: { Origin: server } } },
  },
  test: {
    environment: "jsdom",
    environmentOptions: { jsdom: { url: "http://127.0.0.1:8080/" } },
    setupFiles: "./src/test-setup.ts",
    // Only to notice a test that hangs. A busy computer may need several times as long as usual.
    testTimeout: 30_000,
    restoreMocks: true,
    unstubGlobals: true,
  },
});
