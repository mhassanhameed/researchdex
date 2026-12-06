#!/usr/bin/env bash
# Deploy one image tag on the VM (Stage 7, ADR 0015). Run by `make deploy tag=<sha>` over SSH.
#
#   RDX_TAG=<sha> /opt/researchdex/deploy.sh
#
# Steps: pull both images → migrate → up -d → smoke test. Stops at the first failure; the LAST
# line of a failed deploy is always "DEPLOY FAILED at: <step>" and the exit status is non-zero.
# "deployed <tag>" is printed only after every smoke check passed. It never rolls back by itself:
# rollback is a deploy of the previous tag (docs/RUNBOOK.md), because a rollback across a
# migration needs a person's decision.
#
# The smoke step waits up to RDX_SMOKE_TIMEOUT seconds (default 120) for the edge to answer over
# HTTPS: on a first deploy Caddy has no certificate until Let's Encrypt issues one, and until then
# a TLS handshake fails ("tlsv1 alert internal error"). Tests override RDX_ROOT and the timings.
set -euo pipefail

: "${RDX_TAG:?set RDX_TAG to the image tag (the git sha)}"
ROOT=${RDX_ROOT:-/opt/researchdex}
SMOKE_TIMEOUT=${RDX_SMOKE_TIMEOUT:-120}
SMOKE_INTERVAL=${RDX_SMOKE_INTERVAL:-5}
COMPOSE=(docker compose -f "$ROOT/compose.prod.yml" --env-file "$ROOT/.env")
export RDX_TAG RDX_ENV_FILE="$ROOT/.env"

current="checks"
finished=""
step() { current=$1; printf '\n== %s\n' "$*"; }
# fail <step> [detail...]: details first, then the verdict as the very last line.
fail() {
  local at=$1; shift
  if [ $# -gt 0 ]; then printf '\n%s\n' "$@" >&2; fi
  printf '\nThe previous tag is in %s/deployed_tags.\nDEPLOY FAILED at: %s\n' "$ROOT" "$at" >&2
  finished=1
  exit 1
}
# Any exit that did not go through fail() or reach the end (set -e, a signal) still says so.
on_exit() {
  local status=$?
  if [ -z "$finished" ] && [ "$status" -ne 0 ]; then
    printf '\nUnexpected error (exit %s).\nDEPLOY FAILED at: %s\n' "$status" "$current" >&2
  fi
}
trap on_exit EXIT

[ "$(stat -c %a "$ROOT/.env")" = "600" ] || fail checks ".env must be mode 600"
if grep -q 'docker[.]sock' "$ROOT/compose.prod.yml"; then fail checks "compose.prod.yml mounts the Docker socket"; fi

step pull "$RDX_TAG"
"${COMPOSE[@]}" pull --quiet api worker caddy migrate bucket-init || fail pull

# Security audit L5: the pulled images must be the ones the Release images run built for this
# commit (`make deploy` passes their digests); a tag re-pushed later cannot be deployed. A tag
# built before L5 has no recorded digests: only RDX_ALLOW_UNVERIFIED=1 (make deploy unverified=1).
step verify
if [ -n "${RDX_API_DIGEST:-}${RDX_WEB_DIGEST:-}" ]; then
  images=$("${COMPOSE[@]}" config --images) || fail verify "compose config --images"
  for pair in "researchdex-api=${RDX_API_DIGEST:-}" "researchdex-web=${RDX_WEB_DIGEST:-}"; do
    name=${pair%%=*}
    want=${pair#*=}
    [[ "$want" =~ ^sha256:[0-9a-f]{64}$ ]] || fail verify "$name: malformed expected digest '$want'"
    ref=""
    while read -r line; do
      case "$line" in */"$name":*) ref=$line ;; esac
    done <<<"$images"
    [ -n "$ref" ] || fail verify "$name is not in compose.prod.yml"
    got=$(docker image inspect --format '{{range .RepoDigests}}{{println .}}{{end}}' "$ref") ||
      fail verify "$name: $ref was not pulled"
    case $'\n'"$got" in
      *"@$want"*) printf '%s %s\n' "$name" "$want" ;;
      *) fail verify "$name: $ref has digest(s) $(printf '%s' "$got" | tr '\n' ' ')but the Release images run recorded $want" ;;
    esac
  done
