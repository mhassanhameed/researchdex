#!/usr/bin/env bash
# Restore drill (Stage 7 DoD, ADR 0015): restore a backup somewhere fresh and prove it is whole.
#
#   infra/backup/restore_drill.sh <backup folder>        (make restore-drill [dir=...])
#
# 1. checksums of the backup files;
# 2. Postgres: restore into a NEW database next to the live one, then compare every table's row
#    count and content hash with the fingerprints taken at backup time;
# 3. objects: unpack the archive into a temporary folder, serve it with a temporary SeaweedFS
#    container, list it through our own S3 client, and compare key, size and ETag with the
#    listing taken at backup time.
# The live database and object store are only read. Temporary things are removed at the end.
# Prints PASS or FAIL per check and writes drill.json into the backup folder.
set -euo pipefail

dir=${1:?usage: restore_drill.sh <backup folder>}
dir=$(cd "$dir" && pwd)
RDX_ROOT=${RDX_ROOT:-/opt/researchdex}
RDX_COMPOSE=${RDX_COMPOSE:-docker compose -f $RDX_ROOT/compose.prod.yml --env-file $RDX_ROOT/.env}
RDX_PROJECT=${RDX_PROJECT:-researchdex}
read -r -a COMPOSE <<<"$RDX_COMPOSE"
# compose.prod.yml refuses to load without RDX_TAG: take it from the running API (security L3).
if [ -z "${RDX_TAG:-}" ]; then
  RDX_TAG=$(docker inspect --format '{{.Config.Image}}' "$RDX_PROJECT-api-1" 2>/dev/null |
    sed 's/.*://') || RDX_TAG=""
  if [ -n "$RDX_TAG" ]; then export RDX_TAG; fi
fi
here=$(cd "$(dirname "$0")" && pwd)
drill_db=rdx_restore_drill
tag=$$
seaweed="rdx-drill-seaweed-$tag"
network="rdx-drill-$tag"
work=$(mktemp -d)
results=()

