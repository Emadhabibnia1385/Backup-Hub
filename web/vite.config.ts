import { nasimThemeScript } from '@nyxon/nasim/palette';
import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';
import { languageScript, nasimLanguage } from './nasim-language';

const hub = { target: process.env.HUB_URL ?? 'http://127.0.0.1:8443', secure: false };

export default defineConfig({
  plugins: [
    nasimLanguage(),
    react(),
    tailwindcss(),
    {
      name: 'nasim-theme',
      // The server allows inline scripts by their hash.
      transformIndexHtml: () => [languageScript, nasimThemeScript]
        .map((children) => ({ tag: 'script', children, injectTo: 'head' as const })),
    },
  ],
  // The server has no Node, so the built files are part of the repository.
  build: { outDir: '../hub/static', emptyOutDir: true, chunkSizeWarningLimit: 1500 },
  // Pre-bundling would skip nasimLanguage.
  optimizeDeps: { exclude: ['@nyxon/nasim'] },
  server: { proxy: { '/api': hub } },
});
