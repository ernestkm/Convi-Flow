// Developed By Ernest Manamela
import { useCallback, useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { AlertCircle, ChevronLeft, ChevronRight, PhoneCall, RefreshCw } from 'lucide-react';
import { api } from '../api';
import type {
    CallListResponse,
    CallRecord,
    CallSummaryResponse,
    ToolCallRecord,
} from '../api';

const PAGE_SIZE = 25;

function formatDuration(seconds: number): string {
    const rounded = Math.max(0, Math.round(seconds));
    if (rounded < 60) return `${rounded}s`;
    const minutes = Math.floor(rounded / 60);
    if (minutes < 60) return `${minutes}m ${rounded % 60}s`;
    const hours = Math.floor(minutes / 60);
    return `${hours}h ${minutes % 60}m`;
}

function formatTimestamp(value: string): string {
    const parsed = new Date(value);
    return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString();
}

export default function CallHistoryPage() {
    const [data, setData] = useState<CallListResponse | null>(null);
    const [summary, setSummary] = useState<CallSummaryResponse | null>(null);
    const [offset, setOffset] = useState(0);
    const [agentInput, setAgentInput] = useState('');
    const [agentFilter, setAgentFilter] = useState('');
    const [error, setError] = useState('');
    const [loading, setLoading] = useState(true);
    const [selected, setSelected] = useState<CallRecord | null>(null);
    const [toolCalls, setToolCalls] = useState<ToolCallRecord[]>([]);
    const [toolError, setToolError] = useState('');
    const [toolLoading, setToolLoading] = useState(false);

    const load = useCallback(async () => {
        setLoading(true);
        setError('');
        try {
            const [calls, nextSummary] = await Promise.all([
                api.calls({ limit: PAGE_SIZE, offset, agent: agentFilter || undefined }),
                api.callSummary(),
            ]);
            setData(calls);
            setSummary(nextSummary);
        } catch (err) {
            setError(err instanceof Error ? err.message : 'Failed to load call history');
        } finally {
            setLoading(false);
        }
    }, [offset, agentFilter]);

    useEffect(() => {
        void load();
    }, [load]);

    const applyFilter = (event: FormEvent) => {
        event.preventDefault();
        setOffset(0);
        setAgentFilter(agentInput.trim());
    };

    const openCall = async (call: CallRecord) => {
        setSelected(call);
        setToolCalls([]);
        setToolError('');
        setToolLoading(true);
        try {
            const response = await api.toolCalls({ limit: 50, callUuid: call.call_uuid });
            setToolCalls(response.tool_calls);
        } catch (err) {
            setToolError(err instanceof Error ? err.message : 'Failed to load tool calls');
        } finally {
            setToolLoading(false);
        }
    };

    const hasPrevious = offset > 0;
    const hasNext = data !== null && data.count === PAGE_SIZE;
    const outcomes = summary ? Object.entries(summary.outcomes) : [];

    return (
        <div className="space-y-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                    <h1 className="text-2xl font-bold text-foreground">Call History</h1>
                    <p className="mt-1 inline-flex items-center gap-2 text-sm text-muted-foreground">
                        <PhoneCall className="h-4 w-4" aria-hidden />
                        Recorded call lifecycle from the engine admin API
                    </p>
                </div>
                <div className="flex items-center gap-2">
                    <form onSubmit={applyFilter} className="flex items-center gap-2">
                        <label htmlFor="call-agent-filter" className="text-sm text-muted-foreground">
                            Filter by agent
                        </label>
                        <input
                            id="call-agent-filter"
                            value={agentInput}
                            onChange={(event) => setAgentInput(event.target.value)}
                            maxLength={128}
                            placeholder="agent slug"
                            className="w-36 rounded-md border border-border bg-card px-3 py-1.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                        />
                        <button
                            type="submit"
                            disabled={loading}
                            className="rounded-md border border-border bg-card px-3 py-1.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary disabled:opacity-60"
                        >
                            Apply
                        </button>
                    </form>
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

            <section className="rounded-lg border border-border bg-card p-5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                    <h2 className="text-sm font-medium uppercase tracking-wide text-muted-foreground">
                        Summary
                    </h2>
                    <p className="text-sm text-muted-foreground">
                        {summary ? `${summary.total} total calls` : 'Loading summary…'}
                    </p>
                </div>
                {outcomes.length > 0 ? (
                    <dl className="mt-3 flex flex-wrap gap-3">
                        {outcomes.map(([outcome, count]) => (
                            <div
                                key={outcome}
                                className="min-w-24 rounded-md border border-border bg-background px-3 py-2"
                            >
                                <dt className="text-xs text-muted-foreground">{outcome}</dt>
                                <dd className="text-lg font-semibold text-foreground">{count}</dd>
                            </div>
                        ))}
                    </dl>
                ) : (
                    <p className="mt-3 text-sm text-muted-foreground">No calls recorded yet.</p>
                )}
            </section>

            <section className="rounded-lg border border-border bg-card p-5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                    <h2 className="text-sm font-medium uppercase tracking-wide text-muted-foreground">
                        {data ? `${data.count} shown` : 'Calls'}
                    </h2>
                    <div className="flex items-center gap-2">
                        <button
                            type="button"
                            onClick={() => setOffset((value) => Math.max(0, value - PAGE_SIZE))}
                            disabled={loading || !hasPrevious}
                            className="flex items-center gap-1 rounded-md border border-border bg-card px-3 py-1.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary disabled:opacity-60"
                        >
                            <ChevronLeft className="h-4 w-4" aria-hidden />
                            Previous
                        </button>
                        <button
                            type="button"
                            onClick={() => setOffset((value) => value + PAGE_SIZE)}
                            disabled={loading || !hasNext}
                            className="flex items-center gap-1 rounded-md border border-border bg-card px-3 py-1.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary disabled:opacity-60"
                        >
                            Next
                            <ChevronRight className="h-4 w-4" aria-hidden />
                        </button>
                    </div>
                </div>
                {data && data.calls.length === 0 ? (
                    <p className="mt-4 text-sm text-muted-foreground">
                        {agentFilter ? 'No calls match this filter.' : 'No calls recorded yet.'}
                    </p>
                ) : (
                    <div className="mt-3 overflow-x-auto">
                        <table className="w-full text-left text-sm">
                            <thead className="text-xs uppercase tracking-wide text-muted-foreground">
                                <tr>
                                    <th scope="col" className="px-2 py-2 font-medium">Call</th>
                                    <th scope="col" className="px-2 py-2 font-medium">Agent</th>
                                    <th scope="col" className="px-2 py-2 font-medium">Direction</th>
                                    <th scope="col" className="px-2 py-2 font-medium">Started</th>
                                    <th scope="col" className="px-2 py-2 font-medium">Duration</th>
                                    <th scope="col" className="px-2 py-2 font-medium">Outcome</th>
                                    <th scope="col" className="px-2 py-2 font-medium">
                                        <span className="sr-only">Detail</span>
                                    </th>
                                </tr>
                            </thead>
                            <tbody className="divide-y divide-border">
                                {data?.calls.map((call) => (
                                    <tr key={call.call_uuid}>
                                        <td className="px-2 py-2 font-mono text-xs text-foreground">
                                            {call.call_uuid}
                                        </td>
                                        <td className="px-2 py-2 text-foreground">{call.agent_slug}</td>
                                        <td className="px-2 py-2 text-muted-foreground">{call.direction}</td>
                                        <td className="px-2 py-2 text-muted-foreground">
                                            {formatTimestamp(call.started_at)}
                                        </td>
                                        <td className="px-2 py-2 text-muted-foreground">
                                            {formatDuration(call.duration_sec)}
                                        </td>
                                        <td className="px-2 py-2 text-foreground">
                                            {call.outcome}
                                            {call.hangup_cause ? (
                                                <span className="block text-xs text-muted-foreground">
                                                    {call.hangup_cause}
                                                </span>
                                            ) : null}
                                        </td>
                                        <td className="px-2 py-2 text-right">
                                            <button
                                                type="button"
                                                onClick={() => void openCall(call)}
                                                aria-label={`View call ${call.call_uuid}`}
                                                className="rounded-md border border-border px-2 py-1 text-xs text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                                            >
                                                View
                                            </button>
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                )}
            </section>

            {selected ? (
                <section
                    aria-label="Call detail"
                    className="rounded-lg border border-border bg-card p-5"
                >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                        <h2 className="text-sm font-medium uppercase tracking-wide text-muted-foreground">
                            Call detail
                        </h2>
                        <button
                            type="button"
                            onClick={() => setSelected(null)}
                            className="rounded-md border border-border px-2 py-1 text-xs text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                        >
                            Close
                        </button>
                    </div>
                    <p className="mt-2 font-mono text-xs text-foreground">{selected.call_uuid}</p>
                    <dl className="mt-3 grid gap-3 sm:grid-cols-3">
                        {(
                            [
                                ['Agent', selected.agent_slug],
                                ['Direction', selected.direction],
                                ['Started', formatTimestamp(selected.started_at)],
                                ['Duration', formatDuration(selected.duration_sec)],
                                ['Outcome', selected.outcome],
                                ['Hangup cause', selected.hangup_cause ?? '—'],
                            ] as const
                        ).map(([label, value]) => (
                            <div key={label}>
                                <dt className="text-xs text-muted-foreground">{label}</dt>
                                <dd className="text-sm text-foreground">{value}</dd>
                            </div>
                        ))}
                    </dl>
                    <h3 className="mt-5 text-sm font-medium text-foreground">Tool calls</h3>
                    {toolLoading ? (
                        <p className="mt-2 text-sm text-muted-foreground">Loading tool calls…</p>
                    ) : toolError ? (
                        <p className="mt-2 text-sm text-muted-foreground">{toolError}</p>
                    ) : toolCalls.length === 0 ? (
                        <p className="mt-2 text-sm text-muted-foreground">
                            No tool calls recorded for this call.
                        </p>
                    ) : (
                        <div className="mt-2 overflow-x-auto">
                            <table className="w-full text-left text-sm">
                                <thead className="text-xs uppercase tracking-wide text-muted-foreground">
                                    <tr>
                                        <th scope="col" className="px-2 py-2 font-medium">Tool</th>
                                        <th scope="col" className="px-2 py-2 font-medium">Status</th>
                                        <th scope="col" className="px-2 py-2 font-medium">Detail</th>
                                    </tr>
                                </thead>
                                <tbody className="divide-y divide-border">
                                    {toolCalls.map((record) => (
                                        <tr key={record.id}>
                                            <td className="px-2 py-2 font-mono text-xs text-foreground">
                                                {record.tool}
                                            </td>
                                            <td className="px-2 py-2 text-foreground">{record.status}</td>
                                            <td className="max-w-md truncate px-2 py-2 font-mono text-xs text-muted-foreground">
                                                {record.detail}
                                            </td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                    )}
                </section>
            ) : null}
        </div>
    );
}
