"""infra/deploy/deploy.sh: a failed smoke test always ends in "DEPLOY FAILED at: smoke".

The first production deploy (19 Nov 2026) reached the smoke step before Caddy had a Let's Encrypt
certificate, so every HTTPS attempt failed with "tlsv1 alert internal error". These tests run the
real script with fake ``docker``, ``curl`` and ``sleep`` on PATH; nothing touches Docker or the
network.
"""

from __future__ import annotations

import os
import shutil
import subprocess  # noqa: TID251  (a test running our own deploy script with fake tools)
from dataclasses import dataclass
from pathlib import Path

import pytest

BASH = shutil.which("bash") or "/bin/bash"
REPO = Path(__file__).resolve().parents[4]
SCRIPT = REPO / "infra" / "deploy" / "deploy.sh"
TLS_ERROR = "curl: (35) OpenSSL/3.0.13: error:0A000438:SSL routines::tlsv1 alert internal error"

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")

FAKE_CURL = r"""#!/usr/bin/env bash
# Fake curl. The first FAKE_TLS_FAILS calls fail with a TLS alert (no certificate yet); after that
# the edge answers. FAKE_FAIL_URL: calls to URLs ending in it always fail (exit 7).
n=$(cat "$FAKE_STATE" 2>/dev/null || echo 0); echo $((n + 1)) > "$FAKE_STATE"
url=""; w=""
for a in "$@"; do case "$a" in https://*) url=$a ;; '%{http_code}') w=1 ;; esac; done
echo "curl $url" >> "$FAKE_LOG"
if [ "$n" -lt "${FAKE_TLS_FAILS:-0}" ]; then
  [ -n "$w" ] && printf 000
  echo "__TLS_ERROR__" >&2; exit 35
fi
if [ -n "${FAKE_FAIL_URL:-}" ] && [[ "$url" == *"$FAKE_FAIL_URL" ]]; then
  [ -n "$w" ] && printf 000
  echo "curl: (7) Failed to connect" >&2; exit 7
fi
case "$url" in
  */health/ready) echo '{"status":"ready"}' ;;
  */metrics) [ -n "$w" ] && printf '%s' "${FAKE_METRICS:-404}" ;;
  *) echo "${FAKE_PAGE:-<html><div id=\"root\"></div></html>}" ;;
esac
""".replace("__TLS_ERROR__", TLS_ERROR)


API_DIGEST = "sha256:" + "a" * 64
WEB_DIGEST = "sha256:" + "b" * 64
# Fake docker: compose answers `config --images`; `image inspect` reports FAKE_<API|WEB>_GOT
# (default: the expected digests) as the pulled image's RepoDigests.
DOCKER = r"""#!/usr/bin/env bash
echo "docker $*" >> "$FAKE_LOG"
a=" $* "
case "$a" in
  *" config --images "*)
    printf 'pgvector/pgvector:0.8.0-pg16\nghcr.io/x/researchdex-api:abc123\n'
    printf 'ghcr.io/x/researchdex-web:abc123\n' ;;
  *" image inspect "*researchdex-api*) echo "ghcr.io/x/researchdex-api@${FAKE_API_GOT}" ;;
  *" image inspect "*researchdex-web*) echo "ghcr.io/x/researchdex-web@${FAKE_WEB_GOT}" ;;
  *" exec -T api python -m scripts.anthropic_reachability "*)
    echo "anthropic api: ${FAKE_ANTHROPIC_DETAIL:-HTTP 401 (expected without a key)}"
    exit "${FAKE_ANTHROPIC_EXIT:-0}" ;;
esac
exit 0
"""


@dataclass(frozen=True)
class Result:
    code: int
    out: str
    root: Path
    curl_calls: int

    @property
    def last_line(self) -> str:
        return self.out.rstrip("\n").splitlines()[-1]


