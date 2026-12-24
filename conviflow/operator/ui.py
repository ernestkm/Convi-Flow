"""Minimal Admin UI served by the Convi-Flow operator API.

A single dependency-free page that talks to the JSON API. It is the seed of the
legacy-style console, not a replacement for it.
"""

ADMIN_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" href="data:,">
<title>Convi-Flow Admin</title>
<style>
  :root {
    color-scheme: light dark;
    --font-sans: system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
    --font-mono: ui-monospace, SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace;
    --bg: #f8fafc; --fg: #0f172a; --card: #ffffff; --muted: #64748b;
    --border: #cbd5e1; --primary: #1e293b; --on-primary: #ffffff;
    --accent: #16a34a; --danger: #dc2626; --warn: #b45309; --info: #2563eb;
    --space-1: 4px; --space-2: 8px; --space-3: 12px; --space-4: 16px; --space-5: 24px;
    --radius: 10px;
    --shadow: 0 1px 2px rgb(15 23 42 / .06), 0 4px 16px rgb(15 23 42 / .06);
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --bg: #0f172a; --fg: #f8fafc; --card: #1b2336; --muted: #94a3b8;
      --border: #334155; --primary: #e2e8f0; --on-primary: #0f172a;
      --accent: #22c55e; --danger: #f87171; --warn: #fbbf24; --info: #60a5fa;
      --shadow: 0 1px 2px rgb(0 0 0 / .3), 0 4px 16px rgb(0 0 0 / .25);
    }
  }
  * { box-sizing: border-box; }
  [hidden] { display: none !important; }
  html { scroll-padding-top: 72px; }
  body { margin: 0; background: var(--bg); color: var(--fg); font: 15px/1.5 var(--font-sans); }
  .app-header { position: sticky; top: 0; z-index: 10; display: flex; align-items: baseline; gap: var(--space-3); flex-wrap: wrap;
    padding: var(--space-3) var(--space-5); border-bottom: 1px solid var(--border);
    background: color-mix(in srgb, var(--bg) 92%, transparent); backdrop-filter: blur(8px); }
  h1 { font-size: 17px; margin: 0; letter-spacing: -.01em; }
  .sub { color: var(--muted); font-size: 13px; }
  #refreshed { margin-left: auto; font: 12px var(--font-mono); color: var(--muted); }
  main { max-width: 1180px; margin: 0 auto; padding: var(--space-5); display: grid; gap: var(--space-5); }
  section { display: grid; gap: var(--space-3); }
  h2 { font-size: 12px; text-transform: uppercase; letter-spacing: .08em; color: var(--muted); margin: 0; font-weight: 600; }
  h3 { margin: 0; font-size: 15px; }
  h4 { margin: var(--space-3) 0 0; font-size: 12px; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); }
  .cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: var(--space-3); }
  .card { background: var(--card); border: 1px solid var(--border); border-radius: var(--radius); padding: var(--space-3) var(--space-4); box-shadow: var(--shadow); }
  .card b { display: block; font-size: 24px; line-height: 1.2; font-variant-numeric: tabular-nums; }
  .card span { font-size: 11px; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); }
  .table-wrap { overflow-x: auto; border: 1px solid var(--border); border-radius: var(--radius); background: var(--card); box-shadow: var(--shadow); }
  table { border-collapse: collapse; width: 100%; font-size: 14px; }
  th, td { text-align: left; padding: var(--space-2) var(--space-3); border-bottom: 1px solid var(--border); vertical-align: top; }
  thead th { font-size: 11px; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); font-weight: 600; white-space: nowrap; }
  tbody tr:last-child td { border-bottom: 0; }
  tbody tr:hover td { background: color-mix(in srgb, var(--accent) 6%, transparent); }
  td.empty { color: var(--muted); text-align: center; padding: var(--space-5); }
  form { display: flex; gap: var(--space-2); flex-wrap: wrap; align-items: end; margin: 0; }
  .field { display: grid; gap: var(--space-1); font-size: 11px; text-transform: uppercase; letter-spacing: .05em; color: var(--muted); }
  .field input, .field select, .field textarea { font-size: 14px; text-transform: none; letter-spacing: normal; }
  .check { display: inline-flex; align-items: center; gap: var(--space-2); font-size: 13px; text-transform: none; }
  input, select, textarea, button { font: inherit; color: inherit; }
  input, select, textarea { background: var(--bg); border: 1px solid var(--border); border-radius: 8px; padding: 7px 10px; min-height: 34px; }
  textarea { min-height: 56px; resize: vertical; font-family: var(--font-mono); font-size: 13px !important; }
  button { cursor: pointer; border: 1px solid var(--border); background: var(--card); border-radius: 8px; padding: 7px 12px; min-height: 34px; font-size: 13px;
    transition: background-color .18s ease, border-color .18s ease, color .18s ease; }
  button:hover:not(:disabled) { border-color: var(--muted); }
  button[type="submit"] { background: var(--primary); color: var(--on-primary); border-color: var(--primary); }
  button[type="submit"]:hover:not(:disabled) { background: color-mix(in srgb, var(--primary) 85%, var(--bg)); }
  button.danger { color: var(--danger); border-color: color-mix(in srgb, var(--danger) 40%, var(--border)); }
  button.danger:hover { background: color-mix(in srgb, var(--danger) 10%, transparent); }
  button:disabled { opacity: .45; cursor: not-allowed; }
  :focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
  @media (pointer: coarse) { button, input, select { min-height: 44px; } }
  #notice { min-height: 20px; margin: 0; font-size: 13px; color: var(--danger); }
  #notice:not(:empty) { padding: var(--space-2) var(--space-3); border-radius: 8px;
    border: 1px solid color-mix(in srgb, var(--danger) 35%, transparent); background: color-mix(in srgb, var(--danger) 8%, transparent); }
  .badge { display: inline-block; padding: 1px 8px; border-radius: 999px; font-size: 11px; font-weight: 600; text-transform: uppercase; letter-spacing: .04em; border: 1px solid transparent; }
  .badge.active { color: var(--info); border-color: color-mix(in srgb, var(--info) 40%, transparent); background: color-mix(in srgb, var(--info) 10%, transparent); }
  .badge.completed { color: var(--accent); border-color: color-mix(in srgb, var(--accent) 40%, transparent); background: color-mix(in srgb, var(--accent) 10%, transparent); }
  .badge.transferred { color: var(--warn); border-color: color-mix(in srgb, var(--warn) 40%, transparent); background: color-mix(in srgb, var(--warn) 10%, transparent); }
  .badge.failed, .badge.abandoned, .badge.no_response { color: var(--danger); border-color: color-mix(in srgb, var(--danger) 40%, transparent); background: color-mix(in srgb, var(--danger) 10%, transparent); }
  .toolbar { display: flex; gap: var(--space-2); flex-wrap: wrap; align-items: center; }
  .pager { display: flex; align-items: center; gap: var(--space-3); }
  #calls-page { font: 12px var(--font-mono); color: var(--muted); }
  #call-detail { display: grid; gap: var(--space-3); padding: var(--space-4); background: var(--card); border: 1px solid var(--border); border-radius: var(--radius); box-shadow: var(--shadow); }
  #call-detail pre { margin: 0; padding: var(--space-3); background: var(--bg); border: 1px solid var(--border); border-radius: 8px; font: 12px/1.5 var(--font-mono); max-height: 240px; overflow: auto; }
  @media (max-width: 720px) {
    body { font-size: 14px; }
    .app-header { padding: var(--space-3); }
    main { padding: var(--space-3); gap: var(--space-4); }
    #refreshed { display: none; }
  }
  @media (prefers-reduced-motion: reduce) {
    *, *::before, *::after { transition: none !important; animation: none !important; }
  }
