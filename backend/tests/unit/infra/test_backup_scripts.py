"""infra/backup: cron-safe backups (security audit L3) and no secret on a command line (L6).

The real scripts run with fake ``docker`` and ``curl`` on PATH. The fake ``docker`` refuses to
load compose.prod.yml without RDX_TAG, as Docker Compose does, and records every command line.
"""

from __future__ import annotations

import os
import shutil
import subprocess  # noqa: TID251  (a test running our own backup scripts with fake tools)
from dataclasses import dataclass
from pathlib import Path

import pytest

BASH = shutil.which("bash") or "/bin/bash"
REPO = Path(__file__).resolve().parents[4]
BACKUP = REPO / "infra" / "backup" / "backup.sh"
DRILL = REPO / "infra" / "backup" / "restore_drill.sh"
SECRET = "SUPERSECRET-456"
SAS = "https://acct.blob.core.windows.net/backups?sv=2024&sig=SASSIGNATURE789"

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("python3") is None, reason="needs bash, python3"
)

FAKE_DOCKER = r"""#!/usr/bin/env bash
printf '%s\n' "docker $*" >> "$FAKE_LOG"
a=" $* "
if [[ "$a" == *"compose.prod.yml"* ]] && [ -z "${RDX_TAG:-}" ]; then
  echo "required variable RDX_TAG is missing a value: set RDX_TAG to the image tag" >&2; exit 15
fi
case "$a" in
  *" inspect "*) [ -n "${FAKE_NO_API:-}" ] && exit 1; echo "ghcr.io/x/researchdex-api:feedface" ;;
  *" config --format json "*)
    if [ -n "${FAKE_DEV:-}" ]; then echo '{"name":"rdx","volumes":{"postgres-data":{}}}'
    else echo '{"name":"researchdex","volumes":{"worker-state":{},"seaweedfs-data":{}}}'; fi ;;
  *" config --images "*) echo "ghcr.io/x/researchdex-api:feedface" ;;
  *"printenv POSTGRES_USER"* | *"printenv POSTGRES_DB"*) echo researchdex ;;
  *"printenv S3_ACCESS_KEY"*) echo AKEY-123 ;;
  *"printenv S3_SECRET_KEY"*) echo "__SECRET__" ;;
  *" pg_dump "*) echo PGDUMP ;;
  *"pg_restore "*) cat >/dev/null ;;
  *" psql "*) cat >/dev/null; cat "$FAKE_TABLES" ;;
  *"scripts.list_objects"*)
    if [[ "$a" == *" run "* ]]; then
      echo "list_objects S3_SECRET_KEY=${S3_SECRET_KEY:-}" >> "$FAKE_ENVLOG"
    fi
    cat "$FAKE_OBJECTS" ;;
  *"-c from app.core.config"*) echo bucket ;;
  *" tar -czf - -C /data . "*) tar -czf - -C "$FAKE_DATA" . ;;
  *" run -d "*) echo "seaweed AWS_SECRET_ACCESS_KEY=${AWS_SECRET_ACCESS_KEY:-}" >> "$FAKE_ENVLOG" ;;
esac
exit 0
""".replace("__SECRET__", SECRET)

FAKE_CURL = r"""#!/usr/bin/env bash
printf '%s\n' "curl $*" >> "$FAKE_LOG"
cat >> "$FAKE_CURL_STDIN"
"""


@dataclass(frozen=True)
class Env:
    tmp: Path
    root: Path
    backups: Path
    env: dict[str, str]

    @property
    def log(self) -> str:
        path = self.tmp / "log"
        return path.read_text() if path.exists() else ""

    def run(self, script: Path, *args: str, **extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(  # noqa: S603 - our own script, fake tools only
            [BASH, str(script), *args],
            env={**self.env, **extra},
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )


@pytest.fixture
def fake(tmp_path: Path) -> Env:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "docker").write_text(FAKE_DOCKER)
    (bin_dir / "curl").write_text(FAKE_CURL)
    for f in bin_dir.iterdir():
        f.chmod(0o755)
    root = tmp_path / "opt"
    root.mkdir()
    (root / ".env").write_text("RDX_HOST=x\n")
    data = tmp_path / "data"
    data.mkdir()
    (data / "modal_spend.jsonl").write_text('{"kind": "start"}\n')
    (tmp_path / "tables.tsv").write_text("users\t3\tabc\n")
    (tmp_path / "objects.tsv").write_text("k\t1\te\n")
    backups = tmp_path / "backups"
    # A cron-like environment: PATH and HOME only (no RDX_TAG, no secrets).
    env = {
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "RDX_ROOT": str(root),
        "BACKUP_DIR": str(backups),
        "FAKE_LOG": str(tmp_path / "log"),
        "FAKE_ENVLOG": str(tmp_path / "envlog"),
        "FAKE_CURL_STDIN": str(tmp_path / "curl_stdin"),
        "FAKE_TABLES": str(tmp_path / "tables.tsv"),
        "FAKE_OBJECTS": str(tmp_path / "objects.tsv"),
        "FAKE_DATA": str(data),
    }
    return Env(tmp_path, root, backups, env)


