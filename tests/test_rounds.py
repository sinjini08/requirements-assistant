"""Checks the rules for client replies. The AI's suggestions are faked."""

from app import main
from app.rounds import apply_replies, describe_for_ai, list_open_items
from app.schemas import AnalysisIn, AnsweredItem, Conflict, OnHold, RepliesResult, RequirementUpdate
from tests.test_app import NOTES, client, draft, temporary_database  # noqa: F401
from app.checks import check_requirement
from app.schemas import AIResult

CLASH = Conflict(requirement_titles=["Email", "Paper"], explanation="Both cannot happen.")


def start():
    """Item 1 is the conflict, item 2 is about speed, item 3 is about storage."""
    drafts = [
        draft(title="Email"),
        draft(title="Paper"),
        draft(title="Speed", questions=["How fast?"]),
        draft(title="Storage", questions=["Where?"]),
    ]
    return AnalysisIn(requirements=[check_requirement(d, NOTES, [CLASH]) for d in drafts], conflicts=[CLASH])


def reply(**parts):
    empty = dict(answers=[], on_hold=[], updates=[], new_requirements=[], new_conflicts=[])
    return RepliesResult(**(empty | parts))


def answer(number, quote, follow_up=None):
    return AnsweredItem(item_number=number, quote=quote, follow_up=follow_up)


TITLES = ["Email", "Paper", "Speed", "Storage"]


def update(number, quote, **changes):
    data = dict(requirement_number=number, quote=quote, title=TITLES[number - 1], description="New text", test="Try it", dropped=False)
    return RequirementUpdate(**(data | changes))


def by_title(requirements):
    return {r.title: r for r in requirements}


def test_open_items_are_numbered_conflicts_first():
    before = start()
    texts = [i.text for i in list_open_items(before.requirements, before.conflicts)]
    assert "Both cannot happen" in texts[0] and texts[1:] == ["How fast?", "Where?"]
    assert "2. (about requirement 3) How fast?" in describe_for_ai(before, "x")
    before.requirements[0].more_quotes = ["Make it clearer"]
    assert "Make it clearer" in describe_for_ai(before, "x")


def test_answered_question_makes_it_ready_and_keeps_the_proof():
    after = by_title(apply_replies(start(), "Within 2 days.", reply(answers=[answer(2, "Within 2 days.")]))[0])
    assert after["Speed"].ready and after["Speed"].answers[0].quote == "Within 2 days."
    assert after["Storage"].questions == ["Where?"] and not after["Storage"].ready


def test_made_up_answers_and_updates_are_ignored():
    before = start()
    fake = reply(answers=[answer(2, "Within 2 days"), answer(1, "Email wins"), answer(99, "Hello")],
                 updates=[update(3, "Within 2 days"), update(4, "Cancel it", dropped=True)])
    requirements, conflicts = apply_replies(before, "Hello, we will look at this.", fake)
    assert requirements == before.requirements and conflicts == before.conflicts


def test_vague_answer_becomes_a_new_question():
    after = by_title(apply_replies(start(), "As soon as you can.", reply(answers=[answer(2, "As soon as you can.")]))[0])
    assert not after["Speed"].ready and '"soon"' in after["Speed"].questions[0]


def test_reply_that_puts_something_on_hold_stops_it_being_ready():
    before = start()
    before.requirements[3].questions = []
    before.requirements[3].ready = True
    fake = reply(on_hold=[
        OnHold(requirement_number=4, quote="Legal is checking", question="When will legal be done?"),
        OnHold(requirement_number=1, quote="Never said this", question="Made up?"),
    ])
    after = by_title(apply_replies(before, "Legal is checking", fake)[0])
    assert after["Storage"].questions == ["When will legal be done?"] and not after["Storage"].ready
    assert after["Email"].questions == []


def test_partial_answer_leaves_the_follow_up_open():
    fake = reply(answers=[answer(2, "Checking with Dana", "What did Dana say?")])
    after = by_title(apply_replies(start(), "Checking with Dana", fake)[0])
    assert after["Speed"].questions == ["What did Dana say?"]


def test_settled_conflict_clears_both_sides():
    text = "Go with email. Forget paper."
    fake = reply(answers=[answer(1, text)], updates=[update(2, "Forget paper.", dropped=True)])
    requirements, conflicts = apply_replies(start(), text, fake)
    after = by_title(requirements)
    assert conflicts == [] and after["Email"].ready
    assert after["Paper"].dropped and not after["Paper"].ready


def test_unsettled_conflict_stays():
    fake = reply(answers=[answer(1, "We will discuss it", "Which one?")])
    requirements, conflicts = apply_replies(start(), "We will discuss it", fake)
    assert conflicts == [CLASH] and requirements[0].has_conflict


def test_new_requirement_is_checked_against_the_replies():
    fake = reply(new_requirements=[draft(title="Real", source_quote="Add a logo"), draft(title="Fake", source_quote="Add a boat")])
    after = by_title(apply_replies(start(), "Add a logo.", fake)[0])
    assert after["Real"].ready and not after["Fake"].source_found


def test_new_round_is_saved_and_the_old_one_is_unchanged(monkeypatch):
    first_ai = AIResult(requirements=[draft(title="Speed", questions=["How fast?"])], conflicts=[])
    monkeypatch.setattr(main, "analyze_notes", lambda notes: first_ai)
    monkeypatch.setattr(main, "read_replies", lambda text: reply(answers=[answer(1, "2 days")]))
    first = client.post("/analyses", json={"notes": NOTES}).json()
    second = client.post(f"/analyses/{first['id']}/replies", json={"replies": "2 days"})
    assert second.status_code == 201
    second = second.json()
    assert (first["ready_count"], second["ready_count"]) == (0, 1)
    assert second["previous_id"] == first["id"] and second["open_items"] == []
    assert client.get(f"/analyses/{first['id']}").json() == first
    assert client.get(f"/analyses/{second['id']}").json() == second


def test_reply_errors(monkeypatch):
    assert client.post("/analyses/999/replies", json={"replies": "hi"}).status_code == 404
    monkeypatch.setattr(main, "analyze_notes", lambda notes: AIResult(requirements=[draft()], conflicts=[]))
    number = client.post("/analyses", json={"notes": NOTES}).json()["id"]
    assert client.post(f"/analyses/{number}/replies", json={"replies": "  "}).status_code == 400


def test_a_contradiction_counts_once(monkeypatch):
    ai = AIResult(requirements=[draft(title="Email"), draft(title="Paper"), draft(title="Other")], conflicts=[CLASH])
    monkeypatch.setattr(main, "analyze_notes", lambda notes: ai)
    result = client.post("/analyses", json={"notes": NOTES}).json()
    assert (result["ready_count"], result["total_count"]) == (1, 2)


def test_renaming_a_requirement_keeps_its_open_conflict():
    fake = reply(updates=[update(1, "Email by default", title="Email by default")])
    requirements, conflicts = apply_replies(start(), "Email by default", fake)
    assert requirements[0].test is None  # no test until the conflict is settled
    assert requirements[0].title == "Email by default" and requirements[0].has_conflict
    assert "Email by default" in conflicts[0].requirement_titles
