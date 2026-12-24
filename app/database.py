"""Connects to PostgreSQL. The address comes from DATABASE_URL, never from the code."""

import os
from functools import lru_cache

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models import Base


class MissingDatabaseError(Exception):
    """No database address has been set."""


@lru_cache  # connect once, then reuse. A failed attempt is not remembered, so it can be retried.
def get_engine():
    load_dotenv(override=True)
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        raise MissingDatabaseError("No database address found. Add DATABASE_URL to your .env file.")

    # Hosts hand out addresses starting postgres:// or postgresql://.
    # SQLAlchemy needs to be told which driver to use as well.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            url = "postgresql+psycopg://" + url[len(prefix):]

    engine = create_engine(
        url,
        pool_pre_ping=True,  # replaces connections that went stale
        connect_args={"connect_timeout": 10, "prepare_threshold": None},  # None suits Supabase's pooler
    )
    Base.metadata.create_all(engine)  # makes the tables the first time, does nothing after that
    return engine


def get_db():
    """Gives each request its own database session and always closes it."""
    with Session(get_engine()) as db:
        yield db
