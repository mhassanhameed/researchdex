#!/usr/bin/env bash
# Nightly backup (Stage 7, ADR 0015): Postgres dump + object store archive + a manifest the
# restore drill checks against. Runs on the host (cron), never inside a container, so no
# container needs the Docker socket.
#
#   RDX_COMPOSE="docker compose -f /opt/researchdex/compose.prod.yml --env-file /opt/researchdex/.env" \
#   BACKUP_DIR=/var/backups/researchdex  infra/backup/backup.sh
#
# Writes <stamp>/{postgres.dump, tables.tsv, objects.tgz, objects.tsv, worker-state.tgz,
# SHA256SUMS}, keeps 7 days, and copies the folder to Azure Blob Storage when a container SAS URL
# with write permission is configured (never logged, never on a command line).
#
# Security audit L3: cron gives this script no environment, so it finds what it needs itself:
# - RDX_TAG (compose.prod.yml refuses to load without it): from the running API container;
# - the SAS URL: BACKUP_AZURE_SAS_URL in BACKUP_ENV_FILE (/opt/researchdex/backup.env, mode 600,
#   host only: no container ever sees it, security audit L2). A line in .env still works, with a
#   warning, because .env reaches every backend container.
# - worker-state (the spend logs) is archived too.
set -euo pipefail

RDX_ROOT=${RDX_ROOT:-/opt/researchdex}
RDX_COMPOSE=${RDX_COMPOSE:-docker compose -f $RDX_ROOT/compose.prod.yml --env-file $RDX_ROOT/.env}
RDX_PROJECT=${RDX_PROJECT:-researchdex}
BACKUP_DIR=${BACKUP_DIR:-/var/backups/researchdex}
BACKUP_ENV_FILE=${BACKUP_ENV_FILE:-$RDX_ROOT/backup.env}
KEEP_DAYS=${KEEP_DAYS:-7}
read -r -a COMPOSE <<<"$RDX_COMPOSE"
here=$(cd "$(dirname "$0")" && pwd)

# One KEY=value line from a file, without sourcing it (nothing in it is ever executed).
env_value() { # file, key
  [ -r "$1" ] || return 0
  { grep -E "^$2=" "$1" || true; } | tail -1 | cut -d= -f2- | sed -e 's/^["'"'"']//' -e 's/["'"'"']$//' -e 's/\r$//'
}

if [ -z "${RDX_TAG:-}" ]; then
  RDX_TAG=$(docker inspect --format '{{.Config.Image}}' "$RDX_PROJECT-api-1" 2>/dev/null |
    sed 's/.*://') || RDX_TAG=""
  if [ -n "$RDX_TAG" ]; then export RDX_TAG; fi
fi
if [ -z "${BACKUP_AZURE_SAS_URL:-}" ]; then
  BACKUP_AZURE_SAS_URL=$(env_value "$BACKUP_ENV_FILE" BACKUP_AZURE_SAS_URL)
  if [ -z "$BACKUP_AZURE_SAS_URL" ]; then
    BACKUP_AZURE_SAS_URL=$(env_value "$RDX_ROOT/.env" BACKUP_AZURE_SAS_URL)
    if [ -n "$BACKUP_AZURE_SAS_URL" ]; then
      echo "== warning: BACKUP_AZURE_SAS_URL is in .env, which every backend container reads;" \
        "move it to $BACKUP_ENV_FILE (mode 600)" >&2
    fi
  fi
fi

trap 'echo "== backup: ABORTED at line $LINENO (exit $?); RDX_COMPOSE=$RDX_COMPOSE" >&2' ERR
stamp=$(date -u +%Y%m%dT%H%M%SZ)
out="$BACKUP_DIR/$stamp"
mkdir -p "$out"
chmod 700 "$BACKUP_DIR" "$out"

db_user=$("${COMPOSE[@]}" exec -T postgres printenv POSTGRES_USER)
db_name=$("${COMPOSE[@]}" exec -T postgres printenv POSTGRES_DB)

echo "== postgres"
"${COMPOSE[@]}" exec -T postgres pg_dump -U "$db_user" -d "$db_name" -Fc >"$out/postgres.dump"
"${COMPOSE[@]}" exec -T postgres psql -U "$db_user" -d "$db_name" -At -F $'\t' \
  -c "$(cat "$here/table_fingerprints.sql")" >"$out/tables.tsv"

echo "== objects"
# The object listing (key, size, ETag) is what the drill compares the restored store against.
"${COMPOSE[@]}" exec -T api python -m scripts.list_objects >"$out/objects.tsv"
volume=$("${COMPOSE[@]}" config --format json | python3 -c \
  'import json,sys; c=json.load(sys.stdin); print(c["name"] + "_seaweedfs-data")')
# Writes are paused for the copy so the archive is consistent; reads resume right after.
"${COMPOSE[@]}" pause seaweedfs
trap '"${COMPOSE[@]}" unpause seaweedfs >/dev/null 2>&1 || true' EXIT
# Streamed to stdout, so the archive belongs to the host user running this script.
docker run --rm --network none -v "$volume":/data:ro alpine:3.20 \
  tar -czf - -C /data . >"$out/objects.tgz"
"${COMPOSE[@]}" unpause seaweedfs
trap - EXIT

files=(postgres.dump tables.tsv objects.tgz objects.tsv)
# The spend logs (the caps are checked against them; the Postgres ledger stays the record). Only
# a stack that has the volume (production) archives it: the dev stack has none.
state_volume=$("${COMPOSE[@]}" config --format json | python3 -c \
  'import json,sys; c=json.load(sys.stdin); print(c["name"] + "_worker-state" if "worker-state" in (c.get("volumes") or {}) else "")')
if [ -n "$state_volume" ]; then
  echo "== worker-state"
  docker run --rm --network none -v "$state_volume":/data:ro alpine:3.20 \
    tar -czf - -C /data . >"$out/worker-state.tgz"
  files+=(worker-state.tgz)
fi

(cd "$out" && sha256sum "${files[@]}" >SHA256SUMS)
chmod 600 "$out"/*

if [ -n "${BACKUP_AZURE_SAS_URL:-}" ]; then
  echo "== offsite (Azure Blob)"
  base=${BACKUP_AZURE_SAS_URL%%\?*}
  sas=${BACKUP_AZURE_SAS_URL#*\?}
  for f in "$out"/*; do
    # The URL (with its SAS token) goes to curl on stdin, never on its command line (ps).
    printf 'url = "%s"\n' "$base/$stamp/$(basename "$f")?$sas" |
      curl -fsS -K - -X PUT -H "x-ms-blob-type: BlockBlob" -T "$f" >/dev/null
  done
  echo "== offsite: $(find "$out" -maxdepth 1 -type f | wc -l) files copied"
fi

find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -mtime +"$KEEP_DAYS" -exec rm -rf {} +
echo "== backup $stamp done: $(du -sh "$out" | cut -f1)"
