"""
auth_web.py — Google ID-token verification + JWT issuance for the SPA.

Endpoints:
  POST /api/v1/auth/google   — accepts { id_token }, returns { jwt, user }
  GET  /api/v1/auth/me       — returns current user from JWT
"""

import os
import time
from datetime import datetime

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

router = APIRouter(prefix="/auth", tags=["auth"])

_bearer = HTTPBearer(auto_error=False)

# ─── JWT helpers (no external lib required — simple HS256 implementation) ─────

import base64
import hashlib
import hmac
import json as _json

_JWT_SECRET = os.environ.get("JWT_SECRET", "jooju-production-jwt-secret-key-2026")
_JWT_EXPIRY_SECS = 60 * 60 * 24 * 30  # 30 days persistent browser session


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _b64url_decode(s: str) -> bytes:
    padding = 4 - len(s) % 4
    return base64.urlsafe_b64decode(s + "=" * padding)


def _issue_jwt(payload: dict) -> str:
    header = _b64url_encode(_json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    body = _b64url_encode(_json.dumps(payload).encode())
    sig = hmac.new(
        _JWT_SECRET.encode(),
        f"{header}.{body}".encode(),
        hashlib.sha256,
    ).digest()
    return f"{header}.{body}.{_b64url_encode(sig)}"


def _verify_jwt(token: str) -> dict:
    try:
        header_b64, body_b64, sig_b64 = token.split(".")
    except ValueError:
        raise HTTPException(status_code=401, detail="Invalid token format")

    expected_sig = hmac.new(
        _JWT_SECRET.encode(),
        f"{header_b64}.{body_b64}".encode(),
        hashlib.sha256,
    ).digest()

    if not hmac.compare_digest(expected_sig, _b64url_decode(sig_b64)):
        raise HTTPException(status_code=401, detail="Token signature invalid")

    payload = _json.loads(_b64url_decode(body_b64))
    if payload.get("exp", 0) < time.time():
        raise HTTPException(status_code=401, detail="Token expired")
    return payload


# ─── Google token verification ────────────────────────────────────────────────

GOOGLE_CERTS_URL = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_TOKEN_INFO_URL = "https://oauth2.googleapis.com/tokeninfo"


async def _verify_google_id_token(id_token: str) -> dict:
    """Verify Google ID token via tokeninfo endpoint (simplest approach)."""
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(GOOGLE_TOKEN_INFO_URL, params={"id_token": id_token})
    if resp.status_code != 200:
        raise HTTPException(status_code=401, detail="Invalid Google ID token")
    claims = resp.json()

    # Validate audience (client_id check)
    valid_client_ids = [
        "50634892143-aeimjf4m9s01sk2d275ril5vre47cjh7.apps.googleusercontent.com",
        os.environ.get("GOOGLE_CLIENT_ID", ""),
        os.environ.get("STREAMLIT_AUTH__GOOGLE__CLIENT_ID", ""),
    ]
    valid_client_ids = [cid for cid in valid_client_ids if cid]
    if valid_client_ids and claims.get("aud") not in valid_client_ids:
        raise HTTPException(status_code=401, detail="Token audience mismatch")
    return claims



# ─── Schemas ──────────────────────────────────────────────────────────────────


class GoogleAuthRequest(BaseModel):
    id_token: str


class UserOut(BaseModel):
    id: int
    email: str
    name: str | None
    picture_url: str | None


class AuthResponse(BaseModel):
    jwt: str
    user: UserOut


# ─── Routes ───────────────────────────────────────────────────────────────────


@router.post("/google", response_model=AuthResponse)
async def login_with_google(req: GoogleAuthRequest):
    """Verify Google ID token and return a session JWT."""
    claims = await _verify_google_id_token(req.id_token)

    email: str = claims.get("email", "")
    name: str | None = claims.get("name") or claims.get("given_name")
    picture: str | None = claims.get("picture")

    if not email:
        raise HTTPException(status_code=400, detail="Email not in Google claims")

    # Upsert user in DB
    from app.auth import get_or_create_user

    user_info = get_or_create_user(email, name, picture)

    user_payload = {
        "id": user_info.id,
        "email": user_info.email,
        "name": user_info.name,
        "picture_url": user_info.picture_url,
    }

    jwt_payload = {
        "user": user_payload,
        "exp": int(time.time()) + _JWT_EXPIRY_SECS,
        "iat": int(time.time()),
    }
    token = _issue_jwt(jwt_payload)

    return AuthResponse(jwt=token, user=UserOut(**user_payload))


@router.post("/dev-login", response_model=AuthResponse)
def dev_login():
    """
    Local development bypass — issues a JWT without Google verification.

    ONLY active when APP_ENV is not 'production'.
    Returns 403 in production so it can never be abused on the live site.
    """
    app_env = os.environ.get("APP_ENV", "development").lower()
    if app_env == "production":
        raise HTTPException(
            status_code=403,
            detail="Dev login is disabled in production. Use Google OAuth.",
        )

    dev_email = os.environ.get("DEV_USER_EMAIL", "dev@localhost")
    dev_name  = os.environ.get("DEV_USER_NAME", "Developer")

    from app.auth import get_or_create_user

    user_info = get_or_create_user(dev_email, dev_name, None, skip_update=True)

    user_payload = {
        "id": user_info.id,
        "email": user_info.email,
        "name": user_info.name,
        "picture_url": user_info.picture_url,
    }
    jwt_payload = {
        "user": user_payload,
        "exp": int(time.time()) + _JWT_EXPIRY_SECS,
        "iat": int(time.time()),
    }
    token = _issue_jwt(jwt_payload)
    return AuthResponse(jwt=token, user=UserOut(**user_payload))


@router.get("/me", response_model=UserOut)
def get_me(creds: HTTPAuthorizationCredentials | None = Depends(_bearer)):
    """Return the current user from the session JWT."""
    if not creds:
        raise HTTPException(status_code=401, detail="Not authenticated")
    payload = _verify_jwt(creds.credentials)
    user = payload.get("user", {})
    return UserOut(**user)


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> dict:
    """Dependency to extract and validate the JWT in protected routes."""
    if not creds:
        raise HTTPException(status_code=401, detail="Not authenticated")
    payload = _verify_jwt(creds.credentials)
    return payload.get("user", {})
