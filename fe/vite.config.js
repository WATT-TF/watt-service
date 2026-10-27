import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// 개발 서버: /api 를 백엔드(uv run --package watt-be uvicorn watt_be.app:app)로 넘긴다.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/api": process.env.WATT_API_URL || "http://localhost:8000" },
  },
});