def _only_backup(fake: Env) -> Path:
    (folder,) = fake.backups.iterdir()
    return folder


def test_a_cron_backup_finds_the_tag_itself_and_archives_worker_state(fake: Env) -> None:
    r = fake.run(BACKUP)
    assert r.returncode == 0, r.stdout + r.stderr
    folder = _only_backup(fake)
    assert (folder / "worker-state.tgz").stat().st_size > 0
    assert "worker-state.tgz" in (folder / "SHA256SUMS").read_text()
    assert "offsite" not in r.stdout  # no SAS URL configured


def test_without_a_running_api_the_compose_error_is_shown(fake: Env) -> None:
    r = fake.run(BACKUP, FAKE_NO_API="1")
    assert r.returncode != 0
    assert "RDX_TAG" in r.stderr


def test_the_sas_url_comes_from_the_host_only_file_and_never_reaches_a_command_line(
    fake: Env,
) -> None:
    sas_file = fake.root / "backup.env"
    sas_file.write_text(f'BACKUP_AZURE_SAS_URL="{SAS}"\n')
    sas_file.chmod(0o600)
    r = fake.run(BACKUP)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "offsite: 6 files copied" in r.stdout
    assert "SASSIGNATURE789" not in fake.log  # neither curl's nor docker's argv
    stdin = (fake.tmp / "curl_stdin").read_text()
    assert stdin.count("sig=SASSIGNATURE789") == 6
    assert "/worker-state.tgz?sv=2024" in stdin
    assert "warning" not in r.stderr


def test_a_sas_url_left_in_dot_env_still_works_but_warns(fake: Env) -> None:
    (fake.root / ".env").write_text(f"RDX_HOST=x\nBACKUP_AZURE_SAS_URL={SAS}\n")
    r = fake.run(BACKUP)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "offsite: 6 files copied" in r.stdout
    assert "move it to" in r.stderr


def test_the_dev_stack_has_no_worker_state_volume_and_none_is_created(fake: Env) -> None:
    r = fake.run(BACKUP, FAKE_DEV="1", RDX_COMPOSE="docker compose -f docker-compose.yml")
    assert r.returncode == 0, r.stdout + r.stderr
    folder = _only_backup(fake)
    assert not (folder / "worker-state.tgz").exists()
    assert "worker-state" not in (folder / "SHA256SUMS").read_text()
    assert "worker-state" not in fake.log


def test_the_drill_passes_without_putting_the_s3_secret_on_a_command_line(fake: Env) -> None:
    assert fake.run(BACKUP).returncode == 0
    folder = _only_backup(fake)
    r = fake.run(DRILL, str(folder))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "== restore drill: PASS" in r.stdout
    assert "worker-state PASS  1 files readable" in r.stdout
    assert SECRET not in fake.log  # no docker argv carries it (L6)
    envlog = (fake.tmp / "envlog").read_text()
    assert f"seaweed AWS_SECRET_ACCESS_KEY={SECRET}" in envlog  # the containers still get it
    assert f"list_objects S3_SECRET_KEY={SECRET}" in envlog


def test_the_drill_skips_worker_state_in_an_older_backup(fake: Env) -> None:
    assert fake.run(BACKUP).returncode == 0
    folder = _only_backup(fake)
    (folder / "worker-state.tgz").unlink()
    sums = folder / "SHA256SUMS"
    sums.chmod(0o600)
    sums.write_text("".join(x + "\n" for x in sums.read_text().splitlines() if "worker" not in x))
    r = fake.run(DRILL, str(folder))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "worker-state SKIP" in r.stdout
