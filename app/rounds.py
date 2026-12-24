"""Applies the client's replies to an earlier analysis.

The AI only suggests which open questions were answered. The rules here decide:
nothing closes, changes or is dropped unless the client's own words back it up.
"""

import re
from dataclasses import dataclass

from app.checks import check_requirement, find_span, find_vague_words, quotes_of
from app.schemas import AnalysisIn, Answer, CheckedRequirement, Conflict, RepliesResult

HAS_NUMBER = re.compile(r"\d|\b(one|two|three|four|five|six|seven|eight|nine|ten|twelve|half)\b", re.IGNORECASE)


@dataclass
class OpenItem:
    """Something the client still has to settle: a question or a conflict."""

    text: str
    requirements: list[int]  # positions of the requirements it belongs to
    conflict: Conflict | None = None


def list_open_items(requirements: list[CheckedRequirement], conflicts: list[Conflict]) -> list[OpenItem]:
    """Conflicts first, then questions. The message we send the client uses the same numbers."""
    items = []
    for conflict in conflicts:
        involved = [i for i, r in enumerate(requirements) if r.title in conflict.requirement_titles]
        question = conflict.question or "Which of these is right?"
        items.append(OpenItem(f"{conflict.explanation} {question}", involved, conflict))
    for i, requirement in enumerate(requirements):
        items += [OpenItem(question, [i]) for question in requirement.questions]
    return items


def describe_for_ai(analysis: AnalysisIn, replies: str) -> str:
    """Everything the AI needs to match replies to open items."""
    lines = ["REQUIREMENTS SO FAR"]
    for number, r in enumerate(analysis.requirements, start=1):
        dropped = " (dropped by the client earlier)" if r.dropped else ""
        quotes = " / ".join(quotes_of(r))  # includes merged lines, so replies about them are matched
        lines.append(f"{number}. {r.title}{dropped}: {r.description} Client's words: {quotes}")
    lines.append("\nOPEN ITEMS")
    for number, item in enumerate(list_open_items(analysis.requirements, analysis.conflicts), start=1):
        about = ", ".join(str(i + 1) for i in item.requirements)
        lines.append(f"{number}. (about requirement {about}) {item.text}")
    lines += ["\nCLIENT REPLIES", replies]
    return "\n".join(lines)


def apply_replies(
    analysis: AnalysisIn, replies: str, result: RepliesResult
) -> tuple[list[CheckedRequirement], list[Conflict]]:
    requirements = [r.model_copy(deep=True) for r in analysis.requirements]
    conflicts = [c.model_copy(deep=True) for c in analysis.conflicts]
    items = list_open_items(analysis.requirements, conflicts)

    def is_real(quote: str) -> bool:
        return find_span(quote, replies) is not None

    # 1. Close the questions and conflicts the client really answered.
    for answer in result.answers:
        if not 1 <= answer.item_number <= len(items) or not is_real(answer.quote):
            continue
        item = items[answer.item_number - 1]
        follow_up = answer.follow_up
        vague = find_vague_words(answer.quote)
        # "Soon" is not an answer. "Soon, within 2 days" is.
        if not follow_up and vague and not HAS_NUMBER.search(answer.quote):
            follow_up = f'You answered "{answer.quote}" Which number, date or choice should we use for "{vague[0]}"?'

        for i in item.requirements:
            r = requirements[i]
            saved = Answer(question=item.text, quote=answer.quote)
            if saved not in r.answers:
                r.answers.append(saved)
            if item.conflict is None and item.text in r.questions:
                r.questions.remove(item.text)
            if follow_up and not item.conflict and follow_up not in r.questions:
                r.questions.append(follow_up)
        if item.conflict in conflicts and not follow_up:
            conflicts.remove(item.conflict)

    # 2. Rewrite or drop requirements, again only with the client's words as proof.
    for update in result.updates:
        if not 1 <= update.requirement_number <= len(requirements) or not is_real(update.quote):
            continue
        r = requirements[update.requirement_number - 1]
        for conflict in conflicts:  # conflicts refer to requirements by title, so rename there too
            conflict.requirement_titles = [update.title if t == r.title else t for t in conflict.requirement_titles]
        r.title = update.title
        r.description = update.description
        r.test = update.test
        r.dropped = update.dropped
        if not any(a.quote == update.quote for a in r.answers):
            r.answers.append(Answer(question="Change from the client", quote=update.quote))

    # A requirement the client is still deciding on is not ready, even if it was before.
    for hold in result.on_hold:
        if not 1 <= hold.requirement_number <= len(requirements) or not is_real(hold.quote):
            continue
        r = requirements[hold.requirement_number - 1]
        if not r.questions:  # an open question already keeps it from being ready
            r.questions.append(hold.question)
            r.answers.append(Answer(question="Still being decided", quote=hold.quote))

    # 3. Add anything new the client asked for, checked by the same rules as the first round.
    known = {r.title for r in requirements}
    requirements += [check_requirement(d, replies, []) for d in result.new_requirements if d.title not in known]
    titles = {r.title for r in requirements if not r.dropped}
    conflicts += [c for c in result.new_conflicts if len(titles.intersection(c.requirement_titles)) >= 2]

    # 4. Work out again what is ready.
    for r in requirements:
        if r.dropped:
            r.questions = []
        r.has_conflict = any(r.title in c.requirement_titles for c in conflicts)
        if r.has_conflict:
            r.test = None
        r.ready = r.source_found and not r.questions and not r.has_conflict and not r.dropped
    return requirements, conflicts
