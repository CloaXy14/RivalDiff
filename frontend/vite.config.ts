import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

const devApiProxy = process.env.VITE_DEV_API_PROXY ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": {
        target: devApiProxy,
        changeOrigin: true,
      },
      "/healthz": {
        target: devApiProxy,
        changeOrigin: true,
      },
      "/readyz": {
        target: devApiProxy,
        changeOrigin: true,
      },
    },
  },
  test: {
    environment: "jsdom",
  },
});
