"""
chadi_web.py — Phone number registration for WhatsApp notification relay.

  POST /api/v1/chadi/register   — save phone number for the current user
  GET  /api/v1/chadi/status     — return current connection status
"""

import os
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.api.routers.auth_web import get_current_user

router = APIRouter(prefix="/chadi", tags=["chadi"])


class RegisterRequest(BaseModel):
    phone_number: str


class RegisterResponse(BaseModel):
    status: str          # "connected" | "pending" | "error"
    message: str
    phone_number: str


def _normalize_phone(phone: str) -> str:
    """Strip spaces and dashes; ensure starts with +."""
    cleaned = phone.replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
    if not cleaned.startswith("+"):
        raise ValueError("Phone number must include country code starting with '+'")
    if len(cleaned) < 8 or len(cleaned) > 16:
        raise ValueError("Phone number length invalid")
    return cleaned


@router.post("/register", response_model=RegisterResponse)
def register_phone(
    req: RegisterRequest,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Register/update phone number for WhatsApp notifications."""
    try:
        phone = _normalize_phone(req.phone_number)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    user_id: int = current_user.get("id", 0)
    email: str = current_user.get("email", "")

    # Persist to .env equivalent: update CHADI_USER_PHONE for this user.
    # For multi-user: we store per-user phone in a simple approach —
    # upsert into a user_settings table if it exists, else save to state.
    try:
        _save_phone_for_user(user_id, email, phone, db)
        status = "connected"
        msg = f"WhatsApp connected successfully. Alerts will be sent to {phone}."
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to save phone: {exc!s}")

    # Optionally ping chADi API to register the number
    chadi_url = os.environ.get("CHADI_API_URL", "")
    chadi_key = os.environ.get("CHADI_API_KEY", "")
    if chadi_url and chadi_key:
        try:
            import httpx
            httpx.post(
                chadi_url.rstrip("/") + "/register",
                json={"phone": phone, "user_id": user_id},
                headers={"Authorization": f"Bearer {chadi_key}"},
                timeout=5,
            )
        except Exception:
            pass  # Non-fatal; local save succeeded

    return RegisterResponse(status=status, message=msg, phone_number=phone)


@router.get("/status", response_model=RegisterResponse)
def chadi_status(
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return current WhatsApp connection status for the user."""
    user_id: int = current_user.get("id", 0)
    phone = _load_phone_for_user(user_id, db)

    if phone:
        return RegisterResponse(
            status="connected",
            message=f"Connected to {phone}",
            phone_number=phone,
        )
    return RegisterResponse(
        status="disconnected",
        message="No phone number registered",
        phone_number="",
    )


# ─── Storage helpers ──────────────────────────────────────────────────────────
# Simple approach: use a JSON blob in a "user_settings" key-value store.
# Falls back to the existing OptionsTraderState table for single-user setups.

def _save_phone_for_user(user_id: int, email: str, phone: str, db: Session) -> None:
    """Persist phone number. Uses a simple upsert into a settings table."""
    import json as _json
    from app.models import OptionsTraderState

    settings_key = f"user_phone_{user_id}"
    payload = _json.dumps({"phone": phone, "email": email, "updated_at": datetime.utcnow().isoformat()})

    existing = db.execute(
        select(OptionsTraderState).where(OptionsTraderState.key == settings_key)
    ).scalars().first()

    if existing:
        existing.state_json = payload
    else:
        db.add(OptionsTraderState(key=settings_key, state_json=payload))
    db.commit()


def _load_phone_for_user(user_id: int, db: Session) -> str | None:
    import json as _json
    from app.models import OptionsTraderState

    settings_key = f"user_phone_{user_id}"
    row = db.execute(
        select(OptionsTraderState).where(OptionsTraderState.key == settings_key)
    ).scalars().first()

    if not row:
        return None
    try:
        data = _json.loads(row.state_json)
        return data.get("phone")
    except Exception:
        return None
