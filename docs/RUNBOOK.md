# Production runbook

How to deploy, roll back, back up, restore and stop spending. Design: `docs/adr/0015`,
`docs/adr/0016` (region), `docs/adr/0020` (Oracle Cloud).

**Production host:** `https://92-6-55-62.sslip.io/` on Oracle Cloud **Frankfurt**
(`eu-frankfurt-1`), SSH alias `researchdex-oci`, user `ubuntu`, since 24 Dec 2026. The VM is a
`VM.Standard.E5.Flex` (x86, 2 OCPU, 12 GB) on the trial credit: **it stops when the trial ends,
about 23 Jan 2027** (ADR 0020). Move to an A1 VM before then. Pick only regions the Anthropic API
supports; the deploy checks this (step `anthropic-region`; ADR 0016 has the Hong Kong incident).

Before that, production ran in Azure Austria East (`researchdex.austriaeast.cloudapp.azure.com`,
alias `researchdex-eu`, user `azureuser`) until the Azure credit ran out.

## One-time VM setup on Oracle Cloud (ADR 0020)

1. **Network and VM** (OCI CLI, signed in with `oci setup bootstrap`): VCN `researchdex-vcn`
   (10.0.0.0/16) with an internet gateway and a default route, public subnet
   `researchdex-subnet` (10.0.0.0/24) with security list `researchdex-sl`, and the instance
   `researchdex`: Ubuntu 24.04, 50 GB boot volume, public IP, the deploy SSH key. Wanted shape:
   `VM.Standard.A1.Flex` 2 OCPU / 12 GB (Always Free; never more on A1). When A1 has no capacity
   in any availability domain: `VM.Standard.E5.Flex` 2 OCPU / 12 GB on the trial credit. Never
   upgrade the account to Pay As You Go.
2. **SSH from your current address only:** `infra/oci/ssh_allow_my_ip.sh` (run it again whenever
   your public IP changes; it rewrites the security list: 80 and 443 open to all, 22 from you).
   Add the host to your SSH config:
   ```
   Host researchdex-oci
       HostName <public IP>
       User ubuntu
       IdentityFile ~/.ssh/<deploy key>
       IdentitiesOnly yes
   ```
3. **Host firewall, Docker, directories, nightly backup cron:**
   `ssh researchdex-oci 'sudo bash -s' < infra/oci/vm_bootstrap.sh` (idempotent; holds no
   secret).
4. **Settings file:** copy `infra/oci/write_env.sh` to `/opt/researchdex/` and run it **on the
   VM**: `bash /opt/researchdex/write_env.sh <ip-with-dashes>.sslip.io [keys file]`. It generates
   the database and storage passwords on the VM, takes the provider key, the Modal token ID and
   secret and a GitHub token limited to `read:packages` (hidden prompts, or a mode-600 keys file
   with `ANTHROPIC_API_KEY=`, `MODAL_TOKEN_ID=`, `MODAL_TOKEN_SECRET=`, `GHCR_TOKEN=` lines; then
   `RDX_ACME_EMAIL=<e-mail>` in the environment), logs Docker in to GHCR and writes
   `/opt/researchdex/.env` (mode 600) without printing anything. It refuses to overwrite an
   existing `.env`. Delete the keys file afterwards.
5. **Deploy** (next section) with `DEPLOY_HOST=researchdex-oci DEPLOY_USER=ubuntu`, then follow
   "After the first deploy" (skip step 3: no offsite copy is configured on Oracle).

Production settings since 24 Dec 2026: `COMPUTE_STUDY_BUDGET_USD=5`, `QUOTA_COMPUTE_USD_PER_DAY=10`,
`COMPUTE_STAGE_CAP_USD=20`, `LLM_SPEND_CAP_USD=5`, `LLM_STAGE_CAP_USD=5`,
`LLM_STUDY_TOKEN_BUDGET=2300000`; Google sign-in off.

## One-time VM setup on Azure (until 24 Dec 2026, Hassan, ~30 minutes)

