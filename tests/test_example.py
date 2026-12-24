"""Checks that the saved example matches the samples and needs neither AI nor database."""

from pathlib import Path

from app import main
from tests.test_app import client, temporary_database  # noqa: F401
from app.schemas import RepliesResult

SAMPLES = Path(__file__).parent.parent / "samples"


def test_example_works_without_ai_or_database(monkeypatch):
    def broken(*args):
        raise AssertionError("The example must not use this")

    monkeypatch.setattr(main, "analyze_notes", broken)
    monkeypatch.setattr(main, "read_replies", broken)
    main.app.dependency_overrides[main.get_db] = broken
    first, second = client.get("/example/1").json(), client.get("/example/2").json()
    assert first["notes"] == (SAMPLES / "statements_401k.txt").read_text().strip()
    assert second["replies"] == (SAMPLES / "statements_401k.replies.txt").read_text().strip()
    assert first["good_to_know"] and first["requirements"] and first["conflicts"] and first["open_items"]
    assert all(r["source_found"] for r in second["requirements"])


def test_unknown_example():
    assert client.get("/example/3").status_code == 404


def test_own_replies_to_the_example_belong_to_the_visitor(monkeypatch):
    nothing = RepliesResult(answers=[], on_hold=[], updates=[], new_requirements=[], new_conflicts=[])
    monkeypatch.setattr(main, "read_replies", lambda text: nothing)
    saved = client.post("/example/1/replies", json={"replies": "No news yet"})
    assert saved.status_code == 201
    assert [a["id"] for a in client.get("/analyses").json()] == [saved.json()["id"]]
