// Developed By Ernest Manamela
import { useCallback, useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { AlertCircle, Plus, RefreshCw, Trash2, Users } from 'lucide-react';
import { api } from '../api';
import type { Agent, AgentInput, ToolsPolicy, ToolDefinition } from '../api';

type Mode = 'selected' | 'any';

interface AgentForm {
    slug: string;
    name: string;
    prompt: string;
    greeting: string;
    provider: string;
    voice: string;
    enabled: boolean;
    transferEnabled: boolean;
    transferMode: Mode;
    transferDestinations: string;
    transferRequireRegistered: boolean;
    extensionStatusEnabled: boolean;
    hangupEnabled: boolean;
    voicemailEnabled: boolean;
    voicemailExtension: string;
    voicemailMailbox: string;
    voicemailDialplan: string;
    voicemailContext: string;
    sendDtmfEnabled: boolean;
    httpLookupEnabled: boolean;
    httpLookupEndpoints: string;
    httpLookupTimeout: string;
}

const EMPTY_FORM: AgentForm = {
    slug: '',
    name: '',
    prompt: '',
    greeting: '',
    provider: 'voicestudio',
    voice: '',
    enabled: true,
    transferEnabled: false,
    transferMode: 'selected',
    transferDestinations: '',
    transferRequireRegistered: false,
    extensionStatusEnabled: false,
    hangupEnabled: false,
    voicemailEnabled: false,
    voicemailExtension: '',
    voicemailMailbox: '',
    voicemailDialplan: '',
    voicemailContext: '',
    sendDtmfEnabled: false,
    httpLookupEnabled: false,
    httpLookupEndpoints: '',
    httpLookupTimeout: '5',
};

function splitList(value: string): string[] {
    return value
        .split(',')
        .map((item) => item.trim())
        .filter(Boolean);
}

function policyFromForm(form: AgentForm): ToolsPolicy {
    const policy: ToolsPolicy = {};
    if (form.transferEnabled) {
        policy.transfer = {
            mode: form.transferMode,
            destinations: splitList(form.transferDestinations),
            ...(form.transferRequireRegistered ? { require_registered: true } : {}),
        };
    }
    if (form.extensionStatusEnabled) policy.extension_status = {};
    if (form.hangupEnabled) policy.hangup = {};
    if (form.voicemailEnabled) {
        const extension = form.voicemailExtension.trim();
        const mailbox = form.voicemailMailbox.trim();
        const dialplan = form.voicemailDialplan.trim();
        const context = form.voicemailContext.trim();
        if (!extension) throw new Error('voicemail needs an extension');
        if (context && !dialplan) throw new Error('voicemail context needs a dialplan');
        policy.voicemail = {
            extension,
            ...(mailbox ? { mailbox } : {}),
            ...(dialplan ? { dialplan } : {}),
            ...(context ? { context } : {}),
        };
    }
    if (form.sendDtmfEnabled) policy.send_dtmf = {};
    if (form.httpLookupEnabled) {
        const endpoints: Record<string, string> = {};
        for (const line of form.httpLookupEndpoints
            .split('\n')
            .map((item) => item.trim())
            .filter(Boolean)) {
            const separator = line.indexOf('=');
            const name = separator > 0 ? line.slice(0, separator).trim() : '';
            const url = separator > 0 ? line.slice(separator + 1).trim() : '';
            if (!name || !url) {
                throw new Error(`Invalid HTTP endpoint line: ${line}`);
            }
            endpoints[name] = url;
        }
        if (Object.keys(endpoints).length === 0) {
            throw new Error('http_lookup needs at least one name=url endpoint');
        }
        policy.http_lookup = {
            endpoints,
            timeout_sec: Number(form.httpLookupTimeout) || 5,
        };
    }
    return policy;
}

function formFromAgent(agent: Agent): AgentForm {
    const policy = agent.tools_policy ?? {};
    const transfer = (policy.transfer ?? {}) as {
        mode?: Mode;
        destinations?: string[];
        require_registered?: boolean;
    };
    const voicemail = (policy.voicemail ?? {}) as {
        extension?: string;
        mailbox?: string;
        dialplan?: string;
        context?: string;
    };
    const httpLookup = (policy.http_lookup ?? {}) as {
        endpoints?: Record<string, string>;
        timeout_sec?: number;
    };
    return {
        slug: agent.slug,
        name: agent.name,
        prompt: agent.prompt,
        greeting: agent.greeting,
        provider: agent.provider,
        voice: agent.voice ?? '',
        enabled: agent.enabled,
        transferEnabled: 'transfer' in policy,
        transferMode: transfer.mode ?? 'selected',
        transferDestinations: (transfer.destinations ?? []).join(', '),
        transferRequireRegistered: transfer.require_registered === true,
        extensionStatusEnabled: 'extension_status' in policy,
        hangupEnabled: 'hangup' in policy,
        voicemailEnabled: 'voicemail' in policy,
        voicemailExtension: voicemail.extension ?? '',
        voicemailMailbox: voicemail.mailbox ?? '',
        voicemailDialplan: voicemail.dialplan ?? '',
        voicemailContext: voicemail.context ?? '',
        sendDtmfEnabled: 'send_dtmf' in policy,
        httpLookupEnabled: 'http_lookup' in policy,
        httpLookupEndpoints: Object.entries(httpLookup.endpoints ?? {})
            .map(([name, url]) => `${name}=${url}`)
            .join('\n'),
        httpLookupTimeout: String(httpLookup.timeout_sec ?? 5),
    };
}

function agentInput(form: AgentForm): AgentInput {
    return {
        name: form.name,
        prompt: form.prompt,
        greeting: form.greeting,
        provider: form.provider,
        voice: form.voice.trim() || null,
        enabled: form.enabled,
        tools_policy: policyFromForm(form),
    };
}

const inputClass =
    'w-full rounded-md border border-border bg-card px-3 py-1.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary';
const labelClass = 'block text-sm font-medium text-foreground';

export default function AgentsPage() {
    const [agents, setAgents] = useState<Agent[]>([]);
    const [tools, setTools] = useState<ToolDefinition[]>([]);
    const [form, setForm] = useState<AgentForm>(EMPTY_FORM);
    const [editing, setEditing] = useState<string | null>(null);
    const [pendingDelete, setPendingDelete] = useState<string | null>(null);
    const [error, setError] = useState('');
    const [notice, setNotice] = useState('');
    const [loading, setLoading] = useState(true);
    const [saving, setSaving] = useState(false);

    const load = useCallback(async () => {
        setLoading(true);
        setError('');
        try {
            const [agentResponse, toolResponse] = await Promise.all([
                api.agents(),
                api.tools(),
            ]);
            setAgents(agentResponse.agents);
            setTools(toolResponse.tools);
        } catch (err) {
            setError(err instanceof Error ? err.message : 'Failed to load Agents');
        } finally {
            setLoading(false);
        }
    }, []);

    useEffect(() => {
        void load();
    }, [load]);

    const update = <K extends keyof AgentForm>(key: K, value: AgentForm[K]) => {
        setForm((current) => ({ ...current, [key]: value }));
    };

    const startNew = () => {
        setEditing(null);
        setPendingDelete(null);
        setForm(EMPTY_FORM);
        setNotice('');
    };

    const startEdit = (agent: Agent) => {
        setEditing(agent.slug);
        setPendingDelete(null);
        setForm(formFromAgent(agent));
        setNotice('');
    };

    const save = async (event: FormEvent) => {
        event.preventDefault();
        setSaving(true);
        setError('');
        setNotice('');
        try {
            if (editing) {
                await api.updateAgent(editing, agentInput(form));
                setNotice(`Saved ${editing}`);
            } else {
                await api.createAgent({ slug: form.slug.trim(), ...agentInput(form) });
                setNotice(`Created ${form.slug.trim()}`);
            }
            await load();
            if (!editing) setForm(EMPTY_FORM);
        } catch (err) {
            setError(err instanceof Error ? err.message : 'Failed to save the Agent');
        } finally {
            setSaving(false);
        }
    };

    const remove = async (slug: string) => {
        if (pendingDelete !== slug) {
            setPendingDelete(slug);
            return;
        }
        setError('');
        setNotice('');
        try {
            await api.deleteAgent(slug);
            setNotice(`Deleted ${slug}`);
            setPendingDelete(null);
            if (editing === slug) startNew();
            await load();
        } catch (err) {
            setError(err instanceof Error ? err.message : 'Failed to delete the Agent');
        }
    };

    const toolNames = new Set(tools.map((tool) => tool.name));

    return (
        <div className="space-y-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                    <h1 className="text-2xl font-bold text-foreground">Agents</h1>
                    <p className="mt-1 inline-flex items-center gap-2 text-sm text-muted-foreground">
                        <Users className="h-4 w-4" aria-hidden />
                        Agent prompts, voices, and tool policies
                    </p>
                </div>
                <div className="flex items-center gap-2">
                    <button
                        type="button"
                        onClick={startNew}
                        className="flex items-center gap-2 rounded-md border border-border bg-card px-3 py-1.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                    >
                        <Plus className="h-4 w-4" aria-hidden />
                        New Agent
                    </button>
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
            {notice && (
                <p role="status" className="rounded-md border border-border bg-card p-3 text-sm text-foreground">
                    {notice}
                </p>
            )}

            <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
                <section className="rounded-lg border border-border bg-card p-5">
                    <h2 className="text-sm font-medium uppercase tracking-wide text-muted-foreground">
                        {agents.length} Agent{agents.length === 1 ? '' : 's'}
                    </h2>
                    {agents.length === 0 ? (
                        <p className="mt-3 text-sm text-muted-foreground">
                            No Agents yet. Create one to give the engine a prompt and tool policy.
                        </p>
                    ) : (
                        <ul className="mt-3 space-y-2">
                            {agents.map((agent) => (
                                <li key={agent.slug}>
                                    <button
                                        type="button"
                                        onClick={() => startEdit(agent)}
                                        aria-current={editing === agent.slug ? 'true' : undefined}
                                        className={`w-full rounded-md border px-3 py-2 text-left text-sm focus:outline-none focus:ring-2 focus:ring-primary ${
                                            editing === agent.slug
                                                ? 'border-primary bg-primary/10'
                                                : 'border-border bg-background hover:bg-muted'
                                        }`}
                                    >
                                        <span className="font-medium text-foreground">{agent.name}</span>
                                        <span className="ml-2 font-mono text-xs text-muted-foreground">
                                            {agent.slug}
                                        </span>
                                        <span className="mt-1 flex flex-wrap gap-2 text-xs text-muted-foreground">
                                            <span>{agent.provider}</span>
                                            <span>{agent.enabled ? 'enabled' : 'disabled'}</span>
                                            <span>
                                                {Object.keys(agent.tools_policy ?? {}).length} tool
                                                {Object.keys(agent.tools_policy ?? {}).length === 1 ? '' : 's'}
                                            </span>
                                        </span>
                                    </button>
                                </li>
                            ))}
                        </ul>
                    )}
                </section>

                <section className="rounded-lg border border-border bg-card p-5">
                    <form onSubmit={save} className="space-y-4">
                        <div className="flex items-center justify-between">
                            <h2 className="text-sm font-medium uppercase tracking-wide text-muted-foreground">
                                {editing ? `Edit ${editing}` : 'New Agent'}
                            </h2>
                            {editing ? (
                                <button
                                    type="button"
                                    onClick={() => void remove(editing)}
                                    className="flex items-center gap-1 rounded-md border border-destructive/40 px-2 py-1 text-xs text-destructive focus:outline-none focus:ring-2 focus:ring-primary"
                                >
                                    <Trash2 className="h-3 w-3" aria-hidden />
                                    {pendingDelete === editing ? 'Confirm delete' : 'Delete'}
                                </button>
                            ) : null}
                        </div>

                        <div className="grid gap-3 sm:grid-cols-2">
                            <div>
                                <label htmlFor="agent-slug" className={labelClass}>
                                    Slug
                                </label>
                                <input
                                    id="agent-slug"
                                    value={form.slug}
                                    onChange={(event) => update('slug', event.target.value)}
                                    disabled={editing !== null}
                                    required
                                    maxLength={64}
                                    className={inputClass}
                                />
                            </div>
                            <div>
                                <label htmlFor="agent-name" className={labelClass}>
                                    Name
                                </label>
                                <input
                                    id="agent-name"
                                    value={form.name}
                                    onChange={(event) => update('name', event.target.value)}
                                    required
                                    className={inputClass}
                                />
                            </div>
                        </div>

                        <div>
                            <label htmlFor="agent-prompt" className={labelClass}>
                                System prompt
                            </label>
                            <textarea
                                id="agent-prompt"
                                value={form.prompt}
                                onChange={(event) => update('prompt', event.target.value)}
                                required
                                rows={3}
                                className={inputClass}
                            />
                        </div>

                        <div>
                            <label htmlFor="agent-greeting" className={labelClass}>
                                Greeting
                            </label>
                            <textarea
                                id="agent-greeting"
                                value={form.greeting}
                                onChange={(event) => update('greeting', event.target.value)}
                                required
                                rows={2}
                                className={inputClass}
                            />
                        </div>

                        <div className="grid gap-3 sm:grid-cols-3">
                            <div>
                                <label htmlFor="agent-provider" className={labelClass}>
                                    Provider
                                </label>
                                <input
                                    id="agent-provider"
                                    value={form.provider}
                                    onChange={(event) => update('provider', event.target.value)}
                                    className={inputClass}
                                />
                            </div>
                            <div>
                                <label htmlFor="agent-voice" className={labelClass}>
                                    Voice
                                </label>
                                <input
                                    id="agent-voice"
                                    value={form.voice}
                                    onChange={(event) => update('voice', event.target.value)}
                                    placeholder="provider default"
                                    className={inputClass}
                                />
                            </div>
                            <label className="flex items-end gap-2 pb-2 text-sm text-foreground">
                                <input
                                    type="checkbox"
                                    checked={form.enabled}
                                    onChange={(event) => update('enabled', event.target.checked)}
                                    className="h-4 w-4 rounded border-border"
                                />
                                Enabled
                            </label>
                        </div>

                        <fieldset className="space-y-3 rounded-md border border-border p-3">
                            <legend className="px-1 text-sm font-medium text-foreground">
                                Tools policy
                            </legend>
                            <p className="text-xs text-muted-foreground">
                                Only checked tools can run during a call. Empty allowlists block every destination.
                            </p>

                            <div className="space-y-2">
                                <label className="flex items-center gap-2 text-sm text-foreground">
                                    <input
                                        type="checkbox"
                                        checked={form.transferEnabled}
                                        onChange={(event) => update('transferEnabled', event.target.checked)}
                                        className="h-4 w-4 rounded border-border"
                                    />
                                    transfer {toolNames.has('transfer') ? '' : '(unavailable)'}
                                </label>
                                {form.transferEnabled ? (
                                    <div className="ml-6 grid gap-2 sm:grid-cols-2">
                                        <label className="text-xs text-muted-foreground">
                                            Mode
                                            <select
                                                aria-label="Transfer mode"
                                                value={form.transferMode}
                                                onChange={(event) =>
                                                    update('transferMode', event.target.value as Mode)
                                                }
                                                className={inputClass}
                                            >
                                                <option value="selected">selected</option>
                                                <option value="any">any</option>
                                            </select>
                                        </label>
                                        <label className="text-xs text-muted-foreground">
                                            Destinations (comma separated)
                                            <input
                                                aria-label="Transfer destinations"
                                                value={form.transferDestinations}
                                                onChange={(event) =>
                                                    update('transferDestinations', event.target.value)
                                                }
                                                placeholder="1001, 1002"
                                                className={inputClass}
                                            />
                                        </label>
                                        <label className="flex items-center gap-2 text-xs text-muted-foreground">
                                            <input
                                                type="checkbox"
                                                checked={form.transferRequireRegistered}
                                                onChange={(event) =>
                                                    update(
                                                        'transferRequireRegistered',
                                                        event.target.checked
                                                    )
                                                }
                                                className="h-4 w-4 rounded border-border"
                                            />
                                            Require the destination to be registered
                                        </label>
                                    </div>
                                ) : null}
                            </div>

                            <label className="flex items-center gap-2 text-sm text-foreground">
                                <input
                                    type="checkbox"
                                    checked={form.extensionStatusEnabled}
                                    onChange={(event) =>
                                        update('extensionStatusEnabled', event.target.checked)
                                    }
                                    className="h-4 w-4 rounded border-border"
                                />
                                extension_status {toolNames.has('extension_status') ? '' : '(unavailable)'}
                            </label>

                            <label className="flex items-center gap-2 text-sm text-foreground">
                                <input
                                    type="checkbox"
                                    checked={form.hangupEnabled}
                                    onChange={(event) =>
                                        update('hangupEnabled', event.target.checked)
                                    }
                                    className="h-4 w-4 rounded border-border"
                                />
                                hangup {toolNames.has('hangup') ? '' : '(unavailable)'}
                            </label>

                            <div className="space-y-2">
                                <label className="flex items-center gap-2 text-sm text-foreground">
                                    <input
                                        type="checkbox"
                                        checked={form.voicemailEnabled}
                                        onChange={(event) => update('voicemailEnabled', event.target.checked)}
                                        className="h-4 w-4 rounded border-border"
                                    />
                                    voicemail {toolNames.has('voicemail') ? '' : '(unavailable)'}
                                </label>
                                {form.voicemailEnabled ? (
                                    <div className="ml-6 grid gap-2 sm:grid-cols-3">
                                        <label className="text-xs text-muted-foreground">
                                            Extension
                                            <input
                                                aria-label="Voicemail extension"
                                                value={form.voicemailExtension}
                                                onChange={(event) =>
                                                    update('voicemailExtension', event.target.value)
                                                }
                                                placeholder="*991001"
                                                className={inputClass}
                                            />
                                        </label>
                                        <label className="text-xs text-muted-foreground">
                                            Mailbox
                                            <input
                                                aria-label="Voicemail mailbox"
                                                value={form.voicemailMailbox}
                                                onChange={(event) =>
                                                    update('voicemailMailbox', event.target.value)
                                                }
                                                placeholder="1001"
                                                className={inputClass}
                                            />
                                        </label>
                                        <label className="text-xs text-muted-foreground">
                                            Dialplan
                                            <input
                                                aria-label="Voicemail dialplan"
                                                value={form.voicemailDialplan}
                                                onChange={(event) =>
                                                    update('voicemailDialplan', event.target.value)
                                                }
                                                placeholder="XML"
                                                className={inputClass}
                                            />
                                        </label>
                                        <label className="text-xs text-muted-foreground">
                                            Context
                                            <input
                                                aria-label="Voicemail context"
                                                value={form.voicemailContext}
                                                onChange={(event) =>
                                                    update('voicemailContext', event.target.value)
                                                }
                                                placeholder="pbx.example.com"
                                                className={inputClass}
                                            />
                                        </label>
                                    </div>
                                ) : null}
                            </div>

                            <label className="flex items-center gap-2 text-sm text-foreground">
                                <input
                                    type="checkbox"
                                    checked={form.sendDtmfEnabled}
                                    onChange={(event) =>
                                        update('sendDtmfEnabled', event.target.checked)
                                    }
                                    className="h-4 w-4 rounded border-border"
                                />
                                send_dtmf {toolNames.has('send_dtmf') ? '' : '(unavailable)'}
                            </label>

                            <div className="space-y-2">
                                <label className="flex items-center gap-2 text-sm text-foreground">
                                    <input
                                        type="checkbox"
                                        checked={form.httpLookupEnabled}
                                        onChange={(event) =>
                                            update('httpLookupEnabled', event.target.checked)
                                        }
                                        className="h-4 w-4 rounded border-border"
                                    />
                                    http_lookup {toolNames.has('http_lookup') ? '' : '(unavailable)'}
                                </label>
                                {form.httpLookupEnabled ? (
                                    <div className="ml-6 grid gap-2 sm:grid-cols-[minmax(0,1fr)_8rem]">
                                        <label className="text-xs text-muted-foreground">
                                            Endpoints (name=url per line)
                                            <textarea
                                                aria-label="HTTP endpoints"
                                                value={form.httpLookupEndpoints}
                                                onChange={(event) =>
                                                    update('httpLookupEndpoints', event.target.value)
                                                }
                                                rows={3}
                                                placeholder={'order_status=https://api.example.com/orders/{order_id}'}
                                                className={inputClass}
                                            />
                                        </label>
                                        <label className="text-xs text-muted-foreground">
                                            Timeout (seconds)
                                            <input
                                                aria-label="HTTP timeout"
                                                value={form.httpLookupTimeout}
                                                onChange={(event) =>
                                                    update('httpLookupTimeout', event.target.value)
                                                }
                                                className={inputClass}
                                            />
                                        </label>
                                    </div>
                                ) : null}
                            </div>
                        </fieldset>

                        <button
                            type="submit"
                            disabled={saving || loading}
                            className="rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground focus:outline-none focus:ring-2 focus:ring-primary disabled:opacity-60"
                        >
                            {saving ? 'Saving…' : editing ? 'Save changes' : 'Create Agent'}
                        </button>
                    </form>
                </section>
            </div>
        </div>
    );
}