1. Create the VM (stage-7-plan.md, "What you must do yourself"): Ubuntu 24.04, B2as_v2,
   64 GB Standard SSD, static IP, DNS label, NSG 22 (your IP only), 80 and 443. **Region:
   Austria East** (or another region the Anthropic API serves; never East Asia, ADR 0016).
2. On the VM:
   ```bash
   # Docker from Docker's own apt repository (docker-ce + the compose plugin), not Ubuntu's docker.io:
   sudo apt-get update && sudo apt-get install -y ca-certificates curl
   sudo install -m 0755 -d /etc/apt/keyrings
   sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
   echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] \
     https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" |
     sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
   sudo apt-get update && sudo apt-get install -y docker-ce docker-ce-cli containerd.io \
     docker-buildx-plugin docker-compose-plugin
   sudo usermod -aG docker "$USER"         # log out and back in
   sudo mkdir -p /opt/researchdex /var/backups/researchdex
   sudo chown "$USER" /opt/researchdex /var/backups/researchdex
   ```
3. Create `/opt/researchdex/.env` **yourself** (mode 600). Start from `.env.production.example`
   in the repo; every secret is yours to type, never mine:
   ```bash
   cp .env.production.example /opt/researchdex/.env   # copy the file over first
   chmod 600 /opt/researchdex/.env
   openssl rand -hex 32                               # once each for POSTGRES_PASSWORD and S3_SECRET_KEY
   ```
4. If the GHCR packages are private: `docker login ghcr.io` with a read-only token.
   Set `RDX_ACME_EMAIL` to your Let's Encrypt e-mail (Caddy receives it as `tls <e-mail>`;
   `RDX_TLS`, if set, overrides it). Hex secrets (`openssl rand -hex 32`) are safe everywhere,
   including inside `DATABASE_URL`.
5. Nightly backups, in your crontab on the VM (`crontab -e`). **The VM clock is UTC**, so this runs
   at 02:30 PKT. The VM has no automatic shutdown:
   ```cron
   30 21 * * * /opt/researchdex/backup.sh >> /var/backups/researchdex/backup.log 2>&1
   ```
   `backup.sh` arrives with the first `make deploy` (below), so the first night's backup needs a
   deploy before it.

## Deploy

1. Push to `main`, or build any commit by pushing a tag to it:
   `git tag images-<short sha> <sha> && git push origin images-<short sha>`. ("Run workflow" in
   GitHub Actions appears only once `images.yml` is on the default branch.) Wait for "Release
   images" to go green; its summary shows the image tag (the full commit sha).
2. From your machine: `make deploy tag=<sha> DEPLOY_HOST=researchdex-oci DEPLOY_USER=ubuntu`.
   - It first fetches, with `gh`, the image digests that the green "Release images" run recorded
     for that commit (artifact `image-digests`), and the VM refuses any other image
     (`DEPLOY FAILED at: verify`; security audit L5).
   - A tag built before the digests were recorded (19 Nov, e.g. `157a9e2`) has none: add
     `unverified=1` to deploy it anyway; the output then says the digests were NOT checked.
3. The deploy stops at the first failed step. The last line of a failed deploy is always
   `DEPLOY FAILED at: <step>` (`checks`, `pull`, `verify`, `migrate`, `up`, `smoke` or
   `anthropic-region`); "deployed" is printed only after every smoke check passed.
   - `anthropic-region`: from inside the api container (which holds no provider key) the deploy
     POSTs an empty body to `https://api.anthropic.com/v1/messages` **without any key**. A
     401/400-type answer means reachable. `DEPLOY FAILED at: anthropic-region (403 — region
     blocked)` means Anthropic refuses this VM's region: move the VM (ADR 0016). The real key is
     never sent by this check.
   - The smoke step waits up to 2 minutes for HTTPS. On the very first deploy Caddy has no
     certificate until Let's Encrypt issues one, so a few `waiting for https://…` lines with a TLS
     error are normal; after 2 minutes it fails and names the Caddy log command.

