"""Checks what the tidying step may and may not change. The AI's suggestions are faked."""

from app import main, tidy
from app.checks import check_requirement
from app.schemas import AIResult, Conflict, ConflictEdit, DraftConflict, Edit, Fact, TidyResult
from app.tidy import apply_tidy
from tests.test_app import client, draft, temporary_database  # noqa: F401

NOTES = "Make it clearer. Every fee on its own line. Send it faster. Email only. Keep paper. We wait for the file."


def need(title, quote, conflicts=(), **changes):
    return check_requirement(draft(title=title, source_quote=quote, **changes), NOTES, list(conflicts))


def edit(number, title="New title", questions=(), **changes):
    data = dict(
        requirement_number=number, title=title, description="", questions=list(questions), test="Check it",
        explained_by=None, is_background=False,
    )
    return Edit(**(data | changes))


def suggest(**parts):
    return TidyResult(**(dict(edits=[], conflicts=[], good_to_know=[]) | parts))


def test_wording_changes_but_questions_cannot_appear_or_vanish():
    before = [need("Clear", "Every fee on its own line."), need("Speed", "Send it faster.", questions=["Fast?"])]
    tidied, _, _ = apply_tidy(before, [], suggest(edits=[edit(1, "Show fees", ["New?"]), edit(2, "Send sooner")]), NOTES)
    assert [r.title for r in tidied] == ["Show fees", "Send sooner"]
    assert [r.questions for r in tidied] == [[], before[1].questions]
    assert [r.ready for r in tidied] == [True, False]


def test_a_vague_line_merges_into_the_clear_one():
    before = [need("Clearer", "Make it clearer."), need("Lines", "Every fee on its own line.")]
    tidied, _, _ = apply_tidy(before, [], suggest(edits=[edit(1, explained_by=2)]), NOTES)
    assert len(tidied) == 1 and tidied[0].ready and tidied[0].more_quotes == ["Make it clearer."]


def test_clear_vague_and_conflicting_needs_are_never_merged_away():
    clash = Conflict(requirement_titles=["Email", "Paper"], explanation="Both cannot happen.")
    before = [
        need("Lines", "Every fee on its own line."),
        need("Speed", "Send it faster."),
        need("Clearer", "Make it clearer."),
        need("Email", "Email only.", [clash]),
        need("Paper", "Keep paper.", [clash]),
    ]
    pairs = [(1, 2), (2, 3), (4, 5), (2, 4), (2, 2), (2, 99)]
    for a, b in pairs:
        tidied, _, _ = apply_tidy(before, [clash], suggest(edits=[edit(a, explained_by=b)]), NOTES)
        assert len(tidied) == 5


def test_only_lines_that_ask_for_nothing_can_become_background():
    wait = "We wait for the file before anything can be made."
    notes = f"{wait} Staff must sign in."
    before = [
        check_requirement(draft(title="Wait", source_quote=wait), notes, []),
        check_requirement(draft(title="Sign in", source_quote="Staff must sign in."), notes, []),
    ]
    both = suggest(edits=[edit(1, "A", is_background=True), edit(2, "B", is_background=True)])
    tidied, _, background = apply_tidy(before, [], both, notes)
    assert [r.title for r in tidied] == ["B"] and background == [wait]


def test_conflicts_follow_renamed_requirements_and_have_no_test():
    clash = Conflict(requirement_titles=["Email", "Paper"], explanation="Long text")
    before = [need("Email", "Email only.", [clash]), need("Paper", "Keep paper.", [clash])]
    changes = suggest(
        edits=[edit(1, "Send by email"), edit(2, "Send by email")],  # the repeated title is refused
        conflicts=[ConflictEdit(conflict_number=1, explanation="Short", question="Ana: email or paper?")],
    )
    tidied, conflicts, _ = apply_tidy(before, [clash], changes, NOTES)
    assert conflicts[0].requirement_titles == ["Send by email", "Paper"] == [r.title for r in tidied]
    assert conflicts[0].question == "Ana: email or paper?"
    assert all(r.has_conflict and r.test is None for r in tidied)


def test_background_must_be_real_relevant_and_not_a_need():
    facts = [
        Fact(quote="We wait for the file.", requirement_number=1),
        Fact(quote="We wait for the bus.", requirement_number=1),  # not in the notes
        Fact(quote="Keep paper.", requirement_number=None),  # affects nothing
        Fact(quote="Send it faster.", requirement_number=1),  # vague, so it may be a need
        Fact(quote="Email only.", requirement_number=1),  # already a requirement
    ]
    _, _, background = apply_tidy([need("Email", "Email only.")], [], suggest(good_to_know=facts), NOTES)
    assert background == ["We wait for the file."]


def test_results_survive_a_failed_tidy_and_background_is_saved(monkeypatch):
    clash = DraftConflict(requirement_titles=["Email", "Paper"], explanation="Both cannot happen.")
    ai = AIResult(
        requirements=[draft(title="Email", source_quote="Email only."), draft(title="Paper", source_quote="Keep paper.")],
        conflicts=[clash],
    )
    monkeypatch.setattr(main, "analyze_notes", lambda notes: ai)
    plain = client.post("/analyses", json={"notes": NOTES})
    assert plain.status_code == 201 and plain.json()["good_to_know"] == []

    fact = Fact(quote="We wait for the file.", requirement_number=1)
    monkeypatch.setattr(tidy, "tidy_up", lambda text: suggest(good_to_know=[fact]))
    saved = client.post("/analyses", json={"notes": NOTES}).json()
    assert client.get(f"/analyses/{saved['id']}").json()["good_to_know"] == ["We wait for the file."]
