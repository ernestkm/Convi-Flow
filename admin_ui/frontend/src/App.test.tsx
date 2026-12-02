// Developed By Ernest Manamela
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from './App';

function renderAt(path: string) {
    return render(
        <MemoryRouter initialEntries={[path]}>
            <App />
        </MemoryRouter>
    );
}

function jsonResponse(body: unknown, status = 200) {
    return {
        ok: status >= 200 && status < 300,
        status,
        json: async () => body,
    };
}

const STATUS_PAYLOAD = {
    service: { name: 'convi-flow', version: '0.1.0', pid: 1, started_at: '', uptime_sec: 5 },
    calls: { active: [], count: 0 },
    providers: {},
    config: {},
};

describe('App routing', () => {
    beforeEach(() => {
        vi.restoreAllMocks();
    });

    afterEach(() => {
        vi.unstubAllGlobals();
    });

    it('redirects unauthenticated visitors to the login page', async () => {
        vi.stubGlobal(
            'fetch',
            vi.fn().mockResolvedValue(jsonResponse({ authenticated: false }, 401))
        );
        renderAt('/');
        expect(await screen.findByRole('heading', { name: 'Convi-Flow Admin' })).toBeInTheDocument();
        expect(screen.getByLabelText('Username')).toBeInTheDocument();
        expect(screen.getByLabelText('Password')).toBeInTheDocument();
    });

    it('shows the login error for invalid credentials', async () => {
        const fetchMock = vi.fn().mockImplementation(async (input: string) => {
            if (String(input) === '/auth/session') {
                return jsonResponse({ authenticated: false }, 401);
            }
            return jsonResponse({ detail: 'Invalid username or password' }, 401);
        });
        vi.stubGlobal('fetch', fetchMock);
        renderAt('/login');
        await userEvent.type(await screen.findByLabelText('Username'), 'admin');
        await userEvent.type(screen.getByLabelText('Password'), 'wrong');
        await userEvent.click(screen.getByRole('button', { name: 'Sign in' }));
        expect(await screen.findByRole('alert')).toHaveTextContent('Invalid username or password');
    });

    it('starts a session and renders the dashboard after valid login', async () => {
        const fetchMock = vi.fn().mockImplementation(async (input: string) => {
            const url = String(input);
            if (url === '/auth/session') return jsonResponse({ authenticated: false }, 401);
            if (url === '/auth/login') return jsonResponse({ user: 'admin' });
            if (url.startsWith('/admin/status')) return jsonResponse(STATUS_PAYLOAD);
            return jsonResponse({});
        });
        vi.stubGlobal('fetch', fetchMock);
        renderAt('/login');
        await userEvent.type(await screen.findByLabelText('Username'), 'admin');
        await userEvent.type(screen.getByLabelText('Password'), 'secret');
        await userEvent.click(screen.getByRole('button', { name: 'Sign in' }));
        expect(await screen.findByRole('heading', { name: 'Dashboard' })).toBeInTheDocument();
        expect(fetchMock).toHaveBeenCalledWith(
            '/auth/login',
            expect.objectContaining({ method: 'POST', credentials: 'same-origin' })
        );
    });

    it('renders the dashboard directly when a session cookie is present', async () => {
        const statusPayload = {
            ...STATUS_PAYLOAD,
            service: { ...STATUS_PAYLOAD.service, uptime_sec: 12 },
            providers: { voicestudio: { reachable: true, status: 200 } },
        };
        const fetchMock = vi.fn().mockImplementation(async (input: string) => {
            const url = String(input);
            if (url === '/auth/session') {
                return jsonResponse({ authenticated: true, user: 'admin' });
            }
            if (url.startsWith('/admin/status')) return jsonResponse(statusPayload);
            return jsonResponse({});
        });
        vi.stubGlobal('fetch', fetchMock);
        renderAt('/');
        expect(await screen.findByText('voicestudio')).toBeInTheDocument();
        expect(screen.getByText('No active calls.')).toBeInTheDocument();
    });

    it('loads the configuration file editor for an authenticated operator', async () => {
        const fetchMock = vi.fn().mockImplementation(async (input: string) => {
            const url = String(input);
            if (url === '/auth/session') {
                return jsonResponse({ authenticated: true, user: 'admin' });
            }
            if (url === '/admin/config/file') {
                return jsonResponse({
                    path: '/srv/convi-flow/config/convi-flow.yaml',
                    writable: true,
                    content: 'service:\n  name: convi-flow\n',
                });
            }
            return jsonResponse({});
        });
        vi.stubGlobal('fetch', fetchMock);
        renderAt('/config');
        const editor = await screen.findByLabelText('Configuration file');
        await waitFor(() =>
            expect(editor).toHaveValue('service:\n  name: convi-flow\n')
        );
        expect(screen.getByText('/srv/convi-flow/config/convi-flow.yaml')).toBeInTheDocument();
    });

    it('renders recent log output for an authenticated operator', async () => {
        const fetchMock = vi.fn().mockImplementation(async (input: string) => {
            const url = String(input);
            if (url === '/auth/session') {
                return jsonResponse({ authenticated: true, user: 'admin' });
            }
            if (url.startsWith('/admin/logs')) {
                return jsonResponse({ lines: ['service started', 'media listener ready'], count: 2 });
            }
            return jsonResponse({});
        });
        vi.stubGlobal('fetch', fetchMock);
        renderAt('/logs');
        expect(await screen.findByText(/service started/)).toBeInTheDocument();
        expect(screen.getByText('2 lines')).toBeInTheDocument();
    });
});
