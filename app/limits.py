"""Keeps the public site private and cheap: who can see what, and how much AI use is allowed."""

import os
import secrets
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AnalysisRow

COOKIE = "visitor"
ONE_YEAR = 60 * 60 * 24 * 365

lock = threading.Lock()
running: list[str] = []  # visitors with an AI call in progress


def visitor_of(request: Request) -> str | None:
    return request.cookies.get(COOKIE)


def remember_visitor(request: Request, response: Response) -> str:
    """There is no login. A long random cookie tells one browser from another."""
    visitor = visitor_of(request) or secrets.token_urlsafe(32)
    # Hosts receive https from the visitor and pass it on as http, with this header added.
    is_https = "https" in (request.url.scheme, request.headers.get("x-forwarded-proto"))
    response.set_cookie(COOKIE, visitor, max_age=ONE_YEAR, httponly=True, samesite="lax", secure=is_https)
    return visitor


def can_see(row: AnalysisRow, visitor: str | None) -> bool:
    """Rows with no visitor are shared examples. Everything else belongs to one browser."""
    return row.visitor is None or row.visitor == visitor


@contextmanager
def ai_allowance(db: Session, visitor: str):
    """Blocks the AI call if today's limit is used up. Calls still in progress count too."""
    total_limit = int(os.getenv("DAILY_LIMIT") or 100)
    visitor_limit = int(os.getenv("VISITOR_DAILY_LIMIT") or 15)
    since = datetime.now(timezone.utc) - timedelta(days=1)
    with lock:
        recent = select(func.count()).select_from(AnalysisRow).where(AnalysisRow.created_at > since)
        used = db.scalar(recent) + len(running)
        used_by_visitor = db.scalar(recent.where(AnalysisRow.visitor == visitor)) + running.count(visitor)
        if used_by_visitor >= visitor_limit:
            raise HTTPException(429, f"You have used your {visitor_limit} analyses for today. Try again tomorrow.")
        if used >= total_limit:
            raise HTTPException(429, "This demo has reached its limit for today. Try again tomorrow.")
        running.append(visitor)
    try:
        yield
    finally:
        with lock:
            running.remove(visitor)
