"""OpenID Connect Authorization Code flow with per-tenant providers.

This module is intentionally small: it speaks the minimum slice of OIDC
needed to authenticate enterprise tenants (discovery, JWKS, code exchange,
ID-token verification, role mapping). We deliberately avoid pulling in
``authlib`` to keep the dependency tree light and so the security-review
surface stays inside this repo.

The flow:

1. ``GET /auth/oidc/{org}/login`` -> 302 to the tenant IdP's authorize URL.
2. IdP -> ``GET /auth/oidc/{org}/callback?code=...&state=...``.
3. ``OidcFlow.handle_callback`` swaps the code for tokens, verifies the
   ID token signature + issuer + audience, applies role mapping, and
   inserts an :class:`OidcSession` row.
4. We set ``wf_session=<id>`` as an ``HttpOnly Secure SameSite=Lax`` cookie
   and redirect to ``/``.

Verification uses RS256 / ES256 by default. ``HS256`` is intentionally
rejected because the shared secret would never be available to the API.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import secrets
import time
from dataclasses import dataclass, field
from threading import Lock
from typing import Any
from urllib.parse import urlencode

import httpx

logger = logging.getLogger(__name__)

_ALLOWED_ALGS = frozenset({"RS256", "RS384", "RS512", "ES256", "ES384", "ES512"})


class OidcError(RuntimeError):
    """Any failure in the OIDC flow surfaces as this exception.

    Callers should map this to ``401 Unauthorized`` and log the message
    server-side; do not echo the message to the end user verbatim.
    """


@dataclass(frozen=True)
class OidcProviderConfig:
    """Normalized view over the ``oidc_providers`` row used by the flow."""

    organization_id: str
    issuer: str
    client_id: str
    client_secret: str
    audience: str | None
    scopes: str
    email_claim: str
    role_claim: str | None
    role_mapping: dict[str, str]
    default_role: str | None
    jit_provision: bool


@dataclass
class OidcDiscoveryDocument:
    authorization_endpoint: str
    token_endpoint: str
    jwks_uri: str
    issuer: str
    expires_at: float = 0.0
    jwks: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class TokenSet:
    id_token: str
    access_token: str | None
    refresh_token: str | None
    claims: dict[str, Any]


def _b64url_decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def map_oidc_claims_to_role(
    claims: dict[str, Any],
    *,
    role_claim: str | None,
    mapping: dict[str, str],
    default_role: str | None,
) -> str:
    """Translate an IdP claim value into a platform role.

    Deny-by-default: if neither the mapping nor ``default_role`` produce a
    value, raise :class:`OidcError` so the caller refuses the login.
    """

    if role_claim and role_claim in claims:
        raw = claims[role_claim]
        values: list[str] = (
            [str(item) for item in raw] if isinstance(raw, (list, tuple)) else [str(raw)]
        )
        for value in values:
            if value in mapping:
                return mapping[value]
    if default_role:
        return default_role
    raise OidcError(
        f"No role mapping matched (claim={role_claim!r}); login rejected"
    )


class OidcFlow:
    """In-process OIDC flow runner.

    A single instance is shared across requests; it owns:
    - the discovery doc cache (issuer -> doc)
    - the in-flight state ledger (state -> (org_id, expires_at))

    Both caches are guarded by a lock because FastAPI dispatches in a
    thread pool by default.
    """

    def __init__(
        self,
        *,
        callback_base_url: str,
        session_lifetime_seconds: int,
        state_lifetime_seconds: int,
        discovery_cache_seconds: int,
        http: httpx.Client | None = None,
    ) -> None:
        self._callback_base_url = callback_base_url.rstrip("/")
        self._session_lifetime = session_lifetime_seconds
        self._state_lifetime = state_lifetime_seconds
        self._discovery_cache_seconds = discovery_cache_seconds
        self._http = http or httpx.Client(timeout=10.0)
        self._discovery_cache: dict[str, OidcDiscoveryDocument] = {}
        self._state_ledger: dict[str, tuple[str, float, str]] = {}
        self._lock = Lock()

    # ------------------------------------------------------------------
    # Discovery + JWKS
    # ------------------------------------------------------------------

    def get_discovery(self, issuer: str) -> OidcDiscoveryDocument:
        normalized = issuer.rstrip("/")
        now = time.time()
        with self._lock:
            cached = self._discovery_cache.get(normalized)
            if cached and cached.expires_at > now:
                return cached
        url = f"{normalized}/.well-known/openid-configuration"
        try:
            response = self._http.get(url)
            response.raise_for_status()
            doc_data = response.json()
        except Exception as exc:  # pragma: no cover - exercised in tests via stub
            raise OidcError(f"OIDC discovery failed for {issuer}: {exc}") from exc

        if doc_data.get("issuer", normalized).rstrip("/") != normalized:
            raise OidcError("Discovery document issuer mismatch")

        try:
            jwks_response = self._http.get(doc_data["jwks_uri"])
            jwks_response.raise_for_status()
            jwks_payload = jwks_response.json()
        except Exception as exc:  # pragma: no cover - exercised in tests via stub
            raise OidcError(f"JWKS fetch failed: {exc}") from exc

        doc = OidcDiscoveryDocument(
            authorization_endpoint=doc_data["authorization_endpoint"],
            token_endpoint=doc_data["token_endpoint"],
            jwks_uri=doc_data["jwks_uri"],
            issuer=normalized,
            expires_at=now + self._discovery_cache_seconds,
            jwks=jwks_payload.get("keys", []),
        )
        with self._lock:
            self._discovery_cache[normalized] = doc
        return doc

    def invalidate_discovery(self, issuer: str) -> None:
        with self._lock:
            self._discovery_cache.pop(issuer.rstrip("/"), None)

    # ------------------------------------------------------------------
    # Authorize / state
    # ------------------------------------------------------------------

    def build_login_url(
        self,
        provider: OidcProviderConfig,
        *,
        redirect_path: str = "/",
    ) -> str:
        doc = self.get_discovery(provider.issuer)
        state = secrets.token_urlsafe(32)
        nonce = secrets.token_urlsafe(32)
        expires_at = time.time() + self._state_lifetime
        with self._lock:
            self._state_ledger[state] = (provider.organization_id, expires_at, nonce)
            self._gc_state_locked()
        params = {
            "response_type": "code",
            "client_id": provider.client_id,
            "redirect_uri": self.redirect_uri(provider.organization_id),
            "scope": provider.scopes,
            "state": state,
            "nonce": nonce,
        }
        if provider.audience:
            params["audience"] = provider.audience
        return f"{doc.authorization_endpoint}?{urlencode(params)}&redirect_path={redirect_path}"

    def redirect_uri(self, organization_id: str) -> str:
        return f"{self._callback_base_url}/auth/oidc/{organization_id}/callback"

    def consume_state(self, state: str, organization_id: str) -> str:
        """Validate ``state`` and return the bound nonce.

        Raises :class:`OidcError` on tampering, replay, or expiration.
        """

        with self._lock:
            entry = self._state_ledger.pop(state, None)
        if not entry:
            raise OidcError("state token unknown or already consumed")
        bound_org, expires_at, nonce = entry
        if expires_at < time.time():
            raise OidcError("state token expired")
        if not hmac.compare_digest(bound_org, organization_id):
            raise OidcError("state token bound to a different organization")
        return nonce

    def _gc_state_locked(self) -> None:
        now = time.time()
        expired = [key for key, (_, exp, _) in self._state_ledger.items() if exp < now]
        for key in expired:
            self._state_ledger.pop(key, None)

    # ------------------------------------------------------------------
    # Token exchange
    # ------------------------------------------------------------------

    def exchange_code(
        self,
        provider: OidcProviderConfig,
        code: str,
    ) -> TokenSet:
        doc = self.get_discovery(provider.issuer)
        data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": self.redirect_uri(provider.organization_id),
            "client_id": provider.client_id,
            "client_secret": provider.client_secret,
        }
        try:
            response = self._http.post(doc.token_endpoint, data=data)
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:  # pragma: no cover - exercised in tests via stub
            raise OidcError(f"token exchange failed: {exc}") from exc

        id_token = payload.get("id_token")
        if not id_token:
            raise OidcError("token response missing id_token")
        claims = self._verify_id_token(id_token, provider=provider, discovery=doc)
        return TokenSet(
            id_token=id_token,
            access_token=payload.get("access_token"),
            refresh_token=payload.get("refresh_token"),
            claims=claims,
        )

    # ------------------------------------------------------------------
    # JWT verification (RS256/ES256 family)
    # ------------------------------------------------------------------

    def _verify_id_token(
        self,
        token: str,
        *,
        provider: OidcProviderConfig,
        discovery: OidcDiscoveryDocument,
    ) -> dict[str, Any]:
        try:
            header_b64, payload_b64, signature_b64 = token.split(".")
        except ValueError as exc:
            raise OidcError("malformed id_token") from exc

        header = json.loads(_b64url_decode(header_b64))
        alg = header.get("alg")
        if alg not in _ALLOWED_ALGS:
            raise OidcError(f"id_token alg {alg!r} not permitted")

        kid = header.get("kid")
        key = None
        for candidate in discovery.jwks:
            if candidate.get("kid") == kid and candidate.get("kty") in {"RSA", "EC"}:
                key = candidate
                break
        if key is None:
            raise OidcError(f"no JWKS key matches kid={kid!r}")

        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        signature = _b64url_decode(signature_b64)
        self._verify_signature(alg, key, signing_input, signature)

        claims = json.loads(_b64url_decode(payload_b64))
        if claims.get("iss", "").rstrip("/") != discovery.issuer:
            raise OidcError("id_token issuer mismatch")
        audience = provider.audience or provider.client_id
        aud = claims.get("aud")
        aud_list = aud if isinstance(aud, list) else [aud]
        if audience not in aud_list:
            raise OidcError("id_token audience mismatch")
        now = time.time()
        if claims.get("exp", 0) < now - 30:
            raise OidcError("id_token expired")
        if claims.get("iat", now) > now + 300:
            raise OidcError("id_token issued in the future")
        return claims

    def _verify_signature(
        self,
        alg: str,
        jwk: dict[str, Any],
        signing_input: bytes,
        signature: bytes,
    ) -> None:
        try:
            from cryptography.exceptions import InvalidSignature
            from cryptography.hazmat.primitives import hashes
            from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
            from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
        except ImportError as exc:  # pragma: no cover - cryptography is required
            raise OidcError("cryptography package required for OIDC verification") from exc

        if alg.startswith("RS"):
            n = int.from_bytes(_b64url_decode(jwk["n"]), "big")
            e = int.from_bytes(_b64url_decode(jwk["e"]), "big")
            public_key = rsa.RSAPublicNumbers(e=e, n=n).public_key()
            digest = {
                "RS256": hashes.SHA256(),
                "RS384": hashes.SHA384(),
                "RS512": hashes.SHA512(),
            }[alg]
            try:
                public_key.verify(signature, signing_input, padding.PKCS1v15(), digest)
            except InvalidSignature as exc:
                raise OidcError("id_token signature invalid") from exc
        elif alg.startswith("ES"):
            curve = {
                "P-256": ec.SECP256R1(),
                "P-384": ec.SECP384R1(),
                "P-521": ec.SECP521R1(),
            }[jwk["crv"]]
            x = int.from_bytes(_b64url_decode(jwk["x"]), "big")
            y = int.from_bytes(_b64url_decode(jwk["y"]), "big")
            public_key = ec.EllipticCurvePublicNumbers(x=x, y=y, curve=curve).public_key()
            digest = {
                "ES256": hashes.SHA256(),
                "ES384": hashes.SHA384(),
                "ES512": hashes.SHA512(),
            }[alg]
            sig_len = len(signature) // 2
            r = int.from_bytes(signature[:sig_len], "big")
            s = int.from_bytes(signature[sig_len:], "big")
            dss_signature = encode_dss_signature(r, s)
            try:
                public_key.verify(dss_signature, signing_input, ec.ECDSA(digest))
            except InvalidSignature as exc:
                raise OidcError("id_token signature invalid") from exc
        else:  # pragma: no cover - defensive
            raise OidcError(f"unsupported alg {alg!r}")

    # ------------------------------------------------------------------
    # Session helpers
    # ------------------------------------------------------------------

    @staticmethod
    def new_session_id() -> str:
        return f"oidc_{secrets.token_urlsafe(32)}"

    @staticmethod
    def fingerprint(session_id: str) -> str:
        return hashlib.sha256(session_id.encode("utf-8")).hexdigest()[:16]


__all__ = [
    "OidcDiscoveryDocument",
    "OidcError",
    "OidcFlow",
    "OidcProviderConfig",
    "TokenSet",
    "map_oidc_claims_to_role",
]
