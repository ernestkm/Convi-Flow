// Developed By Ernest Manamela
import { useCallback, useEffect, useState } from 'react';
import { Activity, AlertCircle, RefreshCw } from 'lucide-react';
import { api } from '../api';
import type { ServiceStatus } from '../api';

function formatUptime(seconds: number): string {
    if (seconds < 60) return `${Math.round(seconds)}s`;
    const minutes = Math.floor(seconds / 60);
    if (minutes < 60) return `${minutes}m`;
    const hours = Math.floor(minutes / 60);
    if (hours < 24) return `${hours}h ${minutes % 60}m`;
    const days = Math.floor(hours / 24);
    return `${days}d ${hours % 24}h`;
}

export default function DashboardPage() {
    const [status, setStatus] = useState<ServiceStatus | null>(null);
    const [error, setError] = useState('');
    const [loading, setLoading] = useState(true);

    const load = useCallback(async () => {
        setLoading(true);
        setError('');
        try {
            setStatus(await api.status());
        } catch (err) {
            setError(err instanceof Error ? err.message : 'Failed to load service status');
        } finally {
            setLoading(false);
        }
    }, []);

    useEffect(() => {
        void load();
        const timer = setInterval(() => void load(), 10000);
        return () => clearInterval(timer);
    }, [load]);

    if (loading && !status) {
        return (
            <div className="flex items-center justify-center py-16 text-muted-foreground">
                <RefreshCw className="mr-2 h-4 w-4 animate-spin" aria-hidden />
                Loading service status…
            </div>
        );
    }

    if (error && !status) {
        return (
            <div role="alert" className="flex items-center gap-2 rounded-md border border-destructive/30 bg-destructive/10 p-4 text-sm text-destructive">
                <AlertCircle className="h-4 w-4" aria-hidden />
                {error}
            </div>
        );
    }

    if (!status) return null;

    return (
        <div className="space-y-6">
            <div className="flex items-center justify-between">
                <h1 className="text-2xl font-bold text-foreground">Dashboard</h1>
                <button
                    type="button"
                    onClick={() => void load()}
                    className="flex items-center gap-2 rounded-md border border-border bg-card px-3 py-1.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                >
                    <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} aria-hidden />
                    Refresh
                </button>
            </div>

            <section className="rounded-lg border border-border bg-card p-5">
                <div className="flex items-center gap-2 text-muted-foreground">
                    <Activity className="h-4 w-4" aria-hidden />
                    <h2 className="text-sm font-medium uppercase tracking-wide">Service</h2>
                </div>
                <dl className="mt-3 grid grid-cols-2 gap-4 text-sm sm:grid-cols-4">
                    <div>
                        <dt className="text-muted-foreground">Name</dt>
                        <dd className="font-medium text-foreground">{status.service.name}</dd>
                    </div>
                    <div>
                        <dt className="text-muted-foreground">Version</dt>
                        <dd className="font-medium text-foreground">{status.service.version}</dd>
                    </div>
                    <div>
                        <dt className="text-muted-foreground">Uptime</dt>
                        <dd className="font-medium text-foreground">{formatUptime(status.service.uptime_sec)}</dd>
                    </div>
                    <div>
                        <dt className="text-muted-foreground">PID</dt>
                        <dd className="font-medium text-foreground">{status.service.pid}</dd>
                    </div>
                </dl>
            </section>

            <section className="rounded-lg border border-border bg-card p-5">
                <h2 className="text-sm font-medium uppercase tracking-wide text-muted-foreground">
                    Active calls ({status.calls.count})
                </h2>
                {status.calls.active.length === 0 ? (
                    <p className="mt-3 text-sm text-muted-foreground">No active calls.</p>
                ) : (
                    <ul className="mt-3 divide-y divide-border text-sm">
                        {status.calls.active.map((call, index) => (
                            <li key={`${call.started_at}-${index}`} className="flex items-center justify-between py-2">
                                <span className="font-mono text-xs text-foreground">
                                    {call.call_uuid ?? 'pending metadata'}
                                </span>
                                <span className="text-muted-foreground">
                                    {call.agent_slug ? `${call.agent_slug} · ` : ''}
                                    {call.remote ?? 'unknown'} · {formatUptime(call.age_sec)}
                                </span>
                            </li>
                        ))}
                    </ul>
                )}
            </section>

            <section className="rounded-lg border border-border bg-card p-5">
                <h2 className="text-sm font-medium uppercase tracking-wide text-muted-foreground">Providers</h2>
                <ul className="mt-3 space-y-2 text-sm">
                    {Object.entries(status.providers).map(([name, info]) => (
                        <li key={name} className="flex items-center justify-between">
                            <span className="font-medium text-foreground">{name}</span>
                            <span className={info.reachable ? 'text-primary' : 'text-destructive'}>
                                {info.reachable ? `reachable${info.status ? ` (${info.status})` : ''}` : info.detail ?? 'unreachable'}
                            </span>
                        </li>
                    ))}
                    {Object.keys(status.providers).length === 0 && (
                        <li className="text-muted-foreground">No provider checks configured.</li>
                    )}
                </ul>
            </section>
        </div>
    );
}