**Once (you): make `images-*` tags immutable** (security audit L5). The repository is private,
so tag rulesets need GitHub Pro (included in the Student Pack). From your machine:

```bash
gh api -X POST repos/mhassanhameed/researchdex/rulesets --input - <<'JSON'
{"name": "images tags are immutable", "target": "tag", "enforcement": "active",
 "conditions": {"ref_name": {"include": ["refs/tags/images-*"], "exclude": []}},
 "rules": [{"type": "update"}, {"type": "deletion"}, {"type": "non_fast_forward"}]}
JSON
```

A 403 that mentions upgrading means the plan does not allow it; the digest check still holds.

## After the first deploy

Run these **on the VM**, in order, after `make deploy` has started the containers and
`https://<RDX_HOST>/` opens with a valid certificate. They work with the scripts that the deploy
of `157a9e2` copied to `/opt/researchdex` (and with later ones).

**0. Every new shell first (copy as one block).** `compose.prod.yml` refuses to load without
`RDX_TAG`, and only `deploy.sh` sets it; these lines take it from the running API container, so
they always match what is deployed:

```bash
cd /opt/researchdex
export RDX_TAG=$(docker inspect --format '{{.Config.Image}}' researchdex-api-1 | sed 's/.*://')
echo "deployed tag: $RDX_TAG"        # must print the 40-character sha, not an empty line
dc() { docker compose -f /opt/researchdex/compose.prod.yml --env-file /opt/researchdex/.env "$@"; }
```

**1. Create an invite code** (single use, valid 7 days; prints only the code):

```bash
dc exec -T api python -m scripts.invite --days 7
```

Open `https://<RDX_HOST>/`, choose **Register**, paste the code and create your account.

**2. Make your account admin** (Ops page, kill switch, no daily quotas). The account must exist
first (step 1). Use the e-mail you registered with:

```bash
dc exec -T api python -m scripts.make_admin you@example.org
# prints: you@example.org: role is now admin       ("no account with that email" → register first)
```

Log out and in again, then check that **Ops** appears in the menu. To undo:
`dc exec -T api python -m scripts.make_admin you@example.org --revoke`.

**3. Put the offsite SAS URL in the host-only file** (needs a tag built on 19 Nov or later; the
scripts of `157a9e2` cannot read it). No container sees this file; `backup.sh` reads it:

```bash
install -m 600 /dev/null /opt/researchdex/backup.env
nano /opt/researchdex/backup.env
# one line, no quotes needed:
# BACKUP_AZURE_SAS_URL=https://<account>.blob.core.windows.net/<container>?<sas token>
grep -n BACKUP_AZURE_SAS_URL /opt/researchdex/.env   # if this prints a line, delete that line from .env
stat -c %a /opt/researchdex/backup.env                # must print 600
```

**4. Run a backup now:**

```bash
/opt/researchdex/backup.sh
# lines: == postgres, == objects, == worker-state, == offsite (Azure Blob),
#        == offsite: 6 files copied, == backup 2026…T…Z done: <size>
ls -l /var/backups/researchdex/
```

No "== offsite" lines means `backup.env` is missing or empty (the backup is then local only).
The crontab line in "One-time VM setup" works as written from this tag on (the scripts find
`RDX_TAG` and `backup.env` themselves). Still on `157a9e2`? Then use this line instead, and the
backup stays local:

```cron
30 21 * * * cd /opt/researchdex && RDX_TAG=$(docker inspect --format '{{.Config.Image}}' researchdex-api-1 | sed 's/.*://') /opt/researchdex/backup.sh >> /var/backups/researchdex/backup.log 2>&1
```

**5. Run the restore drill on the newest backup** (reads the live data only; restores into a
temporary database and object store, then removes them):

```bash
/opt/researchdex/restore_drill.sh "$(ls -d /var/backups/researchdex/2*/ | sort | tail -1)"
# lines: checksums PASS / postgres PASS / objects PASS / worker-state PASS, then: == restore drill: PASS
cat "$(ls -d /var/backups/researchdex/2*/ | sort | tail -1)/drill.json"
```

