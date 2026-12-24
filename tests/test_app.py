"""Checks our own rules, saving and error messages.

The AI is faked and the database is a temporary one in memory, so these are free and safe to run.
"""

from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from openai import NotFoundError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

import score
from app import analyzer, database, limits, main, tidy
from app.checks import check_requirement, find_skipped_lines, find_span, find_vague_words
from app.models import Base
from app.schemas import AIResult, Conflict, DraftRequirement

NOTES = "Statements need to go out faster.\nKeep a copy of every statement for 7 years."
client = TestClient(main.app)


@pytest.fixture(autouse=True)
def temporary_database(monkeypatch):
    """Every test starts with its own empty database, never the real one."""
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)

    def get_test_db():
        with Session(engine) as db:
            yield db

    main.app.dependency_overrides[main.get_db] = get_test_db
    client.cookies.clear()
    limits.network_calls.clear()

    def no_tidying(description):  # tests that care about tidying replace this
        raise analyzer.AIFailedError("Not in tests")

    monkeypatch.setattr(tidy, "tidy_up", no_tidying)
    yield
    main.app.dependency_overrides.clear()


def draft(**changes):
    data = dict(
        title="Keep copies",
        description="Store each statement for 7 years.",
        source_quote="Keep a copy of every statement for 7 years.",
        test="Open a statement from 6 years ago.",
        questions=[],
        minor_questions=[],
        dependencies=[],
    )
    return DraftRequirement(**(data | changes))


def test_quote_check():
    assert find_span("statements need to  go out FASTER", NOTES)
    assert not find_span("Statements must arrive in 2 days", NOTES)
    assert not find_span("", NOTES)


def test_vague_words_match_whole_words_only():
    assert find_vague_words("Make it faster") == ["faster"]
    assert find_vague_words("Serve breakfast") == []


def test_clear_requirement_is_ready():
    assert check_requirement(draft(), NOTES, []).ready


def test_small_details_do_not_stop_a_requirement_being_ready():
    assert check_requirement(draft(minor_questions=["PDF or Excel?"]), NOTES, []).ready


def test_invented_quote_is_not_ready():
    result = check_requirement(draft(source_quote="Delete after 1 year"), NOTES, [])
    assert not result.source_found
    assert not result.ready


def test_conflict_is_not_ready():
    clash = Conflict(requirement_titles=["Keep copies", "Delete copies"], explanation="Both cannot happen.")
    result = check_requirement(draft(), NOTES, [clash])
    assert result.has_conflict and not result.ready


def test_vague_word_becomes_a_question_only_once():
    quote = "Statements need to go out faster."
    missed = check_requirement(draft(source_quote=quote), NOTES, [])
    assert len(missed.questions) == 1 and not missed.ready
    asked = check_requirement(draft(source_quote=quote, questions=['How fast is "faster"?']), NOTES, [])
    assert len(asked.questions) == 1


def test_analysis_counts_ready_requirements(monkeypatch):
    fake = AIResult(requirements=[draft(), draft(source_quote="Statements need to go out faster.")], conflicts=[])
    monkeypatch.setattr(main, "analyze_notes", lambda notes: fake)
    reply = client.post("/analyses", json={"notes": NOTES})
    assert reply.status_code == 201
    assert (reply.json()["ready_count"], reply.json()["total_count"]) == (1, 2)


@pytest.mark.parametrize("notes", ["", "   \n ", "x" * 6_001])
def test_bad_notes_are_rejected(notes):
    assert client.post("/analyses", json={"notes": notes}).status_code == 400


def test_missing_key_message(monkeypatch):
    monkeypatch.setattr(analyzer, "load_dotenv", lambda **kw: None)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    reply = client.post("/analyses", json={"notes": NOTES})
    assert reply.status_code == 503
    assert "OPENAI_API_KEY" in reply.json()["detail"]


def test_failed_ai_call_message(monkeypatch):
    def fail(notes):
        raise analyzer.AIFailedError("The AI call failed. Please try again in a moment.")

    monkeypatch.setattr(main, "analyze_notes", fail)
    assert client.post("/analyses", json={"notes": NOTES}).status_code == 502


def test_saved_analysis_can_be_read_back(monkeypatch):
    clash = Conflict(requirement_titles=["Keep copies", "Other"], explanation="Both cannot happen.")
    fake = AIResult(requirements=[draft(), draft(title="Second", test=None)], conflicts=[clash])
    monkeypatch.setattr(main, "analyze_notes", lambda notes: fake)
    first = client.post("/analyses", json={"notes": NOTES}).json()
    second = client.post("/analyses", json={"notes": NOTES}).json()

    saved = client.get(f"/analyses/{first['id']}").json()
    assert saved["requirements"] == first["requirements"]
    assert saved["conflicts"] == first["conflicts"] and saved["notes"] == NOTES
    assert [a["id"] for a in client.get("/analyses").json()] == [second["id"], first["id"]]


def test_unknown_analysis_is_404():
    assert client.get("/analyses/999").status_code == 404


def test_failed_analysis_saves_nothing(monkeypatch):
    def fail(notes):
        raise analyzer.AIFailedError("The AI call failed.")

    monkeypatch.setattr(main, "analyze_notes", fail)
    client.post("/analyses", json={"notes": NOTES})
    assert client.get("/analyses").json() == []


