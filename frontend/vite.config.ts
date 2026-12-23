import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Frontend dev server on http://localhost:5173 (must match backend CORS_ORIGINS).
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
  },
});