cleanup() {
  docker rm -f "$seaweed" >/dev/null 2>&1 || true
  docker network rm "$network" >/dev/null 2>&1 || true
  "${COMPOSE[@]}" exec -T postgres sh -c \
    "dropdb -U \"\$POSTGRES_USER\" --if-exists $drill_db" >/dev/null 2>&1 || true
  # Files unpacked by the container belong to its user; remove them the same way.
  docker run --rm --network none -v "$work":/w alpine:3.20 sh -c 'rm -rf /w/*' >/dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT
trap 'echo "== restore drill: ABORTED at line $LINENO (exit $?); RDX_COMPOSE=$RDX_COMPOSE" >&2' ERR

record() { # name, PASS|FAIL, detail
  printf '%-10s %s  %s\n' "$1" "$2" "$3"
  results+=("{\"check\": \"$1\", \"result\": \"$2\", \"detail\": \"$3\"}")
}

# ---------------------------------------------------------------- 1. checksums
if (cd "$dir" && sha256sum --quiet -c SHA256SUMS); then
  record checksums PASS "$(wc -l <"$dir/SHA256SUMS") files"
else
  record checksums FAIL "a backup file does not match SHA256SUMS"
fi

# ---------------------------------------------------------------- 2. postgres
"${COMPOSE[@]}" exec -T postgres sh -c \
  "dropdb -U \"\$POSTGRES_USER\" --if-exists $drill_db && createdb -U \"\$POSTGRES_USER\" $drill_db"
"${COMPOSE[@]}" exec -T postgres sh -c \
  "pg_restore -U \"\$POSTGRES_USER\" -d $drill_db --no-owner --exit-on-error" <"$dir/postgres.dump"
"${COMPOSE[@]}" exec -T postgres sh -c \
  "psql -U \"\$POSTGRES_USER\" -d $drill_db -At -F \"\$(printf '\t')\"" \
  <"$here/table_fingerprints.sql" >"$work/restored.tsv"
tables=$(wc -l <"$dir/tables.tsv")
rows=$(awk -F'\t' '{s+=$2} END {print s+0}' "$dir/tables.tsv")
if diff -u "$dir/tables.tsv" "$work/restored.tsv" >"$work/tables.diff"; then
  record postgres PASS "$tables tables, $rows rows: counts and content hashes identical"
else
  record postgres FAIL "differs: $(grep -c '^[-+][a-z]' "$work/tables.diff") lines (see diff below)"
  cat "$work/tables.diff"
fi

# ---------------------------------------------------------------- 3. objects
api_image=$("${COMPOSE[@]}" config --images | grep -m1 'researchdex-api')
key=$("${COMPOSE[@]}" exec -T api printenv S3_ACCESS_KEY)
secret=$("${COMPOSE[@]}" exec -T api printenv S3_SECRET_KEY)
bucket=$("${COMPOSE[@]}" exec -T api python -c \
  'from app.core.config import get_settings; print(get_settings().s3_bucket)')
mkdir -p "$work/data"
tar -xzf "$dir/objects.tgz" -C "$work/data"
docker network create --internal "$network" >/dev/null
# Security audit L6: the credentials reach the containers from this script's environment
# (`-e NAME` without a value), never on a command line that `ps` shows.
export AWS_ACCESS_KEY_ID="$key" AWS_SECRET_ACCESS_KEY="$secret" S3_ACCESS_KEY="$key" S3_SECRET_KEY="$secret"
docker run -d --name "$seaweed" --network "$network" -v "$work/data":/data \
  -e AWS_ACCESS_KEY_ID -e AWS_SECRET_ACCESS_KEY \
  chrislusf/seaweedfs:4.52 server -dir=/data -ip.bind=0.0.0.0 -s3 -s3.port=8333 >/dev/null
for _ in $(seq 1 60); do
  docker exec "$seaweed" wget -q -O /dev/null http://127.0.0.1:8333/healthz 2>/dev/null && break
  sleep 1
done
docker run --rm --network "$network" --read-only --tmpfs /tmp --cap-drop ALL \
  -e APP_ENV=local -e S3_ENDPOINT_URL="http://$seaweed:8333" -e S3_BUCKET="$bucket" \
  -e S3_ACCESS_KEY -e S3_SECRET_KEY \
  "$api_image" python -m scripts.list_objects >"$work/objects.tsv"
count=$(wc -l <"$dir/objects.tsv")
bytes=$(awk -F'\t' '{s+=$2} END {print s+0}' "$dir/objects.tsv")
if diff -u "$dir/objects.tsv" "$work/objects.tsv" >"$work/objects.diff"; then
  record objects PASS "$count objects, $bytes bytes: keys, sizes and ETags identical"
else
  record objects FAIL "differs: $(grep -c '^[-+][^-+]' "$work/objects.diff") lines"
  head -20 "$work/objects.diff"
fi

# ---------------------------------------------------------------- 4. worker-state (spend logs)
if [ -f "$dir/worker-state.tgz" ]; then
  if listing=$(tar -tzf "$dir/worker-state.tgz" 2>&1); then
    record worker-state PASS "$(printf '%s\n' "$listing" | grep -c '[^/]$') files readable"
  else
    record worker-state FAIL "the archive does not unpack"
  fi
else
  record worker-state SKIP "not in this backup (dev stack, or taken before the L3 fix)"
fi

# ---------------------------------------------------------------- result
status=PASS
printf '%s\n' "${results[@]}" | grep -q '"FAIL"' && status=FAIL
{
  printf '{"backup": "%s", "drilled_at": "%s", "result": "%s", "checks": [' \
    "$(basename "$dir")" "$(date -u +%FT%TZ)" "$status"
  (IFS=,; printf '%s' "${results[*]}")
  printf ']}\n'
} >"$dir/drill.json"
echo "== restore drill: $status"
[ "$status" = PASS ]
