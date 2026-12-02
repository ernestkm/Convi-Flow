// Developed By Ernest Manamela
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import App from './App';

function renderAt(path: string) {
    return render(
        <MemoryRouter initialEntries={[path]}>
            <App />
        </MemoryRouter>
    );
}

describe('App routing', () => {
    beforeEach(() => {
        sessionStorage.clear();
        vi.restoreAllMocks();
    });

    it('redirects unauthenticated visitors to the login page', () => {
        renderAt('/');
        expect(screen.getByRole('heading', { name: 'Convi-Flow Admin' })).toBeInTheDocument();
        expect(screen.getByLabelText('Username')).toBeInTheDocument();
        expect(screen.getByLabelText('Password')).toBeInTheDocument();
    });

    it('shows the login error for invalid credentials', async () => {
        const fetchMock = vi.fn().mockResolvedValue({ ok: false, status: 401, json: async () => ({}) });
        vi.stubGlobal('fetch', fetchMock);
        renderAt('/login');
        await userEvent.type(screen.getByLabelText('Username'), 'admin');
        await userEvent.type(screen.getByLabelText('Password'), 'wrong');
        await userEvent.click(screen.getByRole('button', { name: 'Sign in' }));
        expect(await screen.findByRole('alert')).toHaveTextContent('Invalid username or password');
    });

    it('stores the session and renders the dashboard after valid login', async () => {
        const statusPayload = {
            service: { name: 'convi-flow', version: '0.1.0', pid: 1, started_at: '', uptime_sec: 5 },
            calls: { active: [], count: 0 },
            providers: {},
            config: {},
        };
        const fetchMock = vi.fn().mockImplementation(async (input: string) => {
            const body = input.startsWith('/admin/status') ? statusPayload : { status: 'ok' };
            return { ok: true, status: 200, json: async () => body };
        });
        vi.stubGlobal('fetch', fetchMock);
        renderAt('/login');
        await userEvent.type(screen.getByLabelText('Username'), 'admin');
        await userEvent.type(screen.getByLabelText('Password'), 'secret');
        await userEvent.click(screen.getByRole('button', { name: 'Sign in' }));
        expect(await screen.findByRole('heading', { name: 'Dashboard' })).toBeInTheDocument();
        expect(sessionStorage.getItem('convi-flow-admin-session')).toContain('admin');
    });

    it('renders the dashboard directly when a session exists', async () => {
        sessionStorage.setItem('convi-flow-admin-session', JSON.stringify({ user: 'admin', password: 'secret' }));
        const statusPayload = {
            service: { name: 'convi-flow', version: '0.1.0', pid: 1, started_at: '', uptime_sec: 12 },
            calls: { active: [], count: 0 },
            providers: { voicestudio: { reachable: true, status: 200 } },
            config: {},
        };
        const fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => statusPayload });
        vi.stubGlobal('fetch', fetchMock);
        renderAt('/');
        expect(await screen.findByText('voicestudio')).toBeInTheDocument();
        expect(screen.getByText('No active calls.')).toBeInTheDocument();
    });
});