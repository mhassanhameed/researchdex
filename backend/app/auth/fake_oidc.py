"""A fake OpenID provider for the browser journey (ADR 0017). Developer environments only.

`OIDC_FAKE_ENABLED=true` (refused outside local, test and ci by Settings) serves an authorize
endpoint that signs in whoever `login_hint` names, a token endpoint that checks the PKCE verifier,
and a JWKS with a key made at process start. Nothing here is reachable in production.
"""

from __future__ import annotations

import hashlib
import secrets
import time
from dataclasses import dataclass
from typing import Any, Final
from urllib.parse import urlencode

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from app.auth.google import pkce_challenge

FAKE_ISSUER: Final = "https://fake-oidc.researchdex.invalid"
FAKE_CLIENT_ID: Final = "fake-client"
FAKE_CLIENT_SECRET: Final = "fake-secret"  # noqa: S105 - the fake provider's own test value
_KID: Final = "fake-1"


@dataclass(frozen=True)
class _Grant:
    email: str
    nonce: str
    challenge: str
    client_id: str
    redirect_uri: str


class FakeOidc:
    def __init__(self) -> None:
        self._key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self._grants: dict[str, _Grant] = {}

    def jwks(self) -> dict[str, Any]:
        public = jwt.algorithms.RSAAlgorithm.to_jwk(self._key.public_key(), as_dict=True)
        return {"keys": [{**public, "kid": _KID, "alg": "RS256", "use": "sig"}]}

    def authorize(self, params: dict[str, str]) -> str:
        """The redirect back to the client, as a real provider would after consent."""
        redirect = params["redirect_uri"]
        if params.get("login_hint") == "deny":
            return f"{redirect}?{urlencode({'error': 'access_denied', 'state': params['state']})}"
        code = secrets.token_urlsafe(24)
        self._grants[code] = _Grant(
            email=params.get("login_hint") or "fake.user@example.org",
            nonce=params["nonce"],
            challenge=params["code_challenge"],
            client_id=params["client_id"],
            redirect_uri=redirect,
        )
        return f"{redirect}?{urlencode({'code': code, 'state': params['state']})}"

    def token(self, form: dict[str, str]) -> dict[str, str] | None:
        grant = self._grants.pop(form.get("code", ""), None)
        if grant is None or form.get("client_id") != grant.client_id:
            return None
        if pkce_challenge(form.get("code_verifier", "")) != grant.challenge:
            return None
        if form.get("redirect_uri") != grant.redirect_uri:
            return None
        now = int(time.time())
        subject = "fake-" + hashlib.sha256(grant.email.encode()).hexdigest()[:20]
        claims = {
            "iss": FAKE_ISSUER,
            "aud": grant.client_id,
            "sub": subject,
            "email": grant.email,
            "email_verified": not grant.email.startswith("unverified"),
            "nonce": grant.nonce,
            "iat": now,
            "exp": now + 600,
        }
        token = jwt.encode(claims, self._key, algorithm="RS256", headers={"kid": _KID})
        return {"id_token": token, "access_token": "unused", "token_type": "Bearer"}
