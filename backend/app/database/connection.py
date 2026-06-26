"""
Database engine + session setup.

Driver note: we use psycopg3 (the `psycopg` package), not the older psycopg2.
psycopg3 has first-class wheels for current Python releases (including 3.13)
and is the actively maintained driver going forward. This means the
SQLAlchemy connection string must use the `postgresql+psycopg://` scheme,
not the bare `postgresql://` scheme some older tutorials show.
"""

import os

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

# Loads backend/.env automatically. In VS Code you can also just create a .env
# file in backend/ and run scripts normally -- no need to `export` anything by hand.
load_dotenv()

DATABASE_URL = os.environ.get("DATABASE_URL", "")

if not DATABASE_URL:
    raise RuntimeError(
        "DATABASE_URL is not set. Copy backend/.env.example to backend/.env "
        "and fill in a real Postgres connection string."
    )

# Normalize plain "postgresql://" URLs (e.g. copy-pasted from Supabase, which
# gives you the psycopg2-style scheme) to the psycopg3 scheme SQLAlchemy needs.
if DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)

# pool_pre_ping avoids stale-connection errors after idle periods (common on
# free-tier hosted Postgres that recycles connections).
# pool_size/max_overflow are sized up from SQLAlchemy's defaults (5+10) because
# the eval harness deliberately fires concurrent requests at the same slot to
# test conflict handling -- the default pool was observed to exhaust under a
# 10-way concurrent burst during development testing.
engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20,
    pool_timeout=15,  # queue briefly under burst rather than failing immediately
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db() -> Session:
    """FastAPI dependency that yields a DB session and always closes it."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()