# ADR 0017: "Continue with Google" (OpenID Connect)

- **Status:** accepted
- **Date:** 2026-12-06
- **Deciders:** Hassan (asked for it, registered the redirect URIs)

## Context

People asked to sign in with Google. The API already has password accounts, invite-only
registration, server-side sessions (HttpOnly cookie + CSRF header), per-address rate limits and
daily quotas. Google sign-in must not bypass any of them.

## Decisions

1. **Server-side Authorization Code flow with PKCE (S256), state and nonce.** No implicit flow,
   no token in the browser, no Google JavaScript SDK. The browser only follows redirects.
2. **Library: PyJWT (with `cryptography`) + the existing async `httpx`.** PyJWT verifies RS256
   ID tokens (signature, `aud`, `exp`/`iat` with 60 s leeway, required claims); `httpx` does the
   token exchange and fetches Google's JWKS, cached for an hour and refetched once on an unknown
   key id (rotation). Chosen over Authlib because we need only ID-token verification and one
   token request, and over `PyJWKClient` because it fetches keys with blocking I/O inside async
   code. Issuer (`https://accounts.google.com` or `accounts.google.com`), nonce (constant-time)
   and `email_verified == true` are checked in our code.
3. **Flow state in Redis.** `GET /api/auth/google/start` stores state, nonce, PKCE verifier, the
   mode (login/register), the invite code and `next` under a random key for 10 minutes, and sets
   that key as an HttpOnly, Secure (outside development), **SameSite=Lax** cookie scoped to
   `/api/auth/google` (Lax because the callback is a cross-site top-level redirect from Google).
   The callback reads the entry with `GETDEL` (single use), so a forged or replayed state also
   burns the real one.
4. **Callback path exactly `/api/auth/google/callback`**, mounted outside `/api/v1` because it is
   the URI registered with Google. Caddy and the Vite dev proxy forward all of `/api`, so
   `http://localhost:5173/api/auth/google/callback` works locally.
5. **Accounts.** Identities live in `user_identities (provider, subject UNIQUE, user_id, email)`
   (migration 0020); `users.password_hash` may be NULL (password login then fails). A known `sub`
   signs in. An unknown `sub` whose verified email belongs to an existing account is linked, with
   an audit event, and **that link takes the account over** (security audit M1, 6 Dec 2026):
   password registration never proved who owns the address, so the password set at registration
   is removed and every open session of the account ends; from then on that person signs in with
   Google. Admin accounts are never linked automatically (refused, "link_admin"), and an account
   keeps at most one Google identity ("link_conflict"). A new person needs an invite exactly as today: the register page sends the
   code, which is checked before the redirect, carried in the server-side state and consumed
   atomically only by a successful callback. On the login page a new person is told: "No account
   for this Google address yet. Ask for an invite, then sign up with Google." Google never grants
   admin. The session is the same cookie + CSRF token as a password login; `sessions.method`
   records "google" for the account menu.
6. **Refusals** (bad/expired/replayed state, denied consent, failed exchange, bad token, wrong
   aud/iss, expired, nonce mismatch, unverified email, no account, no invite) redirect to the
   login or register page with a reason code the page shows as a plain sentence. The reason is
   logged; codes, tokens and the client secret never are.
7. **`next`** is only a same-origin relative path (`/...`, not `//`, no scheme, no backslash).
8. **Rate limits** per address on start and on callback (`RATE_OIDC_PER_15MIN`, fail closed).
9. **Config:** `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET` (SecretStr), optional
   `GOOGLE_OAUTH_REDIRECT_URI` (default `https://${RDX_HOST}/api/auth/google/callback` when
   deployed). Unset → the feature is off and the button hidden (`GET /api/v1/auth/providers`).
   In `compose.prod.yml` the secret reaches the api container only.
10. **Tests without Google:** mocked token/JWKS endpoints with a test RSA key. For the browser
    journey a fake provider is served by the API itself when `OIDC_FAKE_ENABLED=true`, which
    Settings refuses outside local, test and ci (tested).

## Consequences and known gaps

- CSP is unchanged: top-level navigation to Google needs no `connect-src` or `form-action` change.
- Caddy's **access** log and its **error** log (written with the full request when the API is
  unreachable) use one shared filter (`redacted_log` in `infra/caddy/Caddyfile`): the query of the
  callback and start URLs, share tokens, the CSRF header and the Referer never reach either log.
  CI sends requests with marker values while no API runs and fails if one appears in any line.
  (Hassan, 6 Dec: filter the error log too.)
- A person who registered with a password and later uses "Continue with Google" with the same
  verified address loses password sign-in and their open sessions end (by design, above; admins
  are never linked automatically). Confirmed by Hassan on 6 Dec (D12).
- The start URL carries the invite code in its query: the Caddy access log redacts it too.
- While the Google app is in "Testing" publishing status, only listed test users can sign in.
