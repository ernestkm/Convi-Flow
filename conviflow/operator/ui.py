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
  :root { color-scheme: light dark; }
  body { font: 14px/1.45 system-ui, sans-serif; margin: 0; padding: 24px; }
  h1 { font-size: 20px; margin: 0 0 4px; }
  h2 { font-size: 15px; margin: 24px 0 8px; }
  .sub { opacity: .65; margin-bottom: 16px; }
  .cards { display: flex; gap: 12px; flex-wrap: wrap; }
  .card { border: 1px solid #8884; border-radius: 8px; padding: 10px 16px; min-width: 120px; }
  .card b { display: block; font-size: 20px; }
  table { border-collapse: collapse; width: 100%; max-width: 980px; }
  th, td { text-align: left; padding: 6px 8px; border-bottom: 1px solid #8883; }
  form { display: flex; gap: 8px; flex-wrap: wrap; margin: 8px 0; }
  input, select, button, textarea { padding: 6px 8px; border: 1px solid #8886; border-radius: 6px; font: inherit; }
  button { cursor: pointer; }
  .danger { color: #b00; }
  #notice { min-height: 18px; margin-top: 8px; color: #b00; }
</style>
</head>
<body>
<h1>Convi-Flow Admin</h1>
<div class="sub">Developed By Ernest Manamela · operator console</div>
<div class="cards" id="cards"></div>
<div id="notice"></div>

<h2>By agent</h2>
<table><thead><tr><th>Agent</th><th>Active</th><th>Completed</th><th>Transferred</th><th>Failed</th><th>Total</th></tr></thead><tbody id="agent-summary"></tbody></table>

<form id="login-form" hidden>
  <input name="username" placeholder="username" autocomplete="username" required>
  <input name="password" type="password" placeholder="password" autocomplete="current-password" required>
  <button type="submit">Sign in</button>
  <button type="button" id="logout">Sign out</button>
</form>

<h2>Agents</h2>
<table><thead><tr><th>Slug</th><th>Name</th><th>Provider</th><th>Voice</th><th>Enabled</th><th></th></tr></thead><tbody id="agents"></tbody></table>
<form id="agent-form">
  <input name="slug" placeholder="slug" required>
  <input name="name" placeholder="name" required>
  <input name="greeting" placeholder="greeting" required>
  <input name="prompt" placeholder="prompt" required>
  <input name="provider" placeholder="provider" value="voicestudio">
  <input name="voice" placeholder="voice (optional)">
  <label><input type="checkbox" name="enabled" checked> enabled</label>
  <textarea name="tools_policy" placeholder='tools policy JSON (optional)' rows="2"></textarea>
  <button type="submit" id="agent-submit">Add agent</button>
  <button type="button" id="agent-cancel" hidden>Cancel</button>
</form>

<h2>Providers</h2>
<table><thead><tr><th>Key</th><th>Name</th><th>Kind</th><th>Base URL</th><th>Credential env</th><th></th></tr></thead><tbody id="providers"></tbody></table>
<form id="provider-form">
  <input name="key" placeholder="key" required>
  <input name="name" placeholder="name" required>
  <input name="kind" placeholder="kind (llm, stt_tts, telephony)" required>
  <input name="base_url" placeholder="base URL" required>
  <input name="api_key_env" placeholder="credential env name (optional)">
  <button type="submit" id="provider-submit">Add provider</button>
  <button type="button" id="provider-cancel" hidden>Cancel</button>
</form>

<h2>Recent calls</h2>
<input id="call-search" placeholder="search UUID or agent">
<select id="call-filter">
  <option value="">All outcomes</option>
  <option value="active">Active</option>
  <option value="completed">Completed</option>
  <option value="transferred">Transferred</option>
  <option value="abandoned">Abandoned</option>
  <option value="failed">Failed</option>
  <option value="no_response">No response</option>
</select>
<select id="agent-filter"><option value="">All agents</option></select>
<table><thead><tr><th>Started</th><th>Agent</th><th>Direction</th><th>Outcome</th><th>Duration</th><th></th></tr></thead><tbody id="calls"></tbody></table>
<div>
  <button type="button" id="calls-prev">Prev</button>
  <span id="calls-page"></span>
  <button type="button" id="calls-next">Next</button>
</div>

<div id="call-detail" hidden>
  <h3 id="call-detail-title"></h3>
  <pre id="call-detail-body"></pre>
  <h4>Tool calls</h4>
  <table><thead><tr><th>When</th><th>Tool</th><th>Status</th><th>Detail</th></tr></thead><tbody id="call-tool-calls"></tbody></table>
  <h4>Transcript</h4>
  <table><thead><tr><th>When</th><th>Role</th><th>Text</th></tr></thead><tbody id="call-turns"></tbody></table>
  <form id="call-finish-form" hidden>
    <select name="outcome">
      <option value="completed">Completed</option>
      <option value="transferred">Transferred</option>
      <option value="abandoned">Abandoned</option>
      <option value="failed">Failed</option>
      <option value="no_response">No response</option>
    </select>
    <button type="submit">Finish call</button>
  </form>
  <button type="button" id="call-detail-close">Close</button>
</div>

<h2>Settings</h2>
<table><tbody id="settings"></tbody></table>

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
const showLogin = () => { loginForm.hidden = false; };
async function api(path, options = {}) {
  const headers = { ...(options.headers || {}) };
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
  document.getElementById('calls').innerHTML = callRows
    .filter((c) => (!filter || c.outcome === filter) && (!agent || c.agent_slug === agent))
    .filter((c) => !term || c.call_uuid.toLowerCase().includes(term) || c.agent_slug.toLowerCase().includes(term))
    .map((c) => `<tr><td>${esc(c.started_at)}</td><td>${esc(c.agent_slug)}</td><td>${esc(c.direction)}</td><td>${esc(c.outcome)}</td><td>${Math.round(c.duration_sec)}s</td><td><button data-call-detail="${esc(c.call_uuid)}">Details</button></td></tr>`)
    .join('');
}
async function load() {
  try {
    const selectedAgent = document.getElementById('agent-filter').value;
    const summaryPath = '/api/calls/summary' + (selectedAgent ? '?agent=' + encodeURIComponent(selectedAgent) : '');
    const [agents, providers, calls, summary, settings, byAgent] = await Promise.all([
      api('/api/agents'), api('/api/providers'), api('/api/calls?limit=' + CALL_PAGE_SIZE + '&offset=' + callOffset), api(summaryPath), api('/api/settings'), api('/api/calls/summary/by-agent'),
    ]);
    document.getElementById('agents').innerHTML = agents.agents.map((a) =>
      `<tr><td>${esc(a.slug)}</td><td>${esc(a.name)}</td><td>${esc(a.provider)}</td><td>${esc(a.voice)}</td><td>${a.enabled ? 'yes' : 'no'}</td>` +
      `<td><button data-edit-agent="${esc(a.slug)}">Edit</button> <button class="danger" data-delete-agent="${esc(a.slug)}">Delete</button></td></tr>`).join('');
    document.getElementById('providers').innerHTML = providers.providers.map((p) =>
      `<tr><td>${esc(p.key)}</td><td>${esc(p.name)}</td><td>${esc(p.kind)}</td><td>${esc(p.base_url)}</td><td>${esc(p.api_key_env)}</td>` +
      `<td><button data-edit-provider="${esc(p.key)}">Edit</button> <button class="danger" data-delete-provider="${esc(p.key)}">Delete</button></td></tr>`).join('');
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
      `<div class="card"><b>${value}</b>${esc(label)}</div>`).join('');
    document.getElementById('agent-summary').innerHTML = byAgent.agents.map((a) =>
      `<tr><td>${esc(a.agent_slug)}</td><td>${a.outcomes.active || 0}</td><td>${a.outcomes.completed || 0}</td>` +
      `<td>${a.outcomes.transferred || 0}</td><td>${a.outcomes.failed || 0}</td><td>${a.total}</td></tr>`).join('');
    const settingsRows = [
      ['Version', settings.version],
      ['Auth', settings.auth_enabled ? (settings.auth_configured ? 'enabled' : 'misconfigured (fail closed)') : 'disabled'],
      ['Agents store', settings.data.agents],
      ['Providers store', settings.data.providers],
      ['Calls store', settings.data.calls],
    ];
    document.getElementById('settings').innerHTML = settingsRows
      .map(([label, value]) => `<tr><th>${esc(label)}</th><td>${esc(value)}</td></tr>`).join('');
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
  document.getElementById('call-tool-calls').innerHTML = tools.tool_calls
    .map((t) => `<tr><td>${esc(t.created_at)}</td><td>${esc(t.tool)}</td><td>${esc(t.status)}</td><td>${esc(t.detail)}</td></tr>`)
    .join('');
  const turns = await api('/api/calls/' + encodeURIComponent(callUuid) + '/turns');
  document.getElementById('call-turns').innerHTML = turns.turns
    .map((t) => `<tr><td>${esc(t.created_at)}</td><td>${esc(t.role)}</td><td>${esc(t.text)}</td></tr>`)
    .join('');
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
  await load();
});
document.getElementById('logout').addEventListener('click', () => {
  sessionStorage.removeItem(AUTH_KEY);
  showLogin();
  notice('Signed out.');
});
load();
setInterval(load, 5000);
</script>
</body>
</html>
"""

__all__ = ["ADMIN_HTML"]
