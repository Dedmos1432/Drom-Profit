import { fileURLToPath } from 'node:url';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

const fromProject = (path: string) => fileURLToPath(new URL(path, import.meta.url));

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: { '@': fromProject('./src') },
  },
  server: {
    fs: { allow: [fromProject('./'), fromProject('../shared/'), fromProject('../assets/body/')] },
  },
  build: {
    rollupOptions: {
      input: {
        main: fromProject('./index.html'),
        showcase: fromProject('./demo-showcase.html'),
      },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
  },
});