def _run(
    tmp_path: Path,
    docker: str = DOCKER,
    **env: str,
) -> Result:
    bin_dir = tmp_path / "bin"
    root = tmp_path / "root"
    bin_dir.mkdir()
    root.mkdir()
    (bin_dir / "docker").write_text(docker)
    (bin_dir / "sleep").write_text("#!/usr/bin/env bash\nexit 0\n")
    (bin_dir / "curl").write_text(FAKE_CURL)
    for f in bin_dir.iterdir():
        f.chmod(0o755)
    (root / ".env").write_text(env.pop("ENV_TEXT", "RDX_HOST=rdx.example.test\n"))
    (root / ".env").chmod(0o600)
    shutil.copy(REPO / "infra" / "compose.prod.yml", root / "compose.prod.yml")
    state = tmp_path / "state"
    full_env = {
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "RDX_ROOT": str(root),
        "RDX_TAG": "abc123",
        "FAKE_STATE": str(state),
        "FAKE_LOG": str(tmp_path / "log"),
        "RDX_API_DIGEST": API_DIGEST,
        "RDX_WEB_DIGEST": WEB_DIGEST,
        "FAKE_API_GOT": API_DIGEST,
        "FAKE_WEB_GOT": WEB_DIGEST,
        **env,
    }
    proc = subprocess.run(  # noqa: S603 - our own script, fake tools only
        [BASH, str(SCRIPT)],
        env=full_env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    calls = int(state.read_text()) if state.exists() else 0
    return Result(proc.returncode, proc.stdout + proc.stderr, root, calls)


def test_a_certificate_that_never_arrives_ends_in_deploy_failed_at_smoke(tmp_path: Path) -> None:
    r = _run(tmp_path, FAKE_TLS_FAILS="100000")
    assert r.code != 0
    assert r.last_line == "DEPLOY FAILED at: smoke"
    assert "== deployed" not in r.out
    assert "This is a TLS failure" in r.out
    assert "tlsv1 alert internal error" in r.out
    assert not (r.root / "deployed_tags").exists()


def test_the_smoke_waits_two_minutes_by_default(tmp_path: Path) -> None:
    # 120 s at the default 5 s interval: 24 attempts before giving up (sleep is faked).
    r = _run(tmp_path, FAKE_TLS_FAILS="100000")
    assert r.curl_calls == 24
    assert "attempt 24/24" in r.out


def test_a_certificate_issued_during_the_wait_deploys(tmp_path: Path) -> None:
    r = _run(tmp_path, FAKE_TLS_FAILS="20")
    assert r.code == 0, r.out
    assert r.last_line == "== deployed abc123"
    assert "DEPLOY FAILED" not in r.out
    assert "abc123" in (r.root / "deployed_tags").read_text()


def test_a_later_curl_error_is_never_a_silent_exit(tmp_path: Path) -> None:
    # Before the fix, a curl error inside `code=$(curl ...)` let `set -e` end the script with no
    # verdict line at all.
    r = _run(tmp_path, FAKE_FAIL_URL="/metrics")
    assert r.code != 0
    assert r.last_line == "DEPLOY FAILED at: smoke"


@pytest.mark.parametrize(
    ("env", "reason"),
    [
        ({"FAKE_METRICS": "200"}, "/metrics answered HTTP 200"),
        ({"FAKE_PAGE": "<html>nginx</html>"}, "the app page has no"),
        ({"FAKE_FAIL_URL": "rdx.example.test/"}, "the app page:"),
        ({"ENV_TEXT": "RDX_ACME_EMAIL=x@example.org\n"}, "RDX_HOST is not set"),
    ],
)
def test_every_smoke_failure_ends_in_deploy_failed_at_smoke(
    tmp_path: Path, env: dict[str, str], reason: str
) -> None:
    r = _run(tmp_path, **env)
    assert r.code != 0
    assert reason in r.out
    assert r.last_line == "DEPLOY FAILED at: smoke"
    assert "deployed abc123" not in r.out


def test_a_quoted_host_with_a_carriage_return_is_cleaned(tmp_path: Path) -> None:
    r = _run(tmp_path, ENV_TEXT='RDX_HOST="rdx.example.test"\r\n')
    assert r.code == 0, r.out
    assert "curl https://rdx.example.test/health/ready" in (tmp_path / "log").read_text()


@pytest.mark.parametrize(("verb", "step"), [("pull", "pull"), ("run", "migrate"), ("up", "up")])
def test_a_failed_step_before_smoke_is_named(tmp_path: Path, verb: str, step: str) -> None:
    docker = f'#!/usr/bin/env bash\ncase " $* " in *" {verb} "*) exit 1 ;; esac\nexit 0\n'
    r = _run(
        tmp_path, docker=docker, RDX_API_DIGEST="", RDX_WEB_DIGEST="", RDX_ALLOW_UNVERIFIED="1"
    )
    assert r.code != 0
    assert r.last_line == f"DEPLOY FAILED at: {step}"
    assert r.curl_calls == 0


# ---------------------------------------------------------------- L5: image digests
def test_matching_digests_deploy(tmp_path: Path) -> None:
    r = _run(tmp_path)
    assert r.code == 0, r.out
    assert f"researchdex-api {API_DIGEST}" in r.out
    assert f"researchdex-web {WEB_DIGEST}" in r.out


@pytest.mark.parametrize("which", ["FAKE_API_GOT", "FAKE_WEB_GOT"])
def test_a_re_pushed_image_is_refused_before_migrating(tmp_path: Path, which: str) -> None:
    r = _run(tmp_path, **{which: "sha256:" + "c" * 64})
    assert r.code != 0
    assert r.last_line == "DEPLOY FAILED at: verify"
    assert "but the Release images run recorded" in r.out
    assert " run --rm migrate" not in (tmp_path / "log").read_text()


def test_no_digests_is_refused_unless_explicitly_unverified(tmp_path: Path) -> None:
    r = _run(tmp_path, RDX_API_DIGEST="", RDX_WEB_DIGEST="")
    assert r.code != 0
    assert r.last_line == "DEPLOY FAILED at: verify"
    assert "no expected image digests" in r.out


def test_an_explicitly_unverified_deploy_warns(tmp_path: Path) -> None:
    r = _run(tmp_path, RDX_API_DIGEST="", RDX_WEB_DIGEST="", RDX_ALLOW_UNVERIFIED="1")
    assert r.code == 0, r.out
    assert "WARNING: image digests NOT checked" in r.out


@pytest.mark.parametrize("bad", ["sha256:short", "latest", "sha256:" + "A" * 64])
def test_a_malformed_expected_digest_is_refused(tmp_path: Path, bad: str) -> None:
    r = _run(tmp_path, RDX_API_DIGEST=bad)
    assert r.last_line == "DEPLOY FAILED at: verify"
    assert "malformed expected digest" in r.out


def test_only_one_digest_given_is_refused(tmp_path: Path) -> None:
    r = _run(tmp_path, RDX_WEB_DIGEST="")
    assert r.last_line == "DEPLOY FAILED at: verify"


# ---- anthropic-region (30 Nov 2026: Azure East Asia got 403 "Request not allowed")


def test_a_reachable_provider_deploys(tmp_path: Path) -> None:
    r = _run(tmp_path)
    assert r.code == 0, r.out
    assert "== anthropic-region" in r.out
    assert "HTTP 401 (expected without a key)" in r.out
    assert r.last_line.startswith("== deployed")


def test_a_region_block_fails_the_deploy_by_name(tmp_path: Path) -> None:
    r = _run(
        tmp_path,
        FAKE_ANTHROPIC_EXIT="3",
        FAKE_ANTHROPIC_DETAIL='HTTP 403 {"type":"forbidden","message":"Request not allowed"}',
    )
    assert r.code != 0
    assert r.last_line == "DEPLOY FAILED at: anthropic-region (403 — region blocked)"
    assert not (r.root / "deployed_tags").exists()


def test_no_answer_from_the_provider_fails_the_deploy(tmp_path: Path) -> None:
    r = _run(tmp_path, FAKE_ANTHROPIC_EXIT="4", FAKE_ANTHROPIC_DETAIL="no answer: timed out")
    assert r.code != 0
    assert r.last_line == "DEPLOY FAILED at: anthropic-region"
    assert "no answer: timed out" in r.out
