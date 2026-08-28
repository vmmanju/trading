from collections.abc import Generator

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.database import SessionLocal

_bearer = HTTPBearer(auto_error=False)


def get_db() -> Generator[Session, None, None]:
    """Dependency that yields a DB session and ensures it is closed."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> dict:
    """Extract and validate the authenticated user from the JWT Bearer token."""
    from app.api.routers.auth_web import _verify_jwt

    if not creds:
        # Fallback to dev user in local dev environment
        import os

        app_env = os.environ.get("APP_ENV", "development").lower()
        if app_env != "production":
            return {"id": 1, "email": "dev@localhost", "name": "Developer"}
        raise HTTPException(status_code=401, detail="Authentication token required")
    payload = _verify_jwt(creds.credentials)
    user = payload.get("user", {})
    return user