</style>
</head>
<body>
<header class="app-header">
  <h1>Convi-Flow Admin</h1>
  <span class="sub">Developed By Ernest Manamela · operator console</span>
  <span id="refreshed"></span>
  <button type="button" id="logout" hidden>Sign out</button>
</header>
<main>
<div class="cards" id="cards"></div>
<div id="notice" role="status" aria-live="polite"></div>

<form id="login-form" hidden>
  <label class="field">User<input name="username" autocomplete="username" required></label>
  <label class="field">Password<input name="password" type="password" autocomplete="current-password" required></label>
  <button type="submit">Sign in</button>
</form>

<section>
<h2>By agent</h2>
<div class="table-wrap"><table><thead><tr><th>Agent</th><th>Active</th><th>Completed</th><th>Transferred</th><th>Failed</th><th>Total</th></tr></thead><tbody id="agent-summary"></tbody></table></div>
</section>

<section>
<h2>Agents</h2>
<div class="table-wrap"><table><thead><tr><th>Slug</th><th>Name</th><th>Provider</th><th>Voice</th><th>Enabled</th><th></th></tr></thead><tbody id="agents"></tbody></table></div>
<form id="agent-form">
  <label class="field">Slug<input name="slug" required></label>
  <label class="field">Name<input name="name" required></label>
  <label class="field">Greeting<input name="greeting" required></label>
  <label class="field">Prompt<input name="prompt" required></label>
  <label class="field">Provider<input name="provider" value="voicestudio"></label>
  <label class="field">Voice<input name="voice" placeholder="optional"></label>
  <label class="check"><input type="checkbox" name="enabled" checked> Enabled</label>
  <label class="field">Tools policy<textarea name="tools_policy" placeholder='JSON, e.g. {"transfer": {}}' rows="2"></textarea></label>
  <button type="submit" id="agent-submit">Add agent</button>
  <button type="button" id="agent-cancel" hidden>Cancel</button>
