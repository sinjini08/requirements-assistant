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
HOUR, DAY = timedelta(hours=1), timedelta(days=1)
EXAMPLE_HINT = "The saved example still works."

lock = threading.Lock()
running: list[str] = []  # visitors with an AI call in progress
network_calls: dict[str, list[datetime]] = {}  # when each network used the AI in the last hour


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


def network_of(request: Request) -> str:
    """The visitor's internet address. Railway puts the real one in X-Real-IP."""
    return request.headers.get("x-real-ip") or (request.client.host if request.client else "unknown")


def limit(name: str, default: int) -> int:
    return int(os.getenv(name) or default)


def check_network(network: str, now: datetime) -> None:
    """Clearing cookies makes a new visitor, but not a new network. Kept in memory, never saved."""
    for address in list(network_calls):
        network_calls[address] = [t for t in network_calls[address] if t > now - HOUR]
        if not network_calls[address]:
            del network_calls[address]
    if len(network_calls.get(network, [])) >= limit("NETWORK_HOURLY_LIMIT", 20):
        raise HTTPException(429, f"Too many analyses from your network this hour. Try again later. {EXAMPLE_HINT}")


@contextmanager
def ai_allowance(db: Session, visitor: str, network: str):
    """Blocks the AI call if a limit is used up. Calls still in progress count too."""
    now = datetime.now(timezone.utc)
    count = select(func.count()).select_from(AnalysisRow)

    def used(since: datetime, by_visitor: bool) -> int:
        query = count.where(AnalysisRow.created_at > since)
        if by_visitor:
            return db.scalar(query.where(AnalysisRow.visitor == visitor)) + running.count(visitor)
        return db.scalar(query) + len(running)

    with lock:
        hourly, daily = limit("VISITOR_HOURLY_LIMIT", 6), limit("VISITOR_DAILY_LIMIT", 15)
        if used(now - HOUR, True) >= hourly:
            raise HTTPException(429, f"You have used your {hourly} analyses for this hour. Try again later. {EXAMPLE_HINT}")
        if used(now - DAY, True) >= daily:
            raise HTTPException(429, f"You have used your {daily} analyses for today. Try again tomorrow. {EXAMPLE_HINT}")
        if used(now - DAY, False) >= limit("DAILY_LIMIT", 100):
            raise HTTPException(429, f"This demo has reached its limit for today. Try again tomorrow. {EXAMPLE_HINT}")
        check_network(network, now)
        network_calls.setdefault(network, []).append(now)
        running.append(visitor)
    try:
        yield
    finally:
        with lock:
            running.remove(visitor)