@pytest.mark.parametrize(
    "url, message",
    [("", "Add DATABASE_URL"), ("postgresql://u:p@127.0.0.1:1/x", "Could not reach the database")],
)
def test_database_problem_messages(monkeypatch, url, message):
    main.app.dependency_overrides.clear()  # use the real connection code for this test
    monkeypatch.setattr(database, "load_dotenv", lambda **kw: None)
    monkeypatch.setenv("DATABASE_URL", url)
    database.get_engine.cache_clear()
    reply = client.get("/analyses")
    assert reply.status_code == 503
    assert message in reply.json()["detail"]


@pytest.mark.parametrize("path", ["/", "/app.js", "/style.css", "/samples/statements_401k.txt", "/health"])
def test_page_and_files_load(path):
    assert client.get(path).status_code == 200


def test_skipped_vague_lines_are_flagged():
    notes = "Fees confuse people. Make it clearer.\nSend it faster. Keep copies for 7 years."
    assert find_skipped_lines(notes, ["Send it faster."]) == ["Make it clearer."]
    assert find_skipped_lines(notes, ["people. Make it clearer. Send it faster"]) == []


NOTES_WITH_KEY = "Send it faster. Email only. Keep paper."
KEY = """# a comment
NEED: Speed
QUOTE: faster
STATUS: ask
ASK: How fast?

NEED: Email
QUOTE: email only
STATUS: conflict

NEED: Paper
QUOTE: Keep paper
STATUS: conflict
"""


def test_score_counts_found_missed_and_extra():
    needs = score.read_answers(KEY, NOTES_WITH_KEY)
    ai = [
        check_requirement(draft(title="Speed", source_quote="Send it faster."), NOTES_WITH_KEY, []),
        check_requirement(draft(title="Email", source_quote="Email only."), NOTES_WITH_KEY, []),
        check_requirement(draft(title="Made up", source_quote="Buy a boat"), NOTES_WITH_KEY, []),
    ]
    result = score.compare(needs, ai, NOTES_WITH_KEY)
    assert [need.need for need, _ in result.found] == ["Speed", "Email"]
    assert result.too_sure == 1 and result.too_cautious == 0
    assert result.status_right == 1  # Speed is "ask" in both. Email should have been "conflict".
    assert [need.need for need in result.missed] == ["Paper"]
    assert [r.title for r in result.extra] == ["Made up"]


def test_one_ai_requirement_cannot_count_twice():
    needs = score.read_answers(KEY, NOTES_WITH_KEY)
    merged = check_requirement(draft(source_quote="Email only. Keep paper."), NOTES_WITH_KEY, [])
    result = score.compare(needs, [merged], NOTES_WITH_KEY)
    assert len(result.found) == 1 and len(result.missed) == 2


@pytest.mark.parametrize(
    "old, new, message",
    [
        ("QUOTE: faster", "QUOTE: slower", "not in the notes"),
        ("STATUS: ask", "STATUS: maybe", "ready, ask or conflict"),
        ("QUOTE: faster\n", "", "QUOTE"),
    ],
)
def test_answer_key_mistakes_are_explained(old, new, message):
    with pytest.raises(score.AnswerKeyError, match=message):
        score.read_answers(KEY.replace(old, new), NOTES_WITH_KEY)


def test_empty_answer_key_is_allowed():
    assert score.read_answers("# only comments\n", NOTES_WITH_KEY) == []


class FakeOpenAI:
    """Remembers what it was sent, and refuses any model in `retired`."""

    sent: list[dict] = []
    retired: set[str] = set()

    def __init__(self, **_):
        self.chat = self.completions = self

    def parse(self, **request):
        self.sent.append(request)
        if request["model"] in self.retired:
            reply = httpx.Response(404, request=httpx.Request("POST", "https://example.com"))
            raise NotFoundError("retired", response=reply, body=None)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(parsed="ok"))])


@pytest.fixture
def fake_openai(monkeypatch):
    monkeypatch.setattr(analyzer, "load_dotenv", lambda **_: None)
    monkeypatch.setattr(analyzer, "OpenAI", FakeOpenAI)
    monkeypatch.setattr(FakeOpenAI, "sent", [])
    monkeypatch.setattr(FakeOpenAI, "retired", set())
    monkeypatch.setenv("OPENAI_API_KEY", "fake")
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    monkeypatch.delenv("OPENAI_EFFORT", raising=False)
    return FakeOpenAI


def test_only_older_models_get_a_temperature(fake_openai, monkeypatch):
    # Newer models refuse the setting, so sending it would break every analysis.
    for model in ("gpt-4.1", "gpt-6-luna"):
        monkeypatch.setenv("OPENAI_MODEL", model)
        analyzer.ask_ai("prompt", "notes", dict)
    assert fake_openai.sent[0]["temperature"] == 0
    assert "temperature" not in fake_openai.sent[1]
    assert fake_openai.sent[1]["reasoning_effort"] == "low"


def test_backup_model_answers_when_the_main_one_is_retired(fake_openai):
    fake_openai.retired = {analyzer.MODEL}
    assert analyzer.ask_ai("prompt", "notes", dict) == "ok"
    assert [r["model"] for r in fake_openai.sent] == [analyzer.MODEL, analyzer.BACKUP_MODEL]


def test_a_model_chosen_on_purpose_is_never_swapped(fake_openai, monkeypatch):
    monkeypatch.setenv("OPENAI_MODEL", "gpt-old")
    fake_openai.retired = {"gpt-old"}
    with pytest.raises(analyzer.AIFailedError):
        analyzer.ask_ai("prompt", "notes", dict)
    assert len(fake_openai.sent) == 1