</form>
</section>

<section>
<h2>Providers</h2>
<div class="table-wrap"><table><thead><tr><th>Key</th><th>Name</th><th>Kind</th><th>Base URL</th><th>Credential env</th><th></th></tr></thead><tbody id="providers"></tbody></table></div>
<form id="provider-form">
  <label class="field">Key<input name="key" required></label>
  <label class="field">Name<input name="name" required></label>
  <label class="field">Kind<input name="kind" placeholder="llm, stt_tts, telephony" required></label>
  <label class="field">Base URL<input name="base_url" required></label>
  <label class="field">Credential env<input name="api_key_env" placeholder="optional"></label>
  <button type="submit" id="provider-submit">Add provider</button>
  <button type="button" id="provider-cancel" hidden>Cancel</button>
</form>
</section>

<section>
<h2>Recent calls</h2>
<div class="toolbar">
  <input id="call-search" placeholder="Search UUID or agent" aria-label="Search calls by UUID or agent">
  <select id="call-filter" aria-label="Filter by outcome">
    <option value="">All outcomes</option>
    <option value="active">Active</option>
    <option value="completed">Completed</option>
    <option value="transferred">Transferred</option>
    <option value="abandoned">Abandoned</option>
    <option value="failed">Failed</option>
    <option value="no_response">No response</option>
  </select>
  <select id="agent-filter" aria-label="Filter by agent"><option value="">All agents</option></select>
</div>
<div class="table-wrap"><table><thead><tr><th>Started</th><th>Agent</th><th>Direction</th><th>Outcome</th><th>Duration</th><th>Tools</th><th></th></tr></thead><tbody id="calls"></tbody></table></div>
<div class="pager">
  <button type="button" id="calls-prev">Prev</button>
  <span id="calls-page"></span>
  <button type="button" id="calls-next">Next</button>
</div>
</section>

<section>
<div id="call-detail" hidden>
  <h3 id="call-detail-title"></h3>
  <pre id="call-detail-body"></pre>
  <h4>Tool calls</h4>
  <div class="table-wrap"><table><thead><tr><th>When</th><th>Tool</th><th>Status</th><th>Detail</th></tr></thead><tbody id="call-tool-calls"></tbody></table></div>
  <h4>Transcript</h4>
  <div class="table-wrap"><table><thead><tr><th>When</th><th>Role</th><th>Text</th></tr></thead><tbody id="call-turns"></tbody></table></div>
  <form id="call-finish-form" hidden>
    <label class="field">Outcome<select name="outcome">
      <option value="completed">Completed</option>
      <option value="transferred">Transferred</option>
      <option value="abandoned">Abandoned</option>
      <option value="failed">Failed</option>
      <option value="no_response">No response</option>
    </select></label>
    <button type="submit">Finish call</button>
  </form>
  <div><button type="button" id="call-detail-close">Close</button></div>
</div>
</section>

<section>
<h2>Settings</h2>
<div class="table-wrap"><table><tbody id="settings"></tbody></table></div>
</section>
</main>

<script>
let callRows = [];
const CALL_PAGE_SIZE = 20;
let callOffset = 0;
let callHasMore = false;
const notice = (text) => { document.getElementById('notice').textContent = text || ''; };
const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const AUTH_KEY = 'conviflow-auth';
const loginForm = document.getElementById('login-form');
const storedAuth = () => sessionStorage.getItem(AUTH_KEY);
const basicAuth = (user, pass) =>
  btoa(String.fromCharCode(...new TextEncoder().encode(user + ':' + pass)));
