// Developed By Ernest Manamela
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// The admin UI is built to static assets and served by the Convi-Flow UI
// backend (Task 3). In development, API calls are proxied to that backend.
export default defineConfig({
    plugins: [react()],
    test: {
        globals: true,
        environment: 'jsdom',
        setupFiles: ['./src/setupTests.ts'],
    },
    server: {
        proxy: {
            '/admin': {
                target: 'http://127.0.0.1:8090',
                changeOrigin: true,
            },
        },
    },
});