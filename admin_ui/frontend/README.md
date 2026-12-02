# Convi-Flow Admin UI

**Developed By Ernest Manamela**

Operator console for the Convi-Flow voice service. This is Task 2 of the Admin
UI port (see `docs/superpowers/plans/2026-12-02-admin-ui-port.md`): the
application shell, authentication, and dashboard. Configuration editing and
log streaming arrive in Task 3; capability pages (call history, tools, agents)
arrive with their engine features.

## What exists now

- Login screen backed by the service admin API (`/admin/health` credential
  check); the session stays in `sessionStorage` for the browser tab only.
- App shell with sidebar navigation, header, theme toggle, and a skip link.
- Dashboard: service card (name, version, uptime, PID), active calls with
  live call UUIDs, provider reachability, auto-refresh every 10 seconds.
- Vitest coverage for routing, login failure/success, and the dashboard view.

## Development

Requires Node.js 22 (see `engines` in `package.json`).

```bash
cd admin_ui/frontend
npm install
npm run dev        # Vite dev server; proxies /admin to 127.0.0.1:8090
npm test           # Vitest
npm run typecheck  # tsc --noEmit
npm run build      # typecheck + production build into dist/
```

The dev proxy expects the Convi-Flow service running with the admin API
enabled (`service.admin_enabled: true` plus admin credentials in the
environment) on `127.0.0.1:8090`.

## Identity rules

This UI presents one identity only: Convi-Flow. Do not reintroduce inherited
product names, mascots, or branding from the upstream project. Every tracked
file carries the `Developed By Ernest Manamela` credit, enforced by
`scripts/validate_conviflow.py` at the repository root.