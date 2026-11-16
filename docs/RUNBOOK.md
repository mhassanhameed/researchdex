# Production runbook

How to deploy, roll back, back up, restore and stop spending. Design: `docs/adr/0015`.

## One-time VM setup (Hassan, ~30 minutes)

1. Create the VM (stage-7-plan.md, "What you must do yourself"): Ubuntu 24.04, B2as_v2,
   64 GB Standard SSD, static IP, DNS label, NSG 22 (your IP only), 80 and 443.
2. On the VM:
   ```bash
   sudo apt-get update && sudo apt-get install -y docker.io docker-compose-v2 curl
   sudo usermod -aG docker "$USER"         # log out and back in
   sudo mkdir -p /opt/researchdex /var/backups/researchdex
   sudo chown "$USER" /opt/researchdex /var/backups/researchdex
   ```
3. Create `/opt/researchdex/.env` **yourself** (mode 600). Start from `.env.production.example`
   in the repo; every secret is yours to type, never mine:
   ```bash
   cp .env.production.example /opt/researchdex/.env   # copy the file over first
   chmod 600 /opt/researchdex/.env
   openssl rand -base64 32                            # once each for POSTGRES_PASSWORD and S3_SECRET_KEY
   ```
4. If the GHCR packages are private: `docker login ghcr.io` with a read-only token.
5. Nightly backups, in your crontab on the VM:
   ```cron
   15 3 * * * /opt/researchdex/backup.sh >> /var/backups/researchdex/backup.log 2>&1
   ```

## Deploy

1. Push to `main` (or run "Release images" by hand in GitHub Actions for a branch). Wait for it
   to go green; its summary shows the tag (the commit sha).
2. From your machine: `make deploy tag=<sha> DEPLOY_HOST=<vm> DEPLOY_USER=<user>`.
3. The deploy stops at the first failed step and prints `DEPLOY FAILED at: <step>`.

## Roll back

- Find the previous tag: `ssh <vm> tail /opt/researchdex/deployed_tags`.
- `make deploy tag=<previous sha>`.
- **If the bad release ran a migration**, the old code may not run on the new schema.
  1. Pause compute (Ops page).
  2. Restore the backup taken before the deploy (below).
  3. Deploy the previous tag.

## Stop spending now

1. **Ops page → Pause compute** (with a reason). No new run is submitted; runs already in flight
   finish.
2. Model calls: set `LLM_MODE=replay` in `/opt/researchdex/.env`, then
   `docker compose -f /opt/researchdex/compose.prod.yml --env-file /opt/researchdex/.env up -d worker`.
3. The last line is outside our code: the Anthropic workspace limit and the Modal spending limit.

## Backups

- `backup.sh` writes `/var/backups/researchdex/<stamp>/`:
  - `postgres.dump`;
  - `tables.tsv`;
  - `objects.tgz`;
  - `objects.tsv`;
  - `SHA256SUMS`.
- It keeps 7 days, and copies each backup to Azure Blob when `BACKUP_AZURE_SAS_URL` is set.
- The object store is paused for the copy (seconds). Reads and writes wait, then continue.

## Restore drill (DoD)

```bash
make restore-drill dir=/var/backups/researchdex/<stamp>     # on the VM
make restore-drill                                          # locally: backs up the dev stack, then drills it
```

It restores into a new database and a temporary object store, then compares every table (row
count and content hash) and every object (key, size, ETag). It prints PASS or FAIL per check,
writes `drill.json` next to the backup, and removes what it created. The live data is only read.

## Real restore (after a loss)

1. Pause compute.
2. Stop the API and worker:
   `docker compose -f /opt/researchdex/compose.prod.yml --env-file /opt/researchdex/.env stop api worker`.
3. Postgres: `pg_restore --clean --if-exists -U researchdex -d researchdex < postgres.dump`,
   via `docker compose exec -T postgres`.
4. Objects: stop seaweedfs, then untar `objects.tgz` into its volume. Start it again.
5. Start the API and worker. Check the Ops page and one Study's report.

## Offline demo (no VM, no network)

The fallback for the demo (blueprint §23, Stage 7 Slice 4).

1. `make demo-export` writes the default Studies (CC1, CC3, CC5-structural, CC7) to
   `frontend/public/demo/` from the local database. The bundle is not committed: it holds
   real papers.
   - Use `nopdf=1` for a copy hosted in public.
   - The export refuses to write anything if a file holds a session token, an S3 credential,
     a presigned URL, a provider key or an owner's e-mail address.
2. `make demo-preview` builds and serves it on port 4173.
   - Phones on the same Wi-Fi open `http://<laptop IP>:4173`.
   - Add `?speed=` to a Study's URL to change the replay speed. The default replays CC1's
     27 minutes in about 54 s.
3. A fixed banner says "Offline demo: recorded on <date>, <hardware>; nothing runs live".
   Every write is refused, with that reason.
4. `make e2e-demo` runs the journey: Chromium and WebKit at phone size, no API calls.

**No-spend mode on a live deployment:** set `DEMO_MODE=true` in the env file and restart the
api and worker.
- The API refuses every write except log in and log out (HTTP 503 `demo_mode`).
- The gateway never builds a provider client.
- No run is submitted.

CC4 is left out of the default bundle. Its stored report predates the Slice 0 relabel and says
"added by the owner". The clean CC4 re-run replaces it.
