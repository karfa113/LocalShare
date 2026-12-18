import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Dev: `npm run dev` proxies the API + WebSocket to the Python host UI on :8000.
// Build: output goes to dist/, which the backend serves (no CDN, fonts are bundled).
export default defineConfig({
  plugins: [react()],
  build: { target: 'es2018', cssTarget: 'chrome69', outDir: 'dist', sourcemap: false },
  server: {
    port: 5173,
    proxy: {
      '/api': { target: 'http://127.0.0.1:8000', changeOrigin: false, ws: true },
    },
  },
});
