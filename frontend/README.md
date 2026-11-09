# Frontend

React 19, strict TypeScript, Vite, Tailwind v4, TanStack Router and Query, Zustand.

| Task | Command |
|---|---|
| Install | `make web-install` |
| Dev server (proxies `/api` to port 8000) | `make web-dev` |
| Regenerate API types | `make web-types` |
| Types, lint, formatting, unit tests | `make web-check` |
| Browser tests (needs `make up-deps`) | `make e2e` |

API types come only from `src/api/schema.d.ts`, which is generated. Do not edit it.

## Testing on a phone from WSL2

Compose binds to `127.0.0.1` and default WSL2 networking is NAT-ed, so a phone cannot reach
the dev server directly.

1. Preferred: in `%UserProfile%\.wslconfig` set `networkingMode=mirrored` under `[wsl2]`, then
   run `wsl --shutdown`.
2. Fallback: on Windows, add a `netsh interface portproxy` rule for port 5173 and allow that
   port through the firewall.

Add the address you open on the phone, such as `http://192.168.1.20:5173`, to `CORS_ORIGINS`.
The WebSocket Origin check refuses any origin that is not listed.
