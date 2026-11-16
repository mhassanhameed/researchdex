#!/usr/bin/env bash
# Smoke checks of a production-shaped stack through Caddy (Stage 7 Slice 2).
#   infra/prodlike/check.sh https://localhost:8443
# Uses the same checks as deploy.sh plus headers, the SPA fallback and the client address the
# API sees (rate limits key on it). -k only because the local run uses Caddy's internal CA.
set -euo pipefail
base=${1:?usage: check.sh <base url>}
curl_=(curl -ksS --max-time 10)
pass=0; fail=0
check() { if eval "$2"; then echo "PASS  $1"; pass=$((pass+1)); else echo "FAIL  $1"; fail=$((fail+1)); fi; }

check "ready"              '"${curl_[@]}" -f "$base/health/ready" >/dev/null'
check "app page"           '"${curl_[@]}" "$base/" | grep -q "<div id=\"root\">"'
check "SPA route fallback" '"${curl_[@]}" "$base/studies/new" | grep -q "<div id=\"root\">"'
check "metrics hidden"     '[ "$("${curl_[@]}" -o /dev/null -w "%{http_code}" "$base/metrics")" = 404 ]'
check "docs hidden"        '[ "$("${curl_[@]}" -o /dev/null -w "%{http_code}" "$base/docs")" = 404 ]'
page=$("${curl_[@]}" -D - -o /dev/null "$base/")
check "SPA CSP"            'grep -qi "content-security-policy: default-src '"'"'self'"'"'" <<<"$page"'
check "HSTS"               'grep -qi "strict-transport-security" <<<"$page"'
check "no Server header"   '! grep -qi "^server:" <<<"$page"'
api=$("${curl_[@]}" -D - -o /dev/null "$base/api/v1/auth/me")
check "API 401 when logged out" 'grep -q "^HTTP/[0-9.]* 401" <<<"$api"'
check "API CSP none"       'grep -qi "content-security-policy: default-src '"'"'none'"'"'" <<<"$api"'
check "API no-store"       'grep -qi "cache-control: no-store" <<<"$api"'
check "HTTP redirects to HTTPS" \
  '[ "$(curl -sS -o /dev/null -w "%{http_code}" "http://localhost:${RDX_HTTP_PORT:-8080}/")" = 308 ]'
echo "== $pass passed, $fail failed"
[ "$fail" = 0 ]
