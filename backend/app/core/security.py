from functools import lru_cache
import hashlib
import secrets
from typing import Any
from uuid import UUID

import jwt
from fastapi import HTTPException, status
from jwt import InvalidTokenError, PyJWKClient
from jwt.exceptions import PyJWKClientConnectionError, PyJWKClientError
from pydantic import BaseModel

from app.core.config import Settings

HS_ALGORITHMS = frozenset({"HS256", "HS384", "HS512"})
ASYMMETRIC_ALGORITHMS = frozenset({"RS256", "ES256"})


@lru_cache(maxsize=8)
def _get_jwk_client(jwks_url: str) -> PyJWKClient:
    """Return a cached JWKS client for verifying Supabase asymmetric JWTs."""
    return PyJWKClient(
        jwks_url,
        cache_keys=False,
        max_cached_keys=16,
        cache_jwk_set=True,
        lifespan=300,
        timeout=10,
    )


class TokenUser(BaseModel):
    """Authenticated user identity extracted from a verified Supabase JWT."""

    user_id: UUID
    email: str
    full_name: str
    aal: str = "aal1"
    amr: list[str] = []
    session_id: str | None = None
    issued_at: int | None = None
    raw_claims: dict[str, Any] = {}


def hash_token(raw_token: str) -> str:
    """Return a SHA-256 hex digest for storing sensitive tokens safely."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_invite_token() -> tuple[str, str]:
    """Generate a URL-safe invitation token and its SHA-256 hash."""
    raw = secrets.token_urlsafe(32)
    return raw, hash_token(raw)


def verify_supabase_jwt(token: str, settings: Settings) -> TokenUser:
    """Verify a Supabase Auth JWT using HS256 secret or Supabase JWKS."""
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token is required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        header = jwt.get_unverified_header(token)
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if not settings.SUPABASE_URL:
        raise HTTPException(status_code=503, detail="Supabase issuer is not configured")
    issuer = settings.SUPABASE_URL.rstrip("/") + "/auth/v1"
    alg = str(header.get("alg", ""))
    claims: dict[str, Any]

    try:
        if alg in HS_ALGORITHMS:
            if not settings.SUPABASE_JWT_SECRET:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Supabase JWT verification is not configured",
                )
            claims = jwt.decode(
                token,
                settings.SUPABASE_JWT_SECRET,
                algorithms=["HS256", "HS384", "HS512"],
                audience="authenticated",
                issuer=issuer,
                options={"require": ["exp", "sub", "aud", "iss"]},
            )
        elif alg in ASYMMETRIC_ALGORITHMS:
            if not settings.supabase_configured:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Supabase JWKS verification is not configured",
                )
            jwks_url = f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/.well-known/jwks.json"
            signing_key = _get_jwk_client(jwks_url).get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token,
                signing_key.key,
                algorithms=[alg],
                audience="authenticated",
                issuer=issuer,
                options={"require": ["exp", "sub", "aud", "iss"]},
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Unsupported authentication token algorithm",
                headers={"WWW-Authenticate": "Bearer"},
            )

        sub = claims.get("sub")
        email = claims.get("email")
        if not sub or not email:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication token missing required claims",
                headers={"WWW-Authenticate": "Bearer"},
            )

        user_meta = claims.get("user_metadata") or {}
        full_name = str(user_meta.get("full_name") or email.split("@", 1)[0])
        aal = str(claims.get("aal") or "aal1")
        raw_amr = claims.get("amr") or []
        amr_methods: list[str] = []
        if isinstance(raw_amr, list):
            for entry in raw_amr:
                if isinstance(entry, str):
                    amr_methods.append(entry)
                elif isinstance(entry, dict) and entry.get("method"):
                    amr_methods.append(str(entry["method"]))
        raw_iat = claims.get("iat")
        issued_at = int(raw_iat) if isinstance(raw_iat, (int, float)) else None
        session_id = str(claims.get("session_id")) if claims.get("session_id") else None
        return TokenUser(
            user_id=UUID(str(sub)),
            email=str(email).lower(),
            full_name=full_name,
            aal=aal,
            amr=amr_methods,
            session_id=session_id,
            issued_at=issued_at,
            raw_claims=claims,
        )
    except HTTPException:
        raise
    except PyJWKClientConnectionError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to verify authentication signing keys",
        ) from exc
    except PyJWKClientError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token signing key",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except (InvalidTokenError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def recent_mfa(user: TokenUser, window: int = 900) -> bool:
    import time
    if user.aal != "aal2":
        return False
    methods = user.raw_claims.get("amr")
    return isinstance(methods, list) and any(
        isinstance(item, dict) and item.get("method") in ("totp", "mfa/totp")
        and isinstance(item.get("timestamp"), (int, float))
        and -30 <= time.time() - item["timestamp"] < window
        for item in methods
    )
