#!/usr/bin/env bash
# Nightly backup (Stage 7, ADR 0015): Postgres dump + object store archive + a manifest the
# restore drill checks against. Runs on the host (cron), never inside a container, so no
# container needs the Docker socket.
#
#   RDX_COMPOSE="docker compose -f /opt/researchdex/compose.prod.yml --env-file /opt/researchdex/.env" \
#   BACKUP_DIR=/var/backups/researchdex  infra/backup/backup.sh
#
# Writes <stamp>/{postgres.dump, tables.tsv, objects.tgz, objects.tsv, SHA256SUMS}, keeps 7 days,
# and copies the folder to Azure Blob Storage when BACKUP_AZURE_SAS_URL is set (a container SAS
# URL with write permission, typed by the owner into the env file; never logged).
set -euo pipefail

RDX_COMPOSE=${RDX_COMPOSE:-docker compose -f /opt/researchdex/compose.prod.yml --env-file /opt/researchdex/.env}
BACKUP_DIR=${BACKUP_DIR:-/var/backups/researchdex}
KEEP_DAYS=${KEEP_DAYS:-7}
read -r -a COMPOSE <<<"$RDX_COMPOSE"
here=$(cd "$(dirname "$0")" && pwd)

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

(cd "$out" && sha256sum postgres.dump tables.tsv objects.tgz objects.tsv >SHA256SUMS)
chmod 600 "$out"/*

if [ -n "${BACKUP_AZURE_SAS_URL:-}" ]; then
  echo "== offsite (Azure Blob)"
  base=${BACKUP_AZURE_SAS_URL%%\?*}
  sas=${BACKUP_AZURE_SAS_URL#*\?}
  for f in "$out"/*; do
    curl -fsS -X PUT -H "x-ms-blob-type: BlockBlob" -T "$f" \
      "$base/$stamp/$(basename "$f")?$sas" >/dev/null
  done
fi

find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -mtime +"$KEEP_DAYS" -exec rm -rf {} +
echo "== backup $stamp done: $(du -sh "$out" | cut -f1)"
