"""PostgreSQL connection layer (SQLAlchemy 2.0).

Exposes the declarative `Base`, a session factory, and the `get_db` FastAPI
dependency. Models (added from V1 onward) inherit from `Base`.
"""
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings

# 40 connections in total, matching the 40 threads FastAPI runs sync endpoints
# on. With fewer, a burst can fill every thread with requests WAITING for a
# connection while the requests HOLDING one wait for a thread: the API then
# freezes until the 30s pool timeout and some requests fail.
# This is PER PROCESS. Postgres allows 100 by default, so raise max_connections
# before running more than two API processes.
engine = create_engine(
    settings.DATABASE_URL,
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=30,
    future=True,
)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    future=True,
)


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


def get_db() -> Generator[Session, None, None]:
    """Yield a database session, ensuring it is closed after the request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