Send me the drill's output (the PASS/FAIL lines and `drill.json`; neither contains a secret) and
I record it as the DoD evidence. A FAIL prints the differing tables or objects; send those too.

## Upgrading the worker volume (images from December 2026 on)

The worker runs as uid 10001. Before the 30 Nov fix the `worker-state` volume was created
root-owned and the worker failed with `PermissionError` on `modal_spend.jsonl`. New images create
`/var/lib/researchdex` owned by 10001, so **new** volumes are correct. An **existing** volume
keeps its old owner: fix it once on the VM, then restart the worker:

```bash
docker run --rm -v researchdex_worker-state:/v alpine:3.20 chown -R 10001:10001 /v
docker compose -f /opt/researchdex/compose.prod.yml --env-file /opt/researchdex/.env restart worker
```

The worker now checks this at start-up and stops with `the worker (uid 10001) cannot write ...`
naming the path and this command, instead of failing in the middle of a run.

Writable paths: production defaults put every file the app writes under `/var/lib/researchdex`
(`app/core/config.py` `PRODUCTION_PATH_DEFAULTS`: `spend.jsonl`, `modal_spend.jsonl`,
`recordings/llm`, `recordings/coder`). The `LLM_RECORDINGS_DIR`, `LLM_CODER_RECORDINGS_DIR`,
`LLM_SPEND_LOG` and `COMPUTE_SPEND_LOG` lines in the VM's `.env` are now redundant; leaving
them is harmless as long as they point to the same places.

## Google sign-in

Design: `docs/adr/0017-google-sign-in.md`. Off (and the button hidden) until both variables are set.

1. **Where the client lives:** Google Cloud console → APIs & Services → Credentials → the OAuth
   2.0 Client ID "ResearchDex" (type *Web application*). Authorised redirect URIs:
   - `https://92-6-55-62.sslip.io/api/auth/google/callback` (production since 24 Dec 2026; Google
     sign-in is off there until both settings below are set)
   - `http://localhost:5173/api/auth/google/callback` (local, through the Vite proxy)
   No JavaScript origins are needed (no Google script runs in the browser).
2. **Settings** in `/opt/researchdex/.env` (mode 600; you type them, never me):
   `GOOGLE_OAUTH_CLIENT_ID=...`, `GOOGLE_OAUTH_CLIENT_SECRET=...`. Optional
   `GOOGLE_OAUTH_REDIRECT_URI` (default `https://$RDX_HOST/api/auth/google/callback`). Only the
   api container receives the secret. Restart: `docker compose -f /opt/researchdex/compose.prod.yml
   --env-file /opt/researchdex/.env up -d api`.
3. **Publishing status:** while the OAuth consent screen is in *Testing*, only the Google
   accounts listed under *Test users* can sign in (others see Google's "access blocked" page,
   which lands back on our login page as "Google sign-in was cancelled"). Add test users there,
   or publish the app (*In production*) when ready; scopes are only `openid email profile`.
4. **New people still need an invite:** on the register page they enter the code, then
   "Continue with Google". Existing password accounts are linked automatically when the Google
   address is verified and equal to theirs.
5. **Rotating the secret:** create a new secret on the same client in the console, put it in
   `.env`, restart the api (step 2), check a sign-in, then delete the old secret in the console.
6. **Troubleshooting:** the api logs `oidc_refused reason=<state|denied|exchange|token|unverified|
   no_account|invite>` for every refusal (never a code or token). `redirect_uri_mismatch` at
   Google means the URI in step 1 differs from the one the api sends.

## Roll back

- Find the previous tag: `ssh <vm> tail /opt/researchdex/deployed_tags`.
- `make deploy tag=<previous sha>`.
- **If the bad release ran a migration**, the old code may not run on the new schema.
  1. Pause compute (Ops page).
  2. Restore the backup taken before the deploy (below).
  3. Deploy the previous tag.

