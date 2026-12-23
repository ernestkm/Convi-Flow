// Developed By Ernest Manamela
import { useCallback, useEffect, useState } from 'react';
import { AlertCircle, RefreshCw, Wrench } from 'lucide-react';
import { api } from '../api';
import type { ToolDefinition } from '../api';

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

export default function ToolsPage() {
    const [tools, setTools] = useState<ToolDefinition[]>([]);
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
        </div>
    );
}
