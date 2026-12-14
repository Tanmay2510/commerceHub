import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Vite would rewrite the Host header to localhost:8000. Django compares it with the page's origin when it checks for
// CSRF, so logging in to Django admin would fail.
const django = { target: "http://localhost:8000", changeOrigin: false };

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    strictPort: true,
    // The browser only ever talks to this server, so there is no CORS, exactly as in production (D33).
    // /admin and /static are for Django admin, /media for product images.
    proxy: { "/api": django, "/admin": django, "/static": django, "/media": django },
  },
});
