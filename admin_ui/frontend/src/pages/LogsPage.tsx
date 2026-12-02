// Developed By Ernest Manamela
import { useCallback, useEffect, useState } from 'react';
import { AlertCircle, RefreshCw, ScrollText } from 'lucide-react';
import { api } from '../api';
import type { LogResponse } from '../api';

const LINE_OPTIONS = [100, 200, 500, 1000];

export default function LogsPage() {
    const [lines, setLines] = useState(200);
    const [data, setData] = useState<LogResponse | null>(null);
    const [error, setError] = useState('');
    const [loading, setLoading] = useState(true);

    const load = useCallback(async () => {
        setLoading(true);
        setError('');
        try {
            setData(await api.logs(lines));
        } catch (err) {
            setError(err instanceof Error ? err.message : 'Failed to load the service logs');
        } finally {
            setLoading(false);
        }
    }, [lines]);

    useEffect(() => {
        void load();
    }, [load]);

    return (
        <div className="space-y-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                    <h1 className="text-2xl font-bold text-foreground">Logs</h1>
                    <p className="mt-1 inline-flex items-center gap-2 text-sm text-muted-foreground">
                        <ScrollText className="h-4 w-4" aria-hidden />
                        Recent service output from the engine admin API
                    </p>
                </div>
                <div className="flex items-center gap-2">
                    <label htmlFor="log-lines" className="text-sm text-muted-foreground">
                        Lines
                    </label>
                    <select
                        id="log-lines"
                        value={lines}
                        onChange={(event) => setLines(Number(event.target.value))}
                        className="rounded-md border border-border bg-card px-3 py-1.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                    >
                        {LINE_OPTIONS.map((option) => (
                            <option key={option} value={option}>
                                {option}
                            </option>
                        ))}
                    </select>
                    <button
                        type="button"
                        onClick={() => void load()}
                        disabled={loading}
                        className="flex items-center gap-2 rounded-md border border-border bg-card px-3 py-1.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary disabled:opacity-60"
                    >
                        <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} aria-hidden />
                        Refresh
                    </button>
                </div>
            </div>

            {error && (
                <div
                    role="alert"
                    className="flex items-center gap-2 rounded-md border border-destructive/30 bg-destructive/10 p-4 text-sm text-destructive"
                >
                    <AlertCircle className="h-4 w-4" aria-hidden />
                    {error}
                </div>
            )}

            <div className="rounded-lg border border-border bg-card p-5">
                <h2 className="text-sm font-medium uppercase tracking-wide text-muted-foreground">
                    {data ? `${data.count} lines` : 'Log output'}
                </h2>
                <pre className="mt-3 max-h-[32rem] overflow-auto rounded-md bg-background p-3 font-mono text-xs text-foreground">
                    {data && data.lines.length > 0 ? data.lines.join('\n') : 'No log output available.'}
                </pre>
            </div>
        </div>
    );
}
