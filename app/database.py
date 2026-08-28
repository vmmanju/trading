"""SQLAlchemy engine, session factory, and declarative base."""

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from app.config import settings

_project_root = Path(__file__).resolve().parent.parent
sqlite_fallback_path = _project_root / "data" / "history" / "core_stocks.db"

db_url = settings.DATABASE_URL.strip()

try:
    if "postgresql" in db_url:
        engine = create_engine(
            db_url,
            pool_size=10,
            max_overflow=20,
            pool_pre_ping=True,
            echo=False,
            connect_args={"connect_timeout": 3},
        )
        # Test connection
        with engine.connect() as conn:
            pass
    else:
        engine = create_engine(db_url)
except Exception as e:
    print(
        f"[DATABASE] Primary DB connection failed ({e}). Falling back to local SQLite ({sqlite_fallback_path})."
    )
    engine = create_engine(
        f"sqlite:///{sqlite_fallback_path}", echo=False, connect_args={"timeout": 30}
    )

from sqlalchemy import event
from sqlalchemy.engine import Engine


@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    if type(dbapi_connection).__name__ == "Connection":
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA cache_size=-64000")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db() -> Generator[Session, None, None]:
    """
    Dependency that yields a DB session and ensures it is closed.
    Suitable for FastAPI Depends() in future phases.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def get_db_context() -> Generator[Session, None, None]:
    """Context manager for DB session outside of FastAPI (e.g. scripts)."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def get_hdfc_session_token() -> str:
    """Retrieve HDFC session token from DB if available, otherwise fallback to settings."""
    try:
        from sqlalchemy import select

        from app.models import OptionsTraderState

        # Use a non-committing block to read the token
        db = SessionLocal()
        try:
            stmt = select(OptionsTraderState.state_json).where(
                OptionsTraderState.key == "hdfc_session"
            )
            res = db.execute(stmt).scalar()
            if res:
                import json

                data = json.loads(res)
                token = data.get("session_token")
                if token:
                    return token
        finally:
            db.close()
    except Exception as e:
        print(f"[DB SESSION] Warning loading HDFC session from DB: {e}. Falling back to settings.")
    return settings.HDFC_SESSION_TOKEN