const showLogin = () => {
  if (loginForm.hidden) {
    loginForm.hidden = false;
    loginForm.username.focus();
  }
};
async function api(path, options = {}) {
  const headers = { 'X-Requested-With': 'ConviFlowUI', ...(options.headers || {}) };
  const auth = storedAuth();
  if (auth) headers.authorization = 'Basic ' + auth;
  const response = await fetch(path, { ...options, headers });
  if (response.status === 401) showLogin();
  if (!response.ok) {
    let detail = '';
    try { detail = (await response.json()).error || ''; } catch (_) {}
    throw new Error(path + ': HTTP ' + response.status + (detail ? ' - ' + detail : ''));
  }
  return response.status === 204 ? null : response.json();
}
function renderCalls() {
  const filter = document.getElementById('call-filter').value;
  const agent = document.getElementById('agent-filter').value;
  const term = document.getElementById('call-search').value.trim().toLowerCase();
  const rows = callRows
    .filter((c) => (!filter || c.outcome === filter) && (!agent || c.agent_slug === agent))
    .filter((c) => !term || c.call_uuid.toLowerCase().includes(term) || c.agent_slug.toLowerCase().includes(term));
  document.getElementById('calls').innerHTML = rows.length ? rows
    .map((c) => `<tr><td>${esc(c.started_at)}</td><td>${esc(c.agent_slug)}</td><td>${esc(c.direction)}</td><td><span class="badge ${esc(c.outcome)}">${esc(c.outcome)}</span></td><td>${Math.round(c.duration_sec)}s</td><td>${esc(c.tool_calls)}${c.tool_errors ? ` <span class="badge failed" title="${esc(c.tool_errors)} failed">${esc(c.tool_errors)} err</span>` : ''}</td><td><button data-call-detail="${esc(c.call_uuid)}">Details</button></td></tr>`)
    .join('') : '<tr><td class="empty" colspan="7">No calls match the filters.</td></tr>';
}
async function load() {
  try {
    const selectedAgent = document.getElementById('agent-filter').value;
    const summaryPath = '/api/calls/summary' + (selectedAgent ? '?agent=' + encodeURIComponent(selectedAgent) : '');
    const [agents, providers, calls, summary, settings, byAgent] = await Promise.all([
      api('/api/agents'), api('/api/providers'), api('/api/calls?limit=' + CALL_PAGE_SIZE + '&offset=' + callOffset), api(summaryPath), api('/api/settings'), api('/api/calls/summary/by-agent'),
    ]);
    document.getElementById('agents').innerHTML = agents.agents.length ? agents.agents.map((a) =>
      `<tr><td>${esc(a.slug)}</td><td>${esc(a.name)}</td><td>${esc(a.provider)}</td><td>${esc(a.voice)}</td><td>${a.enabled ? 'yes' : 'no'}</td>` +
      `<td><button data-edit-agent="${esc(a.slug)}">Edit</button> <button class="danger" data-delete-agent="${esc(a.slug)}">Delete</button></td></tr>`).join('')
      : '<tr><td class="empty" colspan="6">No agents yet - add one below.</td></tr>';
    document.getElementById('providers').innerHTML = providers.providers.length ? providers.providers.map((p) =>
      `<tr><td>${esc(p.key)}</td><td>${esc(p.name)}</td><td>${esc(p.kind)}</td><td>${esc(p.base_url)}</td><td>${esc(p.api_key_env)}</td>` +
      `<td><button data-edit-provider="${esc(p.key)}">Edit</button> <button class="danger" data-delete-provider="${esc(p.key)}">Delete</button></td></tr>`).join('')
      : '<tr><td class="empty" colspan="6">No providers yet - add one below.</td></tr>';
    callRows = calls.calls;
    callHasMore = callRows.length === CALL_PAGE_SIZE;
    document.getElementById('calls-prev').disabled = callOffset === 0;
    document.getElementById('calls-next').disabled = !callHasMore;
    document.getElementById('calls-page').textContent =
      'Page ' + (callOffset / CALL_PAGE_SIZE + 1) + (callHasMore ? '' : ' (last)');
    const agentFilter = document.getElementById('agent-filter');
    const slugs = [...new Set([...agents.agents.map((a) => a.slug), ...callRows.map((c) => c.agent_slug)])].sort();
    agentFilter.innerHTML = '<option value="">All agents</option>' +
      slugs.map((slug) => `<option value="${esc(slug)}">${esc(slug)}</option>`).join('');
    agentFilter.value = slugs.includes(selectedAgent) ? selectedAgent : '';
    renderCalls();
    const cards = [['Agents', agents.agents.length], ['Providers', providers.providers.length],
      ['Calls', Object.values(summary).reduce((a, b) => a + b, 0)],
      ['Active', summary.active || 0],
      ['Completed', summary.completed || 0]];
    document.getElementById('cards').innerHTML = cards.map(([label, value]) =>
      `<div class="card"><b>${value}</b><span>${esc(label)}</span></div>`).join('');
    document.getElementById('agent-summary').innerHTML = byAgent.agents.length ? byAgent.agents.map((a) =>
      `<tr><td>${esc(a.agent_slug)}</td><td>${a.outcomes.active || 0}</td><td>${a.outcomes.completed || 0}</td>` +
      `<td>${a.outcomes.transferred || 0}</td><td>${a.outcomes.failed || 0}</td><td>${a.total}</td></tr>`).join('')
      : '<tr><td class="empty" colspan="6">No calls yet.</td></tr>';
    const settingsRows = [
      ['Version', settings.version],
      ['Auth', settings.auth_enabled ? (settings.auth_configured ? 'enabled' : 'misconfigured (fail closed)') : 'disabled'],
      ['Agents store', settings.data.agents],
      ['Providers store', settings.data.providers],
      ['Calls store', settings.data.calls],
    ];
    document.getElementById('settings').innerHTML = settingsRows
      .map(([label, value]) => `<tr><th>${esc(label)}</th><td>${esc(value)}</td></tr>`).join('');
    document.getElementById('refreshed').textContent = 'Updated ' + new Date().toLocaleTimeString();
    notice('');
  } catch (error) { notice(error.message); }
}
const agentForm = document.getElementById('agent-form');
const agentCancel = document.getElementById('agent-cancel');
function resetAgentForm() {
  agentForm.reset(); agentForm.slug.disabled = false; delete agentForm.dataset.editing;
  document.getElementById('agent-submit').textContent = 'Add agent';
  agentCancel.hidden = true;
}
function agentPayload() {
  const data = {
    name: agentForm.name.value,
    greeting: agentForm.greeting.value,
    prompt: agentForm.prompt.value,
    provider: agentForm.provider.value.trim() || 'voicestudio',
    enabled: agentForm.enabled.checked,
  };
  const voice = agentForm.voice.value.trim();
  if (voice) data.voice = voice;
  const policy = agentForm.tools_policy.value.trim();
  if (policy) data.tools_policy = JSON.parse(policy);
  return data;
}
agentForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  try {
    const data = agentPayload();
    if (agentForm.dataset.editing) {
      await api('/api/agents/' + encodeURIComponent(agentForm.dataset.editing), { method: 'PATCH', headers: { 'content-type': 'application/json' }, body: JSON.stringify(data) });
    } else {
      data.slug = agentForm.slug.value;
      await api('/api/agents', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(data) });
    }
    resetAgentForm(); await load();
  } catch (error) { notice(error.message); }
});
agentCancel.addEventListener('click', resetAgentForm);
const providerForm = document.getElementById('provider-form');
const providerCancel = document.getElementById('provider-cancel');
function resetProviderForm() {
  providerForm.reset(); providerForm.key.disabled = false; delete providerForm.dataset.editing;
  document.getElementById('provider-submit').textContent = 'Add provider';
  providerCancel.hidden = true;
}
providerForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(providerForm).entries());
  for (const key of Object.keys(data)) if (!data[key]) delete data[key];
  try {
    if (providerForm.dataset.editing) {
      delete data.key;
      await api('/api/providers/' + encodeURIComponent(providerForm.dataset.editing), { method: 'PATCH', headers: { 'content-type': 'application/json' }, body: JSON.stringify(data) });
    } else {
      await api('/api/providers', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(data) });
    }
    resetProviderForm(); await load();
  } catch (error) { notice(error.message); }
});
providerCancel.addEventListener('click', resetProviderForm);
document.getElementById('call-filter').addEventListener('change', renderCalls);
document.getElementById('agent-filter').addEventListener('change', () => { load(); });
document.getElementById('call-search').addEventListener('input', renderCalls);
document.getElementById('calls-prev').addEventListener('click', () => {
  callOffset = Math.max(0, callOffset - CALL_PAGE_SIZE);
  load();
});
document.getElementById('calls-next').addEventListener('click', () => {
  callOffset += CALL_PAGE_SIZE;
  load();
});
let selectedCall = null;
async function showCall(callUuid) {
  const call = await api('/api/calls/' + encodeURIComponent(callUuid));
  selectedCall = call;
  document.getElementById('call-detail').hidden = false;
  document.getElementById('call-detail-title').textContent = call.call_uuid;
  document.getElementById('call-detail-body').textContent = JSON.stringify(call, null, 2);
  document.getElementById('call-finish-form').hidden = call.outcome !== 'active';
  const tools = await api('/api/calls/' + encodeURIComponent(callUuid) + '/tool-calls');
  document.getElementById('call-tool-calls').innerHTML = tools.tool_calls.length ? tools.tool_calls
    .map((t) => `<tr><td>${esc(t.created_at)}</td><td>${esc(t.tool)}</td><td>${esc(t.status)}</td><td>${esc(t.detail)}</td></tr>`)
    .join('') : '<tr><td class="empty" colspan="4">None recorded.</td></tr>';
  const turns = await api('/api/calls/' + encodeURIComponent(callUuid) + '/turns');
  document.getElementById('call-turns').innerHTML = turns.turns.length ? turns.turns
    .map((t) => `<tr><td>${esc(t.created_at)}</td><td>${esc(t.role)}</td><td>${esc(t.text)}</td></tr>`)
    .join('') : '<tr><td class="empty" colspan="3">No transcript recorded.</td></tr>';
}
document.getElementById('call-detail-close').addEventListener('click', () => {
  selectedCall = null;
  document.getElementById('call-detail').hidden = true;
});
document.getElementById('call-finish-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  if (!selectedCall) return;
  try {
    await api('/api/calls/' + encodeURIComponent(selectedCall.call_uuid) + '/finish', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ outcome: event.target.outcome.value }),
    });
    await showCall(selectedCall.call_uuid);
    await load();
  } catch (error) { notice(error.message); }
});
document.addEventListener('click', async (event) => {
  const button = event.target.closest('button');
  if (!button) return;
  try {
    if (button.dataset.editAgent) {
      const agent = await api('/api/agents/' + encodeURIComponent(button.dataset.editAgent));
      agentForm.slug.value = agent.slug; agentForm.slug.disabled = true;
      agentForm.name.value = agent.name; agentForm.greeting.value = agent.greeting; agentForm.prompt.value = agent.prompt;
      agentForm.provider.value = agent.provider; agentForm.voice.value = agent.voice || '';
      agentForm.enabled.checked = agent.enabled;
      agentForm.tools_policy.value = Object.keys(agent.tools_policy || {}).length ? JSON.stringify(agent.tools_policy, null, 2) : '';
      agentForm.dataset.editing = agent.slug;
      document.getElementById('agent-submit').textContent = 'Save agent';
      agentCancel.hidden = false;
    } else if (button.dataset.deleteAgent) {
      if (confirm('Delete agent ' + button.dataset.deleteAgent + '?')) {
        await api('/api/agents/' + encodeURIComponent(button.dataset.deleteAgent), { method: 'DELETE' });
        await load();
      }
    } else if (button.dataset.editProvider) {
      const provider = await api('/api/providers/' + encodeURIComponent(button.dataset.editProvider));
      providerForm.key.value = provider.key; providerForm.key.disabled = true;
      providerForm.name.value = provider.name; providerForm.kind.value = provider.kind;
      providerForm.base_url.value = provider.base_url;
      providerForm.api_key_env.value = provider.api_key_env || '';
      providerForm.dataset.editing = provider.key;
      document.getElementById('provider-submit').textContent = 'Save provider';
      providerCancel.hidden = false;
    } else if (button.dataset.callDetail) {
      await showCall(button.dataset.callDetail);
    } else if (button.dataset.deleteProvider) {
      if (confirm('Delete provider ' + button.dataset.deleteProvider + '?')) {
        await api('/api/providers/' + encodeURIComponent(button.dataset.deleteProvider), { method: 'DELETE' });
        await load();
      }
    }
  } catch (error) { notice(error.message); }
});
loginForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  sessionStorage.setItem(AUTH_KEY, basicAuth(loginForm.username.value, loginForm.password.value));
  loginForm.reset();
  loginForm.hidden = true;
  document.getElementById('logout').hidden = false;
  await load();
});
document.getElementById('logout').addEventListener('click', () => {
  sessionStorage.removeItem(AUTH_KEY);
  document.getElementById('logout').hidden = true;
  showLogin();
  notice('Signed out.');
});
document.getElementById('logout').hidden = !storedAuth();
load();
setInterval(load, 5000);
</script>
</body>
</html>
"""

__all__ = ["ADMIN_HTML"]