### Rolling back to a tag built before the repository move (12 Dec 2026)

The repository moved to a new history on 12 Dec 2026. Tags built before that (for example
`f6b2d143f8a662d89fd1472b03da9ca5bcba0bbb` and `33db3338d2cac84fcc1f5155f63c01a7079ecb31`) are
commits of the earlier history: their images are still in GHCR under those tags, and their
Release images runs (with the `image-digests` artifacts that `make deploy` checks) are in the
archived repository `mhassanhameed/researchdex-archive`. `make deploy` reads the deployed
commit's files with `git show <tag>:…` and finds the Release run with `gh` in the clone's own
repository, so run it from a clone of the archive:

```bash
GIT_LFS_SKIP_SMUDGE=1 git clone --branch main git@github.com:mhassanhameed/researchdex-archive.git ~/researchdex-rollback
cd ~/researchdex-rollback
make deploy tag=f6b2d143f8a662d89fd1472b03da9ca5bcba0bbb DEPLOY_HOST=researchdex-oci DEPLOY_USER=ubuntu
```

The digests are checked as usual (the artifacts of run 48913798756 for `f6b2d14` expire on
12 Mar 2027, those of run 47896097585 for `33db333` on 7 Mar 2027). After they expire, the
only path is `unverified=1`, which skips the digest check. The commit map from the earlier
history to the current one is in `docs/history/commit-map.md`.

## Stop spending now

1. **Ops page → Pause compute** (with a reason). No new run is submitted; runs already in flight
   finish.
2. Model calls: set `LLM_MODE=replay` in `/opt/researchdex/.env`, then
   `docker compose -f /opt/researchdex/compose.prod.yml --env-file /opt/researchdex/.env up -d worker`.
3. The last line is outside our code: the Anthropic workspace limit and the Modal spending limit.

## Invites from the Ops page (December 2026)

An admin can make, copy and revoke invite codes on **Ops → Invites** instead of the command in
step 1 above (which still works).

- A code is shown once, when it is made. The list shows only its first four characters, when it
  expires and who made it. **Copy sign-up link** gives `https://<RDX_HOST>/register#invite=<code>`;
  the sign-up page fills the code in and removes it from the address bar.
- **Revoke** ends a code at once (its expiry is set to now; the row stays for the audit log).
- Making and revoking are in the audit log (`auth.invite_created`, `auth.invite_revoked`) and are
  limited to `RATE_INVITE_PER_HOUR` (20) per admin.

## Deleting studies (December 2026)

Owners delete their own studies from the study page (**… → Delete study**) or the list
(**Delete selected**, up to 50 at once).

- **What is removed:** the study and everything that belongs only to it: revisions, plans, runs
  and their files, generated code, results, the report and any share link (which stops working
  at once), questions, estimates and Lab runs. The paper's PDF and its parsed text are removed
  only when no other study uses the same paper. Objects are removed from the store only when no
  remaining row refers to them.
- **What stays:** cost records. Each `model_calls` and `compute_ledger` row keeps its cost and
  its owner (`owner_id`) with `study_id` empty, and `deleted_studies` keeps one line per deleted
  study (id, owner, times; no title or content). Daily limits therefore do not reset when a
  study is deleted. The audit log keeps a `study.deleted` line: who, when, the title and counts.
- **A study that is still working** is stopped first: it disappears from every page at once,
  the worker cancels its runs through the usual cancel path, records their cost, then deletes
  it (normally within a minute; a step that had already started is allowed to finish).
- **Backups still hold deleted data until they rotate.** `backup.sh` keeps 7 days on the VM,
  and the copies in Azure Blob follow that container's own retention. If something must be gone
  everywhere sooner, delete the backups that contain it by hand (on the VM:
  `/var/backups/researchdex/<stamp>/`; in Azure: the blobs with the same stamps) and take a
  fresh backup.
- Package archives made before this release sit under `packages/<digest>.tar.gz` and are not
  removed by a delete (new ones are under `packages/<revision id>/`). They hold generated code
  and metrics, no paper text; remove them by hand if wanted.
