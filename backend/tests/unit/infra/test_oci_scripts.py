"""infra/oci: the VM's .env writer and the SSH allow-list updater.

``write_env.sh`` builds the production settings file on the VM from a keys file; it must write
every setting, generate the data passwords, keep the file mode 600, never print a secret and
never overwrite an existing file (the database keeps its first password). ``ssh_allow_my_ip.sh``
replaces the security list's ingress rules: 80 and 443 from anywhere, 22 from one address only.
The scripts run with fake ``docker``, ``oci`` and ``curl`` on PATH; nothing leaves the machine.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess  # noqa: TID251  (a test running our own scripts with fake tools)
from pathlib import Path

import pytest

BASH = shutil.which("bash") or "/bin/bash"
REPO = Path(__file__).resolve().parents[4]
WRITE_ENV = REPO / "infra" / "oci" / "write_env.sh"
ALLOW_IP = REPO / "infra" / "oci" / "ssh_allow_my_ip.sh"

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")

FAKE_SECRETS = {
    "ANTHROPIC_API_KEY": "fake-provider-key-1",
    "MODAL_TOKEN_ID": "fake-modal-id-2",
    "MODAL_TOKEN_SECRET": "fake-modal-secret-3",
    "GHCR_TOKEN": "fake-ghcr-token-4",
}

FAKE_DOCKER = """#!/usr/bin/env bash
# Records the arguments and the password read from stdin of `docker login`.
echo "docker $*" >> "$FAKE_LOG"
case " $* " in *" login "*) cat > "$FAKE_LOG.stdin" ;; esac
"""


def _tool(bin_dir: Path, name: str, body: str) -> None:
    path = bin_dir / name
    path.write_text(body)
    path.chmod(0o755)


def _write_env(
    tmp_path: Path, keys: dict[str, str] | None = None, *, keys_mode: int = 0o600
) -> tuple[subprocess.CompletedProcess[str], Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    _tool(bin_dir, "docker", FAKE_DOCKER)
    keys_file = tmp_path / "keys"
    lines = [f"{k}={v}" for k, v in (FAKE_SECRETS if keys is None else keys).items()]
    keys_file.write_text("\n".join(lines) + "\n")
    keys_file.chmod(keys_mode)
    env_file = tmp_path / "out" / "settings"
    env_file.parent.mkdir(exist_ok=True)
    proc = subprocess.run(  # noqa: S603 - our own script, fake tools only
        [BASH, str(WRITE_ENV), "203-0-113-7.sslip.io", str(keys_file)],
        env={
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "RDX_ENV_PATH": str(env_file),
            "RDX_ACME_EMAIL": "ops@example.org",
            "FAKE_LOG": str(tmp_path / "docker.log"),
        },
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        check=False,
    )
    return proc, env_file


def _settings(path: Path) -> dict[str, str]:
    pairs = (line.split("=", 1) for line in path.read_text().splitlines() if "=" in line)
    return {k: v for k, v in pairs if not k.startswith("#")}


def test_write_env_writes_every_setting_with_mode_600(tmp_path: Path) -> None:
    proc, env_file = _write_env(tmp_path)

    assert proc.returncode == 0, proc.stderr
    assert oct(env_file.stat().st_mode & 0o777) == "0o600"
    s = _settings(env_file)
    for name in ("ANTHROPIC_API_KEY", "MODAL_TOKEN_ID", "MODAL_TOKEN_SECRET"):
        assert s[name] == FAKE_SECRETS[name]
    assert "GHCR_TOKEN" not in s  # the pull token goes to docker login only
    assert s["RDX_HOST"] == "203-0-113-7.sslip.io"
    assert s["RDX_ACME_EMAIL"] == "ops@example.org"
    for name in ("POSTGRES_PASSWORD", "S3_SECRET_KEY"):
        assert re.fullmatch(r"[0-9a-f]{64}", s[name])
    assert s["POSTGRES_PASSWORD"] != s["S3_SECRET_KEY"]
    assert s["GOOGLE_OAUTH_CLIENT_ID"] == s["GOOGLE_OAUTH_CLIENT_SECRET"] == ""
    assert (tmp_path / "docker.log.stdin").read_text() == FAKE_SECRETS["GHCR_TOKEN"]


def test_write_env_never_prints_a_secret(tmp_path: Path) -> None:
    proc, env_file = _write_env(tmp_path)

    output = proc.stdout + proc.stderr
    generated = [_settings(env_file)[n] for n in ("POSTGRES_PASSWORD", "S3_SECRET_KEY")]
    for secret in [*FAKE_SECRETS.values(), *generated]:
        assert secret not in output
    # The pull token reaches docker on stdin, never as an argument (visible in `ps`).
    assert FAKE_SECRETS["GHCR_TOKEN"] not in (tmp_path / "docker.log").read_text()


def test_write_env_never_overwrites_an_existing_file(tmp_path: Path) -> None:
    first, env_file = _write_env(tmp_path)
    assert first.returncode == 0
    before = env_file.read_text()

    again, _ = _write_env(tmp_path)

    assert again.returncode != 0
    assert "exists" in again.stderr
    assert env_file.read_text() == before


@pytest.mark.parametrize("missing", sorted(FAKE_SECRETS))
def test_write_env_stops_when_a_key_is_missing(tmp_path: Path, missing: str) -> None:
    keys = {k: v for k, v in FAKE_SECRETS.items() if k != missing}

    proc, env_file = _write_env(tmp_path, keys)

    assert proc.returncode != 0
    assert f"{missing} is missing" in proc.stderr
    assert not env_file.exists()


def test_write_env_refuses_a_readable_keys_file(tmp_path: Path) -> None:
    proc, env_file = _write_env(tmp_path, keys_mode=0o644)

    assert proc.returncode != 0
    assert "mode 600" in proc.stderr
    assert not env_file.exists()


FAKE_OCI = """#!/usr/bin/env bash
echo "$*" >> "$FAKE_LOG"
case "$*" in
  "network security-list list "*) echo "ocid1.securitylist.test" ;;
  "network security-list update "*)
    while [ $# -gt 0 ]; do
      [ "$1" = "--ingress-security-rules" ] && printf '%s' "$2" > "$FAKE_RULES"; shift
    done ;;
esac
"""


def test_ssh_allow_my_ip_opens_22_to_one_address_and_web_to_all(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _tool(bin_dir, "oci", FAKE_OCI)
    _tool(bin_dir, "curl", "#!/usr/bin/env bash\necho 198.51.100.23\n")
    rules_file = tmp_path / "rules.json"

    proc = subprocess.run(  # noqa: S603 - our own script, fake tools only
        [BASH, str(ALLOW_IP)],
        env={
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "OCI_COMPARTMENT_ID": "ocid1.compartment.test",
            "FAKE_LOG": str(tmp_path / "oci.log"),
            "FAKE_RULES": str(rules_file),
        },
        capture_output=True,
        text=True,
        check=False,
    )

    assert proc.returncode == 0, proc.stderr
    rules = json.loads(rules_file.read_text())
    tcp = {
        r["tcpOptions"]["destinationPortRange"]["min"]: r["source"]
        for r in rules
        if r["protocol"] == "6"
    }
    assert tcp == {80: "0.0.0.0/0", 443: "0.0.0.0/0", 22: "198.51.100.23/32"}
    assert "--force" in (tmp_path / "oci.log").read_text()


def test_ssh_allow_my_ip_refuses_an_answer_that_is_not_an_address(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _tool(bin_dir, "oci", FAKE_OCI)
    _tool(bin_dir, "curl", "#!/usr/bin/env bash\necho '<html>captive portal</html>'\n")

    proc = subprocess.run(  # noqa: S603 - our own script, fake tools only
        [BASH, str(ALLOW_IP)],
        env={
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "OCI_COMPARTMENT_ID": "ocid1.compartment.test",
            "FAKE_LOG": str(tmp_path / "oci.log"),
            "FAKE_RULES": str(tmp_path / "rules.json"),
        },
        capture_output=True,
        text=True,
        check=False,
    )

    assert proc.returncode != 0
    assert not (tmp_path / "rules.json").exists()