elif [ "${RDX_ALLOW_UNVERIFIED:-}" = "1" ]; then
  printf 'WARNING: image digests NOT checked (RDX_ALLOW_UNVERIFIED=1)\n'
else
  fail verify "no expected image digests (RDX_API_DIGEST, RDX_WEB_DIGEST): run make deploy, or unverified=1 for a tag built before they were recorded"
fi

step migrate
"${COMPOSE[@]}" run --rm migrate || fail migrate

step up
"${COMPOSE[@]}" up -d --remove-orphans || fail up

step smoke
host=$(grep -E '^RDX_HOST=' "$ROOT/.env" | tail -1 | cut -d= -f2- | sed -e 's/[[:space:]"'"'"']//g' || true)
[ -n "$host" ] || fail smoke "RDX_HOST is not set in $ROOT/.env"

# 1. Wait for the edge: HTTPS with a valid certificate and a ready API. curl's own error lines
#    are captured, not printed, so a wait that ends well shows no scary TLS errors.
attempts=$(( (SMOKE_TIMEOUT + SMOKE_INTERVAL - 1) / SMOKE_INTERVAL ))
if [ "$attempts" -lt 1 ]; then attempts=1; fi
ok=""
err=""
for ((i = 1; i <= attempts; i++)); do
  if err=$(curl -fsS --max-time 5 -o /dev/null "https://$host/health/ready" 2>&1); then
    ok=1
    break
  fi
  printf 'waiting for https://%s (attempt %d/%d): %s\n' "$host" "$i" "$attempts" "${err:-no answer}"
  if [ "$SECONDS" -ge "$SMOKE_TIMEOUT" ] || [ "$i" -ge "$attempts" ]; then break; fi
  sleep "$SMOKE_INTERVAL"
done
if [ -z "$ok" ]; then
  hint="https://$host/health/ready did not answer within ${SMOKE_TIMEOUT}s. Last error: ${err:-none}"
  case "$err" in
    *"(35)"* | *"(60)"* | *SSL* | *TLS* | *tlsv1* | *certificate*)
      hint+=$'\n'"This is a TLS failure: Caddy has no valid certificate. Read its log:"
      hint+=$'\n'"  docker compose -f $ROOT/compose.prod.yml --env-file $ROOT/.env logs --no-color caddy | tail -100"
      ;;
  esac
  fail smoke "$hint"
fi

# 2. The app page is served (body captured first: no grep -q on a pipe, which can SIGPIPE curl).
page=$(curl -fsS --max-time 10 "https://$host/" 2>&1) || fail smoke "the app page: $page"
case "$page" in
  *'<div id="root">'*) ;;
  *) fail smoke "the app page has no <div id=\"root\">" ;;
esac

# 3. Metrics are never public.
code=$(curl -s -o /dev/null --max-time 5 -w '%{http_code}' "https://$host/metrics" 2>/dev/null) || true
[ "$code" = "404" ] || fail smoke "/metrics answered HTTP ${code:-none}, expected 404"

# 4. The model provider is reachable from this region (30 Nov 2026: Anthropic refused every
#    request from Azure East Asia with 403 "Request not allowed"). The probe runs inside the api
#    container (which holds no provider key), sends an empty body with NO key, and treats any
#    401/400-type answer as reachable. Exit 3 = 403 = the region is blocked.
step anthropic-region
probe_status=0
probe_out=$("${COMPOSE[@]}" exec -T api python -m scripts.anthropic_reachability 2>&1) || probe_status=$?
printf '%s\n' "$probe_out"
case "$probe_status" in
  0) ;;
  3) fail "anthropic-region (403 — region blocked)" \
       "api.anthropic.com refuses requests from this VM's region. Move the VM to a supported region (docs/RUNBOOK.md)." ;;
  *) fail anthropic-region "api.anthropic.com did not answer from the api container (exit $probe_status)." ;;
esac

printf '%s %s\n' "$(date -u +%FT%TZ)" "$RDX_TAG" >> "$ROOT/deployed_tags"
finished=1
step "deployed $RDX_TAG"
