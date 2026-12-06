"""Deploy smoke check: can this host reach the Anthropic API from its region?

Usage (deploy.sh runs it inside the api container): python -m scripts.anthropic_reachability

The 30 Nov 2026 incident: from Azure East Asia (Hong Kong) every API request was refused with
HTTP 403 {"type":"forbidden","message":"Request not allowed"}, so production moved to Austria
East. This probe sends an EMPTY request with NO credentials (it never reads a key, and the api
container has none). Any authentication/validation answer (401, 400, ...) proves the API is
reachable from here; only a 403 means the region is blocked.

Exit status: 0 reachable, 3 region blocked (HTTP 403), 4 no answer (network/DNS/TLS).
"""

from __future__ import annotations

import sys
import urllib.error
import urllib.request
from typing import Final

URL: Final = "https://api.anthropic.com/v1/messages"
REACHABLE: Final = 0
BLOCKED: Final = 3
NO_ANSWER: Final = 4


def build_request() -> urllib.request.Request:
    """An empty JSON body and no `x-api-key`: nothing secret ever leaves the host."""
    return urllib.request.Request(
        URL,
        data=b"{}",
        method="POST",
        headers={"content-type": "application/json", "anthropic-version": "2023-06-01"},
    )


def probe(timeout: float = 10.0) -> tuple[int, str]:
    try:
        with urllib.request.urlopen(build_request(), timeout=timeout) as resp:  # noqa: S310
            return REACHABLE, f"HTTP {resp.status}"
    except urllib.error.HTTPError as err:
        body = err.read(300).decode("utf-8", "replace")
        if err.code == 403:
            return BLOCKED, f"HTTP 403 {body}"
        return REACHABLE, f"HTTP {err.code} (expected without a key)"
    except (urllib.error.URLError, OSError) as err:
        return NO_ANSWER, f"no answer: {err}"


def main() -> None:
    status, detail = probe()
    sys.stdout.write(f"anthropic api: {detail}\n")
    sys.exit(status)


if __name__ == "__main__":
    main()