- **Do not delete the evaluation studies** (the `s7_*`, `DoD` and real-paper studies).
  `eval/results/stage7/e8_e9.json` cannot be regenerated without them, and the runs behind E3,
  E4 and E8 would be gone. The committed numbers stand either way.
- A run that reused a deleted study's result keeps the source run's id, date and hardware
  (`runs.reuse_origin`, migration 0022) and reads "reused from run …, since deleted".
- If removing files fails, the worker logs `study_delete_objects_left` with the keys that
  stayed; they are unused and can be removed by hand.

## Summaries for studies made before summaries existed

A study created before the December 2026 UI has no "What this paper is about" text. Opening
its **Overview** now asks for the summary automatically (shown as "Writing the summary…"; a
**Write the summary** button appears if asking fails). To write them ahead of time, on the VM
(after the block in step 0 above):

```bash
dc exec -T api python -m scripts.assist_backfill <study id>[,<study id>...]
```

This runs the worker's own code through the configured gateway: it spends real model money in
production, inside the usual spend caps and each study's budget. `--ask-suggested` also asks
each suggested question as the study's owner. Study ids are in the page address
(`/studies/<id>`).

## Old reports and shared copies

- The owner's **Results** page counts distinct settings ("3 our assumption") for every
  revision, old ones included: the count is taken again from the stored runs each time the page
  loads. The stored report is not rewritten.
- A **shared copy** (`/r/<token>`) is frozen: it shows the numbers, verdicts and counts as they
  were when the report was made, so an old shared report can still read "30 our assumption".
  To share the corrected count, the owner revokes the link and creates a new one after the
  study has a new revision; there is no way to rewrite a frozen copy, by design.
- Experiment names ("64 hidden units") are labels read from the plan when a page is served, on
  shared pages too; they are not part of the frozen copy and change no number.

## Backups

- `backup.sh` writes `/var/backups/researchdex/<stamp>/`:
  - `postgres.dump`;
  - `tables.tsv`;
  - `objects.tgz`;
  - `objects.tsv`;
  - `SHA256SUMS`.
  - `worker-state.tgz` (the spend logs; production only);
- On Oracle (since 24 Dec 2026) no `backup.env` exists, so backups stay on the VM only: copy one
  off the VM before any move or before the trial ends.
- It keeps 7 days, and copies each backup to Azure Blob when `BACKUP_AZURE_SAS_URL` is set in
  `/opt/researchdex/backup.env` (mode 600, read by the host script only; the URL goes to curl on
  stdin, never on a command line).
- The object store is paused for the copy (seconds). Reads and writes wait, then continue.

## Restore drill (DoD)

On the VM (it has no repository and no Makefile; `make deploy` copied the scripts to
`/opt/researchdex`):

```bash
ls /var/backups/researchdex/                                  # stamps look like 20261118T213000Z
/opt/researchdex/restore_drill.sh /var/backups/researchdex/<stamp>
```

To take a backup first and drill that one:

```bash
/opt/researchdex/backup.sh && \
  /opt/researchdex/restore_drill.sh "$(ls -d /var/backups/researchdex/2*/ | sort | tail -1)"
```

Locally (your machine, in the repository):

```bash
make restore-drill                                            # backs up the dev stack, then drills it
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

## Offline mode (no VM, no network)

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
3. A fixed banner says "Offline mode: recorded on <date>, <hardware>; nothing runs live".
   Every write is refused, with that reason.
4. `make e2e-demo` runs the journey: Chromium and WebKit at phone size, no API calls.

**No-spend mode on a live deployment:** set `DEMO_MODE=true` in the env file and restart the
api and worker.
- The API refuses every write except log in and log out (HTTP 503 `demo_mode`).
- The gateway never builds a provider client.
- No run is submitted.

CC4 is left out of the default bundle. Its stored report predates the Slice 0 relabel and says
"added by the owner". The clean CC4 re-run replaces it.
