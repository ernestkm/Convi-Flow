// Developed By Ernest Manamela
import { render, screen, waitFor, within } from '@testing-library/react';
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

    it('shows the serving Agent for active calls', async () => {
        const statusPayload = {
            ...STATUS_PAYLOAD,
            calls: {
                active: [
                    {
                        call_uuid: '6d5649b7-badf-47da-befd-5c56e1d06fb7',
                        agent_slug: 'sales',
                        remote: '127.0.0.1:5060',
                        started_at: '2026-12-01T10:00:00+00:00',
                        age_sec: 12,
                    },
                ],
                count: 1,
            },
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
        expect(await screen.findByText(/sales · 127\.0\.0\.1:5060/)).toBeInTheDocument();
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

    it('renders call history with summary and lifecycle fields', async () => {
        const fetchMock = vi.fn().mockImplementation(async (input: string) => {
            const url = String(input);
            if (url === '/auth/session') {
                return jsonResponse({ authenticated: true, user: 'admin' });
            }
            if (url === '/admin/calls/summary') {
                return jsonResponse({ total: 2, outcomes: { active: 1, completed: 1 } });
            }
            if (url.startsWith('/admin/calls?')) {
                return jsonResponse({
                    calls: [
                        {
                            call_uuid: '6d5649b7-badf-47da-befd-5c56e1d06fb7',
                            agent_slug: 'reception',
                            direction: 'inbound',
                            started_at: '2026-12-01T10:00:00+00:00',
                            ended_at: '2026-12-01T10:01:30+00:00',
                            duration_sec: 90,
                            outcome: 'completed',
                            hangup_cause: 'NORMAL_CLEARING',
                        },
                        {
                            call_uuid: '0f4b8c1e-2d3a-4b5c-8d9e-0a1b2c3d4e5f',
                            agent_slug: 'sales',
                            direction: 'outbound',
                            started_at: '2026-12-01T10:05:00+00:00',
                            ended_at: null,
                            duration_sec: 0,
                            outcome: 'active',
                            hangup_cause: null,
                        },
                    ],
                    count: 2,
                    limit: 25,
                    offset: 0,
                });
            }
            return jsonResponse({});
        });
        vi.stubGlobal('fetch', fetchMock);
        renderAt('/calls');
        expect(await screen.findByRole('heading', { name: 'Call History' })).toBeInTheDocument();
        expect(await screen.findByText('6d5649b7-badf-47da-befd-5c56e1d06fb7')).toBeInTheDocument();
        expect(screen.getByText('reception')).toBeInTheDocument();
        expect(screen.getByText('sales')).toBeInTheDocument();
        expect(screen.getAllByText('completed')).toHaveLength(2);
        expect(screen.getByText('1m 30s')).toBeInTheDocument();
        expect(screen.getByText('2 total calls')).toBeInTheDocument();
        expect(fetchMock).toHaveBeenCalledWith(
            '/admin/calls?limit=25&offset=0',
            expect.objectContaining({ credentials: 'same-origin' })
        );
        expect(screen.getByRole('link', { name: 'Call History' })).toHaveAttribute('href', '/calls');
    });

    it('opens a call detail with its tool calls', async () => {
        const call = {
            call_uuid: '6d5649b7-badf-47da-befd-5c56e1d06fb7',
            agent_slug: 'reception',
            direction: 'inbound',
            started_at: '2026-12-01T10:00:00+00:00',
            ended_at: '2026-12-01T10:01:30+00:00',
            duration_sec: 90,
            outcome: 'completed',
            hangup_cause: 'NORMAL_CLEARING',
        };
        const fetchMock = vi.fn().mockImplementation(async (input: string) => {
            const url = String(input);
            if (url === '/auth/session') {
                return jsonResponse({ authenticated: true, user: 'admin' });
            }
            if (url === '/admin/calls/summary') {
                return jsonResponse({ total: 1, outcomes: { completed: 1 } });
            }
            if (url.startsWith('/admin/tool-calls?')) {
                return jsonResponse({
                    tool_calls: [
                        {
                            id: 7,
                            call_uuid: call.call_uuid,
                            agent_slug: 'reception',
                            tool: 'transfer',
                            status: 'ok',
                            detail: '{"destination":"1001"}',
                            created_at: '2026-12-01T10:01:00+00:00',
                        },
                    ],
                    count: 1,
                    limit: 50,
                    offset: 0,
                });
            }
            if (url.startsWith('/admin/calls?')) {
                return jsonResponse({ calls: [call], count: 1, limit: 25, offset: 0 });
            }
            return jsonResponse({});
        });
        vi.stubGlobal('fetch', fetchMock);
        renderAt('/calls');
        await userEvent.click(
            await screen.findByRole('button', { name: `View call ${call.call_uuid}` })
        );
        const detail = await screen.findByRole('region', { name: 'Call detail' });
        expect(await screen.findByText('transfer')).toBeInTheDocument();
        expect(screen.getByText('{"destination":"1001"}')).toBeInTheDocument();
        expect(within(detail).getByText('NORMAL_CLEARING')).toBeInTheDocument();
        expect(fetchMock).toHaveBeenCalledWith(
            `/admin/tool-calls?limit=50&call_uuid=${call.call_uuid}`,
            expect.objectContaining({ credentials: 'same-origin' })
        );
    });

    it('filters and pages through call history', async () => {
        const fullPage = Array.from({ length: 25 }, (_, index) => ({
            call_uuid: `00000000-0000-4000-8000-${String(index).padStart(12, '0')}`,
            agent_slug: 'reception',
            direction: 'inbound',
            started_at: '2026-12-01T10:00:00+00:00',
            ended_at: null,
            duration_sec: 0,
            outcome: 'active',
            hangup_cause: null,
        }));
        const fetchMock = vi.fn().mockImplementation(async (input: string) => {
            const url = String(input);
            if (url === '/auth/session') {
                return jsonResponse({ authenticated: true, user: 'admin' });
            }
            if (url === '/admin/calls/summary') {
                return jsonResponse({ total: 26, outcomes: { active: 25, completed: 1 } });
            }
            if (url === '/admin/calls?limit=25&offset=25') {
                return jsonResponse({
                    calls: [
                        {
                            call_uuid: '11111111-1111-4111-8111-111111111111',
                            agent_slug: 'sales',
                            direction: 'outbound',
                            started_at: '2026-12-01T09:00:00+00:00',
                            ended_at: '2026-12-01T09:00:05+00:00',
                            duration_sec: 5,
                            outcome: 'completed',
                            hangup_cause: null,
                        },
                    ],
                    count: 1,
                    limit: 25,
                    offset: 25,
                });
            }
            if (url === '/admin/calls?limit=25&offset=0&agent=sales') {
                return jsonResponse({ calls: [], count: 0, limit: 25, offset: 0 });
            }
            if (url.startsWith('/admin/calls?')) {
                return jsonResponse({ calls: fullPage, count: 25, limit: 25, offset: 0 });
            }
            return jsonResponse({});
        });
        vi.stubGlobal('fetch', fetchMock);
        renderAt('/calls');
        expect(await screen.findByRole('heading', { name: 'Call History' })).toBeInTheDocument();
        await userEvent.click(await screen.findByRole('button', { name: 'Next' }));
        expect(await screen.findByText('11111111-1111-4111-8111-111111111111')).toBeInTheDocument();
        await userEvent.type(screen.getByLabelText('Filter by agent'), 'sales');
        await userEvent.click(screen.getByRole('button', { name: 'Apply' }));
        expect(await screen.findByText('No calls match this filter.')).toBeInTheDocument();
        expect(fetchMock).toHaveBeenCalledWith(
            '/admin/calls?limit=25&offset=0&agent=sales',
            expect.objectContaining({ credentials: 'same-origin' })
        );
    });

    it('renders the tool catalog with argument metadata', async () => {
        const fetchMock = vi.fn().mockImplementation(async (input: string) => {
            const url = String(input);
            if (url === '/auth/session') {
                return jsonResponse({ authenticated: true, user: 'admin' });
            }
            if (url === '/admin/tools') {
                return jsonResponse({
                    tools: [
                        {
                            name: 'transfer',
                            description: 'Transfer the active call to an allowed extension.',
                            parameters: {
                                type: 'object',
                                properties: {
                                    destination: {
                                        type: 'string',
                                        description: 'Extension to transfer the call to.',
                                    },
                                    leg: { type: 'string', enum: ['aleg', 'bleg', 'both'] },
                                },
                                required: ['destination'],
                                additionalProperties: false,
                            },
                        },
                    ],
                });
            }
            if (url === '/admin/tool-calls/summary') {
                return jsonResponse({ total: 1, statuses: { ok: 1 } });
            }
            if (url.startsWith('/admin/tool-calls?')) {
                return jsonResponse({
                    tool_calls: [
                        {
                            id: 1,
                            call_uuid: '6d5649b7-badf-47da-befd-5c56e1d06fb7',
                            agent_slug: 'reception',
                            tool: 'transfer',
                            status: 'ok',
                            detail: '{"destination": "1001"}',
                            created_at: '2026-12-01T10:00:00+00:00',
                        },
                    ],
                    count: 1,
                    limit: 25,
                    offset: 0,
                });
            }
            return jsonResponse({});
        });
        vi.stubGlobal('fetch', fetchMock);
        renderAt('/tools');
        expect(await screen.findByRole('heading', { name: 'Tools' })).toBeInTheDocument();
        expect(
            await screen.findByText('Transfer the active call to an allowed extension.')
        ).toBeInTheDocument();
        expect(screen.getByText('destination')).toBeInTheDocument();
        expect(screen.getByText('one of: aleg, bleg, both')).toBeInTheDocument();
        expect(await screen.findByText('{"destination": "1001"}')).toBeInTheDocument();
        expect(screen.getByText('1 total')).toBeInTheDocument();
        expect(screen.getByRole('link', { name: 'Tools' })).toHaveAttribute('href', '/tools');
    });

    it('lists Agents and creates one with a tool policy', async () => {
        let created: Record<string, unknown> | null = null;
        const fetchMock = vi
            .fn()
            .mockImplementation(async (input: string, init?: RequestInit) => {
                const url = String(input);
                if (url === '/auth/session') {
                    return jsonResponse({ authenticated: true, user: 'admin' });
                }
                if (url === '/admin/tools') {
                    return jsonResponse({
                        tools: [
                            { name: 'transfer', description: 'Transfer.', parameters: {} },
                            { name: 'extension_status', description: 'Status.', parameters: {} },
                            { name: 'voicemail', description: 'Voicemail.', parameters: {} },
                            { name: 'send_dtmf', description: 'DTMF.', parameters: {} },
                            { name: 'hangup', description: 'Hang up.', parameters: {} },
                            { name: 'http_lookup', description: 'Lookup.', parameters: {} },
                        ],
                    });
                }
                if (url === '/admin/agents' && init?.method === 'POST') {
                    created = JSON.parse(String(init.body));
                    return jsonResponse({ slug: 'sales' });
                }
                if (url === '/admin/agents') {
                    return jsonResponse({
                        agents: [
                            {
                                slug: 'dispatch',
                                name: 'Dispatch',
                                prompt: 'Route calls.',
                                greeting: 'Dispatch.',
                                provider: 'voicestudio',
                                voice: null,
                                enabled: true,
                                tools_policy: { transfer: { mode: 'selected', destinations: ['1001'] } },
                                created_at: '',
                                updated_at: '',
                            },
                        ],
                    });
                }
                return jsonResponse({});
            });
        vi.stubGlobal('fetch', fetchMock);
        renderAt('/agents');
        expect(await screen.findByText('Dispatch')).toBeInTheDocument();
        await userEvent.click(screen.getByRole('button', { name: /New Agent/ }));
        await userEvent.type(screen.getByLabelText('Slug'), 'sales');
        await userEvent.type(screen.getByLabelText('Name'), 'Sales');
        await userEvent.type(screen.getByLabelText('System prompt'), 'Sell things.');
        await userEvent.type(screen.getByLabelText('Greeting'), 'Sales here.');
        await userEvent.click(screen.getByRole('checkbox', { name: /transfer/ }));
        await userEvent.type(screen.getByLabelText('Transfer destinations'), '1001, 1002');
        await userEvent.click(
            screen.getByRole('checkbox', { name: /Require the destination/ })
        );
        await userEvent.click(screen.getByRole('checkbox', { name: /voicemail/ }));
        await userEvent.type(screen.getByLabelText('Voicemail extension'), '*991001');
        await userEvent.type(screen.getByLabelText('Voicemail mailbox'), '1001');
        await userEvent.type(screen.getByLabelText('Voicemail dialplan'), 'XML');
        await userEvent.type(
            screen.getByLabelText('Voicemail context'),
            'pbx.example.test'
        );
        await userEvent.click(screen.getByRole('checkbox', { name: /send_dtmf/ }));
        await userEvent.click(screen.getByRole('checkbox', { name: /^hangup/ }));
        await userEvent.click(screen.getByRole('checkbox', { name: /http_lookup/ }));
        await userEvent.click(screen.getByLabelText('HTTP endpoints'));
        await userEvent.paste('order_status=https://api.example.test/orders/{order_id}');
        await userEvent.clear(screen.getByLabelText('HTTP timeout'));
        await userEvent.type(screen.getByLabelText('HTTP timeout'), '2');
        await userEvent.click(screen.getByRole('button', { name: 'Create Agent' }));
        await waitFor(() =>
            expect(created).toEqual(
                expect.objectContaining({
                    slug: 'sales',
                    name: 'Sales',
                    tools_policy: {
                        transfer: {
                            mode: 'selected',
                            destinations: ['1001', '1002'],
                            require_registered: true,
                        },
                        voicemail: {
                            extension: '*991001',
                            mailbox: '1001',
                            dialplan: 'XML',
                            context: 'pbx.example.test',
                        },
                        send_dtmf: {},
                        hangup: {},
                        http_lookup: {
                            endpoints: {
                                order_status: 'https://api.example.test/orders/{order_id}',
                            },
                            timeout_sec: 2,
                        },
                    },
                })
            )
        );
        expect(await screen.findByRole('status')).toHaveTextContent('Created sales');
        expect(fetchMock).toHaveBeenCalledWith(
            '/admin/agents',
            expect.objectContaining({ method: 'POST', credentials: 'same-origin' })
        );
    });
});
