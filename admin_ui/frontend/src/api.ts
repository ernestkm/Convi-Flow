// Developed By Ernest Manamela
export interface ServiceStatus {
    service: {
        name: string;
        version: string;
        pid: number;
        started_at: string;
        uptime_sec: number;
    };
    calls: {
        active: Array<{
            call_uuid: string | null;
            agent_slug: string | null;
            remote: string | null;
            started_at: string;
            age_sec: number;
        }>;
        count: number;
    };
    providers: Record<string, { reachable: boolean; status?: number; detail?: string }>;
    config: Record<string, unknown>;
}

export interface HealthStatus {
    status: string;
}

export interface LogResponse {
    lines: string[];
    count: number;
}

export interface ConfigResponse {
    config_path: string;
    writable: boolean;
    config: Record<string, unknown>;
}

export interface ConfigFileResponse {
    path: string;
    writable: boolean;
    content: string;
}

export interface ValidationResult {
    valid: boolean;
    errors: string[];
}

export interface ConfigApplyResult {
    valid: boolean;
    written?: boolean;
    restarted?: boolean;
    errors: string[];
    error?: string;
}

export interface RestartResponse {
    status: string;
}

export interface CallRecord {
    call_uuid: string;
    agent_slug: string;
    direction: string;
    started_at: string;
    ended_at: string | null;
    duration_sec: number;
    outcome: string;
    hangup_cause: string | null;
}

export interface CallListResponse {
    calls: CallRecord[];
    count: number;
    limit: number;
    offset: number;
}

export interface CallSummaryResponse {
    total: number;
    outcomes: Record<string, number>;
}

export interface ToolParameter {
    type?: string;
    description?: string;
    enum?: string[];
}

export interface ToolDefinition {
    name: string;
    description: string;
    parameters: {
        type?: string;
        properties?: Record<string, ToolParameter>;
        required?: string[];
        additionalProperties?: boolean;
    };
}

export interface ToolListResponse {
    tools: ToolDefinition[];
}

export interface ToolCallRecord {
    id: number;
    call_uuid: string;
    agent_slug: string;
    tool: string;
    status: string;
    detail: string;
    created_at: string;
}

export interface ToolCallListResponse {
    tool_calls: ToolCallRecord[];
    count: number;
    limit: number;
    offset: number;
}

export interface ToolCallSummaryResponse {
    total: number;
    statuses: Record<string, number>;
}

export type ToolsPolicy = Record<string, Record<string, unknown>>;

export interface Agent {
    slug: string;
    name: string;
    prompt: string;
    greeting: string;
    provider: string;
    voice: string | null;
    enabled: boolean;
    tools_policy: ToolsPolicy;
    created_at: string;
    updated_at: string;
}

export interface AgentListResponse {
    agents: Agent[];
}

export interface AgentInput {
    slug?: string;
    name?: string;
    prompt?: string;
    greeting?: string;
    provider?: string;
    voice?: string | null;
    enabled?: boolean;
    tools_policy?: ToolsPolicy;
}

export interface SessionResponse {
    authenticated: boolean;
    user?: string;
}

export class ApiError extends Error {
    constructor(
        message: string,
        public readonly status: number
    ) {
        super(message);
        this.name = 'ApiError';
    }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const headers = new Headers(init.headers);
    if (init.body !== undefined) headers.set('Content-Type', 'application/json');
    const response = await fetch(path, {
        credentials: 'same-origin',
        ...init,
        headers,
    });
    if (!response.ok) {
        let message = `HTTP ${response.status}`;
        try {
            const payload = await response.json();
            if (payload && typeof payload.error === 'string') {
                message = payload.error;
            } else if (payload && typeof payload.detail === 'string') {
                message = payload.detail;
            }
        } catch {
            // Keep the status message.
        }
        throw new ApiError(message, response.status);
    }
    return (await response.json()) as T;
}

export const api = {
    session: () => request<SessionResponse>('/auth/session'),
    health: () => request<HealthStatus>('/admin/health'),
    status: () => request<ServiceStatus>('/admin/status'),
    logs: (lines = 200) => request<LogResponse>(`/admin/logs?lines=${lines}`),
    calls: (options: { limit?: number; offset?: number; agent?: string } = {}) => {
        const params = new URLSearchParams();
        params.set('limit', String(options.limit ?? 25));
        params.set('offset', String(options.offset ?? 0));
        const agent = options.agent?.trim();
        if (agent) params.set('agent', agent);
        return request<CallListResponse>(`/admin/calls?${params.toString()}`);
    },
    callSummary: () => request<CallSummaryResponse>('/admin/calls/summary'),
    tools: () => request<ToolListResponse>('/admin/tools'),
    toolCalls: (options: { limit?: number; callUuid?: string } = {}) => {
        const params = new URLSearchParams();
        params.set('limit', String(options.limit ?? 25));
        if (options.callUuid) params.set('call_uuid', options.callUuid);
        return request<ToolCallListResponse>(`/admin/tool-calls?${params.toString()}`);
    },
    toolCallSummary: () => request<ToolCallSummaryResponse>('/admin/tool-calls/summary'),
    agents: () => request<AgentListResponse>('/admin/agents'),
    agent: (slug: string) => request<Agent>(`/admin/agents/${slug}`),
    createAgent: (input: AgentInput) =>
        request<Agent>('/admin/agents', {
            method: 'POST',
            body: JSON.stringify(input),
        }),
    updateAgent: (slug: string, input: AgentInput) =>
        request<Agent>(`/admin/agents/${slug}`, {
            method: 'PATCH',
            body: JSON.stringify(input),
        }),
    deleteAgent: (slug: string) =>
        request<{ status: string }>(`/admin/agents/${slug}`, { method: 'DELETE' }),
    config: () => request<ConfigResponse>('/admin/config'),
    configFile: () => request<ConfigFileResponse>('/admin/config/file'),
    validateConfig: (yaml: string) =>
        request<ValidationResult>('/admin/config/validate', {
            method: 'POST',
            body: JSON.stringify({ yaml }),
        }),
    applyConfig: (yaml: string) =>
        request<ConfigApplyResult>('/admin/config/apply', {
            method: 'POST',
            body: JSON.stringify({ yaml }),
        }),
    restart: () =>
        request<RestartResponse>('/admin/restart', {
            method: 'POST',
        }),
};

export async function login(user: string, password: string): Promise<void> {
    await request<{ user: string }>('/auth/login', {
        method: 'POST',
        body: JSON.stringify({ username: user, password }),
    });
}

export async function logout(): Promise<void> {
    await request<{ status: string }>('/auth/logout', { method: 'POST' });
}
