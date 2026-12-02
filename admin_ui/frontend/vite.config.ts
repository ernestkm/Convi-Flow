// Developed By Ernest Manamela
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// The admin UI is built to static assets and served by the Convi-Flow UI
// backend, which also authenticates the operator and proxies the allowlisted
// engine admin API. In development, Vite proxies those routes to that backend.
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
                target: 'http://127.0.0.1:3003',
                changeOrigin: true,
            },
            '/auth': {
                target: 'http://127.0.0.1:3003',
                changeOrigin: true,
            },
        },
    },
});
