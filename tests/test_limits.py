"""Checks that visitors can't see each other's work or run up the bill."""

import pytest
from fastapi.testclient import TestClient

from app import main
from app.analyzer import AIFailedError
from app.schemas import AIResult
from tests.test_app import NOTES, client, draft, temporary_database  # noqa: F401


@pytest.fixture(autouse=True)
def fake_ai(monkeypatch):
    monkeypatch.setattr(main, "analyze_notes", lambda notes: AIResult(requirements=[draft()], conflicts=[]))


def make(who=client):
    return who.post("/analyses", json={"notes": NOTES})


def test_visitors_cannot_see_each_others_work():
    stranger = TestClient(main.app)
    number = make().json()["id"]
    assert client.get(f"/analyses/{number}").status_code == 200
    assert stranger.get(f"/analyses/{number}").status_code == 404
    assert stranger.post(f"/analyses/{number}/replies", json={"replies": "hi"}).status_code == 404
    assert stranger.get("/analyses").json() == []


def test_visitor_limit(monkeypatch):
    monkeypatch.setenv("VISITOR_DAILY_LIMIT", "2")
    assert [make().status_code for _ in range(3)] == [201, 201, 429]
    assert make(TestClient(main.app)).status_code == 201


def test_total_limit_holds_even_with_fresh_cookies(monkeypatch):
    monkeypatch.setenv("DAILY_LIMIT", "2")
    assert [make(TestClient(main.app)).status_code for _ in range(3)] == [201, 201, 429]


def test_failed_call_frees_its_place(monkeypatch):
    def fail(notes):
        raise AIFailedError("The AI call failed.")

    monkeypatch.setenv("VISITOR_DAILY_LIMIT", "1")
    with monkeypatch.context() as broken:
        broken.setattr(main, "analyze_notes", fail)
        assert make().status_code == 502
    assert make().status_code == 201


def test_cookie_is_locked_down():
    cookie = client.post("/analyses", json={"notes": NOTES}, headers={"x-forwarded-proto": "https"}).headers["set-cookie"]
    assert "HttpOnly" in cookie and "Secure" in cookie and "SameSite=lax" in cookie


def test_hourly_limit_points_to_the_example(monkeypatch):
    monkeypatch.setenv("VISITOR_HOURLY_LIMIT", "1")
    assert make().status_code == 201
    blocked = make()
    assert blocked.status_code == 429 and "hour" in blocked.json()["detail"]
    assert "saved example" in blocked.json()["detail"]


def test_network_limit_holds_even_with_fresh_cookies(monkeypatch):
    monkeypatch.setenv("NETWORK_HOURLY_LIMIT", "2")

    def visit(address):
        visitor = TestClient(main.app, headers={"x-real-ip": address})
        return visitor.post("/analyses", json={"notes": NOTES}).status_code

    assert [visit("1.1.1.1") for _ in range(3)] == [201, 201, 429]
    assert visit("2.2.2.2") == 201
