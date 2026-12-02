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

export interface ValidationResult {
    valid: boolean;
    errors: string[];
}

export interface RestartResponse {
    status: string;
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

const STORAGE_KEY = 'convi-flow-admin-session';

interface StoredSession {
    user: string;
    password: string;
}

export function loadSession(): StoredSession | null {
    try {
        const raw = sessionStorage.getItem(STORAGE_KEY);
        if (!raw) return null;
        const parsed = JSON.parse(raw);
        if (typeof parsed?.user === 'string' && typeof parsed?.password === 'string') {
            return parsed;
        }
    } catch {
        // Ignore malformed storage.
    }
    return null;
}

export function saveSession(session: StoredSession): void {
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(session));
}

export function clearSession(): void {
    sessionStorage.removeItem(STORAGE_KEY);
}

function authHeader(): string | null {
    const session = loadSession();
    if (!session) return null;
    return 'Basic ' + btoa(`${session.user}:${session.password}`);
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const headers = new Headers(init.headers);
    const auth = authHeader();
    if (auth) headers.set('Authorization', auth);
    if (init.body !== undefined) headers.set('Content-Type', 'application/json');
    const response = await fetch(path, { ...init, headers });
    if (!response.ok) {
        let message = `HTTP ${response.status}`;
        try {
            const payload = await response.json();
            if (payload && typeof payload.error === 'string') message = payload.error;
        } catch {
            // Keep the status message.
        }
        throw new ApiError(message, response.status);
    }
    return (await response.json()) as T;
}

export const api = {
    health: () => request<HealthStatus>('/admin/health'),
    status: () => request<ServiceStatus>('/admin/status'),
    logs: (lines = 200) => request<LogResponse>(`/admin/logs?lines=${lines}`),
    config: () => request<ConfigResponse>('/admin/config'),
    validateConfig: (yaml: string) =>
        request<ValidationResult>('/admin/config/validate', {
            method: 'POST',
            body: JSON.stringify({ yaml }),
        }),
    restart: () =>
        request<RestartResponse>('/admin/restart', {
            method: 'POST',
        }),
};

export async function login(user: string, password: string): Promise<void> {
    const candidate = 'Basic ' + btoa(`${user}:${password}`);
    const response = await fetch('/admin/health', { headers: { Authorization: candidate } });
    if (!response.ok) {
        throw new ApiError('Invalid username or password', response.status);
    }
    saveSession({ user, password });
}