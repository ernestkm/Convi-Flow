// Developed By Ernest Manamela
import { useCallback, useEffect, useState } from 'react';
import { AlertCircle, RefreshCw, Wrench } from 'lucide-react';
import { api } from '../api';
import type {
    ToolCallRecord,
    ToolCallSummaryResponse,
    ToolDefinition,
} from '../api';

function parameterRows(tool: ToolDefinition) {
    const properties = tool.parameters.properties ?? {};
    const required = new Set(tool.parameters.required ?? []);
    return Object.entries(properties).map(([name, parameter]) => ({
        name,
        type: parameter.type ?? 'any',
        required: required.has(name),
        description: parameter.description ?? '',
        choices: parameter.enum ?? [],
    }));
}

function formatTimestamp(value: string): string {
    const parsed = new Date(value);
    return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString();
}

export default function ToolsPage() {
    const [tools, setTools] = useState<ToolDefinition[]>([]);
    const [toolCalls, setToolCalls] = useState<ToolCallRecord[]>([]);
    const [toolSummary, setToolSummary] = useState<ToolCallSummaryResponse | null>(null);
    const [toolError, setToolError] = useState('');
    const [error, setError] = useState('');
    const [loading, setLoading] = useState(true);

    const load = useCallback(async () => {
        setLoading(true);
        setError('');
        try {
            const response = await api.tools();
            setTools(response.tools);
        } catch (err) {
            setError(err instanceof Error ? err.message : 'Failed to load the tool catalog');
        }
        setToolError('');
        try {
            const [calls, summary] = await Promise.all([
                api.toolCalls(),
                api.toolCallSummary(),
            ]);
            setToolCalls(calls.tool_calls);
            setToolSummary(summary);
        } catch (err) {
            setToolCalls([]);
            setToolSummary(null);
            setToolError(
                err instanceof Error ? err.message : 'Failed to load tool call history'
            );
        } finally {
            setLoading(false);
        }
    }, []);

    useEffect(() => {
        void load();
    }, [load]);

    return (
        <div className="space-y-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                    <h1 className="text-2xl font-bold text-foreground">Tools</h1>
                    <p className="mt-1 inline-flex items-center gap-2 text-sm text-muted-foreground">
                        <Wrench className="h-4 w-4" aria-hidden />
                        Telephony tools an Agent can enable in its tools policy
                    </p>
                </div>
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

            {error && (
                <div
                    role="alert"
                    className="flex items-center gap-2 rounded-md border border-destructive/30 bg-destructive/10 p-4 text-sm text-destructive"
                >
                    <AlertCircle className="h-4 w-4" aria-hidden />
                    {error}
                </div>
            )}

            {!loading && tools.length === 0 && !error ? (
                <p className="text-sm text-muted-foreground">No tools are registered.</p>
            ) : null}

            <div className="grid gap-4 md:grid-cols-2">
                {tools.map((tool) => {
                    const rows = parameterRows(tool);
                    return (
                        <section
                            key={tool.name}
                            className="rounded-lg border border-border bg-card p-5"
                        >
                            <h2 className="font-mono text-sm font-semibold text-foreground">
                                {tool.name}
                            </h2>
                            <p className="mt-1 text-sm text-muted-foreground">{tool.description}</p>
                            {rows.length > 0 ? (
                                <table className="mt-4 w-full text-left text-sm">
                                    <thead className="text-xs uppercase tracking-wide text-muted-foreground">
                                        <tr>
                                            <th scope="col" className="py-1 font-medium">Argument</th>
                                            <th scope="col" className="py-1 font-medium">Type</th>
                                            <th scope="col" className="py-1 font-medium">Required</th>
                                        </tr>
                                    </thead>
                                    <tbody className="divide-y divide-border">
                                        {rows.map((row) => (
                                            <tr key={row.name}>
                                                <td className="py-2">
                                                    <span className="font-mono text-xs text-foreground">
                                                        {row.name}
                                                    </span>
                                                    {row.description ? (
                                                        <span className="block text-xs text-muted-foreground">
                                                            {row.description}
                                                        </span>
                                                    ) : null}
                                                    {row.choices.length > 0 ? (
                                                        <span className="block text-xs text-muted-foreground">
                                                            one of: {row.choices.join(', ')}
                                                        </span>
                                                    ) : null}
                                                </td>
                                                <td className="py-2 text-muted-foreground">{row.type}</td>
                                                <td className="py-2 text-muted-foreground">
                                                    {row.required ? 'yes' : 'no'}
                                                </td>
                                            </tr>
                                        ))}
                                    </tbody>
                                </table>
                            ) : (
                                <p className="mt-4 text-sm text-muted-foreground">
                                    This tool takes no arguments.
                                </p>
                            )}
                        </section>
                    );
                })}
            </div>

            <section className="rounded-lg border border-border bg-card p-5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                    <h2 className="text-sm font-medium uppercase tracking-wide text-muted-foreground">
                        Recent tool calls
                    </h2>
                    {toolSummary ? (
                        <p className="text-sm text-muted-foreground">
                            {toolSummary.total} total
                            {Object.entries(toolSummary.statuses).map(([status, count]) => (
                                <span key={status} className="ml-2">
                                    {status}: {count}
                                </span>
                            ))}
                        </p>
                    ) : null}
                </div>
                {toolError ? (
                    <p className="mt-3 text-sm text-muted-foreground">{toolError}</p>
                ) : toolCalls.length === 0 ? (
                    <p className="mt-3 text-sm text-muted-foreground">No tool calls recorded yet.</p>
                ) : (
                    <div className="mt-3 overflow-x-auto">
                        <table className="w-full text-left text-sm">
                            <thead className="text-xs uppercase tracking-wide text-muted-foreground">
                                <tr>
                                    <th scope="col" className="px-2 py-2 font-medium">When</th>
                                    <th scope="col" className="px-2 py-2 font-medium">Agent</th>
                                    <th scope="col" className="px-2 py-2 font-medium">Tool</th>
                                    <th scope="col" className="px-2 py-2 font-medium">Status</th>
                                    <th scope="col" className="px-2 py-2 font-medium">Detail</th>
                                </tr>
                            </thead>
                            <tbody className="divide-y divide-border">
                                {toolCalls.map((record) => (
                                    <tr key={record.id}>
                                        <td className="px-2 py-2 text-muted-foreground">
                                            {formatTimestamp(record.created_at)}
                                        </td>
                                        <td className="px-2 py-2 text-foreground">{record.agent_slug}</td>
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
        </div>
    );
}
