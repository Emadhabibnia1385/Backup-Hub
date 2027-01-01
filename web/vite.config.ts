import { nasimThemeScript } from '@nyxon/nasim/palette';
import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

const hub = { target: process.env.HUB_URL ?? 'http://127.0.0.1:8443', secure: false };

export default defineConfig({
  plugins: [
    react(),
    tailwindcss(),
    {
      name: 'nasim-theme',
      // The server allows this one inline script by its hash.
      transformIndexHtml: () => [{ tag: 'script', children: nasimThemeScript, injectTo: 'head' }],
    },
  ],
  // The server has no Node, so the built files are part of the repository.
  build: { outDir: '../hub/static', emptyOutDir: true, chunkSizeWarningLimit: 1500 },
  server: { proxy: { '/api': hub } },
});
