#!/usr/bin/env bash
# Deploy one image tag on the VM (Stage 7, ADR 0015). Run by `make deploy tag=<sha>` over SSH.
#
#   RDX_TAG=<sha> /opt/researchdex/deploy.sh
#
# Steps: pull both images → migrate → up -d → smoke test. Stops at the first failure and says
# which step failed. It never rolls back by itself: rollback is a deploy of the previous tag
# (docs/RUNBOOK.md), because a rollback across a migration needs a person's decision.
set -euo pipefail

: "${RDX_TAG:?set RDX_TAG to the image tag (the git sha)}"
ROOT=/opt/researchdex
COMPOSE=(docker compose -f "$ROOT/compose.prod.yml" --env-file "$ROOT/.env")
export RDX_TAG RDX_ENV_FILE="$ROOT/.env"

step() { printf '\n== %s\n' "$*"; }
fail() { printf '\nDEPLOY FAILED at: %s\nThe previous tag is in %s/deployed_tags.\n' "$1" "$ROOT" >&2; exit 1; }

[ "$(stat -c %a "$ROOT/.env")" = "600" ] || fail ".env must be mode 600"
if grep -q 'docker[.]sock' "$ROOT/compose.prod.yml"; then fail "compose.prod.yml mounts the Docker socket"; fi

step "pull $RDX_TAG"
"${COMPOSE[@]}" pull --quiet api worker caddy migrate bucket-init || fail "pull"

step "migrate"
"${COMPOSE[@]}" run --rm migrate || fail "migrate"

step "up"
"${COMPOSE[@]}" up -d --remove-orphans || fail "up"

step "smoke"
host=$(grep -E '^RDX_HOST=' "$ROOT/.env" | cut -d= -f2-)
ok=""
for _ in $(seq 1 30); do
  if curl -fsS --max-time 5 "https://$host/health/ready" >/dev/null; then ok=1; break; fi
  sleep 2
done
[ -n "$ok" ] || fail "smoke: https://$host/health/ready did not answer"
curl -fsS --max-time 5 "https://$host/" | grep -q '<div id="root">' || fail "smoke: the app page"
code=$(curl -s -o /dev/null -w '%{http_code}' "https://$host/metrics")
[ "$code" = "404" ] || fail "smoke: /metrics is public (HTTP $code)"

printf '%s %s\n' "$(date -u +%FT%TZ)" "$RDX_TAG" >> "$ROOT/deployed_tags"
step "deployed $RDX_TAG"
