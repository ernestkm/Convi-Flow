// Developed By Ernest Manamela
import { useCallback, useEffect, useState } from 'react';
import { AlertCircle, CheckCircle2, FileCode2, RefreshCw, Save } from 'lucide-react';
import { api } from '../api';
import type { ConfigFileResponse } from '../api';

export default function ConfigPage() {
    const [file, setFile] = useState<ConfigFileResponse | null>(null);
    const [content, setContent] = useState('');
    const [dirty, setDirty] = useState(false);
    const [loading, setLoading] = useState(true);
    const [busy, setBusy] = useState<'validate' | 'apply' | null>(null);
    const [error, setError] = useState('');
    const [notice, setNotice] = useState('');
    const [errors, setErrors] = useState<string[]>([]);

    const load = useCallback(async () => {
        setLoading(true);
        setError('');
        setErrors([]);
        try {
            const next = await api.configFile();
            setFile(next);
            setContent(next.content);
            setDirty(false);
        } catch (err) {
            setError(err instanceof Error ? err.message : 'Failed to load the configuration file');
        } finally {
            setLoading(false);
        }
    }, []);

    useEffect(() => {
        void load();
    }, [load]);

    const validate = async () => {
        setBusy('validate');
        setError('');
        setNotice('');
        setErrors([]);
        try {
            const result = await api.validateConfig(content);
            if (result.valid) {
                setNotice('Configuration is valid.');
            } else {
                setErrors(result.errors.length > 0 ? result.errors : ['Configuration is not valid.']);
            }
        } catch (err) {
            setError(err instanceof Error ? err.message : 'Validation failed');
        } finally {
            setBusy(null);
        }
    };

    const apply = async () => {
        if (
            !window.confirm(
                'Write this configuration and restart the Convi-Flow engine? The restart interrupts any active calls.'
            )
        ) {
            return;
        }
        setBusy('apply');
        setError('');
        setNotice('');
        setErrors([]);
        try {
            const result = await api.applyConfig(content);
            if (!result.valid) {
                setErrors(result.errors.length > 0 ? result.errors : ['Configuration is not valid.']);
                return;
            }
            if (result.restarted) {
                setNotice('Configuration written and the engine restart was requested.');
                setDirty(false);
            } else {
                setNotice(
                    `Configuration written, but the engine restart failed: ${result.error ?? 'unknown error'}`
                );
            }
        } catch (err) {
            setError(err instanceof Error ? err.message : 'The configuration could not be applied');
        } finally {
            setBusy(null);
        }
    };

    return (
        <div className="space-y-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                    <h1 className="text-2xl font-bold text-foreground">Configuration</h1>
                    <p className="mt-1 inline-flex items-center gap-2 text-sm text-muted-foreground">
                        <FileCode2 className="h-4 w-4" aria-hidden />
                        {file?.path ?? 'Loading configuration path…'}
                    </p>
                </div>
                <div className="flex items-center gap-2">
                    <button
                        type="button"
                        onClick={() => void load()}
                        disabled={loading || busy !== null}
                        className="flex items-center gap-2 rounded-md border border-border bg-card px-3 py-1.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary disabled:opacity-60"
                    >
                        <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} aria-hidden />
                        Reload
                    </button>
                    <button
                        type="button"
                        onClick={() => void validate()}
                        disabled={loading || busy !== null}
                        className="flex items-center gap-2 rounded-md border border-border bg-card px-3 py-1.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary disabled:opacity-60"
                    >
                        <CheckCircle2 className="h-4 w-4" aria-hidden />
                        {busy === 'validate' ? 'Validating…' : 'Validate'}
                    </button>
                    <button
                        type="button"
                        onClick={() => void apply()}
                        disabled={loading || busy !== null || !dirty || file?.writable === false}
                        className="flex items-center gap-2 rounded-md bg-primary px-3 py-1.5 text-sm font-medium text-primary-foreground focus:outline-none focus:ring-2 focus:ring-primary disabled:opacity-60"
                    >
                        <Save className="h-4 w-4" aria-hidden />
                        {busy === 'apply' ? 'Applying…' : 'Apply and restart'}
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

            {errors.length > 0 && (
                <div
                    role="alert"
                    className="rounded-md border border-destructive/30 bg-destructive/10 p-4 text-sm text-destructive"
                >
                    <p className="font-medium">The configuration was rejected:</p>
                    <ul className="mt-2 list-disc space-y-1 pl-5">
                        {errors.map((item) => (
                            <li key={item}>{item}</li>
                        ))}
                    </ul>
                </div>
            )}

            {notice && (
                <div
                    role="status"
                    className="flex items-center gap-2 rounded-md border border-primary/30 bg-primary/10 p-4 text-sm text-primary"
                >
                    <CheckCircle2 className="h-4 w-4" aria-hidden />
                    {notice}
                </div>
            )}

            {file?.writable === false && (
                <div className="rounded-md border border-border bg-muted p-4 text-sm text-muted-foreground">
                    The configuration file is not writable by the Admin UI process. Update permissions
                    before applying changes.
                </div>
            )}

            <div className="rounded-lg border border-border bg-card p-5">
                <label
                    htmlFor="config-content"
                    className="mb-2 block text-sm font-medium text-foreground"
                >
                    Configuration file
                </label>
                <textarea
                    id="config-content"
                    value={content}
                    onChange={(event) => {
                        setContent(event.target.value);
                        setDirty(true);
                        setNotice('');
                        setErrors([]);
                    }}
                    disabled={loading}
                    spellCheck={false}
                    rows={24}
                    className="w-full rounded-md border border-border bg-background p-3 font-mono text-xs text-foreground focus:outline-none focus:ring-2 focus:ring-primary disabled:opacity-60"
                />
                <p className="mt-2 text-xs text-muted-foreground">
                    Applying a change validates it through the engine, writes the file atomically, then
                    restarts the engine.
                </p>
            </div>
        </div>
    );
}
