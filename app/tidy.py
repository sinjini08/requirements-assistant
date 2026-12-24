"""Makes the results short and easy to read, without changing what is ready.

A second AI call suggests shorter wording, lines to merge and background facts.
The rules here decide what to accept. If that call fails, the first result is used as it was.
"""

import logging
import re

from app.analyzer import AIFailedError, tidy_up
from app.checks import check_background, check_requirement, find_vague_words
from app.schemas import AIResult, CheckedRequirement, Conflict, TidyResult

ASKS_FOR_SOMETHING = re.compile(
    r"\b(want|wants|wanted|need|needs|needed|must|should|shall|could|asked|asks|require[sd]?|request(s|ed)?|"
    r"would like|has to|have to|please|changed|never|always)\b",
    re.IGNORECASE,
)

logger = logging.getLogger("uvicorn.error")


def finish(result: AIResult, notes: str) -> tuple[list[CheckedRequirement], list[Conflict], list[str]]:
    """Checks the first AI result, tidies it, and returns requirements, conflicts and background facts."""
    conflicts = [Conflict(**c.model_dump()) for c in result.conflicts]
    requirements = [check_requirement(draft, notes, conflicts) for draft in result.requirements]
    if not requirements:
        return [], [], []
    try:
        tidy = tidy_up(describe_for_tidying(notes, requirements, conflicts))
    except AIFailedError as error:
        logger.error("Tidying failed, using the plain result: %r", error.__cause__)
        return requirements, conflicts, []
    return apply_tidy(requirements, conflicts, tidy, notes)


def describe_for_tidying(notes: str, requirements: list[CheckedRequirement], conflicts: list[Conflict]) -> str:
    lines = ["REQUIREMENTS"]
    for number, r in enumerate(requirements, start=1):
        lines += [f"{number}. {r.title}", f'   Quote: "{r.source_quote}"']
        lines += [f"   Question {n}: {q}" for n, q in enumerate(r.questions, start=1)]
        lines.append(f"   Test: {r.test or 'none'}")
    lines.append("\nCONFLICTS")
    for number, c in enumerate(conflicts, start=1):
        lines.append(f"{number}. {' / '.join(c.requirement_titles)}: {c.explanation}")
    return "\n".join(lines + ["\nMEETING NOTES", notes])


def apply_tidy(
    requirements: list[CheckedRequirement], conflicts: list[Conflict], tidy: TidyResult, notes: str
) -> tuple[list[CheckedRequirement], list[Conflict], list[str]]:
    requirements = [r.model_copy(deep=True) for r in requirements]
    conflicts = [c.model_copy(deep=True) for c in conflicts]

    # 1. Better wording. The number of questions must stay the same, so none can appear or vanish.
    for edit in tidy.edits:
        if not 1 <= edit.requirement_number <= len(requirements):
            continue
        r = requirements[edit.requirement_number - 1]
        title = edit.title.strip()
        if title and title not in {other.title for other in requirements}:
            for c in conflicts:  # conflicts refer to requirements by title
                c.requirement_titles = [title if t == r.title else t for t in c.requirement_titles]
            r.title = title
        r.description = edit.description
        if len(edit.questions) == len(r.questions) and all(q.strip() for q in edit.questions):
            r.questions = edit.questions
        if r.test and edit.test:
            r.test = edit.test

    # 2. Clearer conflicts.
    for edit in tidy.conflicts:
        if 1 <= edit.conflict_number <= len(conflicts):
            conflicts[edit.conflict_number - 1].explanation = edit.explanation
            conflicts[edit.conflict_number - 1].question = edit.question

    # 3. Merge a vague line into the clear line that explains it, and move background off the list.
    removed, facts = set(), []
    for edit in tidy.edits:
        this, other = edit.requirement_number - 1, (edit.explained_by or 0) - 1
        if this in removed or not 0 <= this < len(requirements):
            continue
        r = requirements[this]
        if 0 <= other < len(requirements) and other not in removed and can_merge(r, requirements[other]):
            requirements[other].more_quotes.append(r.source_quote)
            removed.add(this)
        elif edit.is_background and can_be_background(r):
            facts.append(r.source_quote)
            removed.add(this)
    requirements = [r for i, r in enumerate(requirements) if i not in removed]

    # 4. A background fact only matters if it affects something on the list.
    facts += [f.quote for f in tidy.good_to_know if f.requirement_number and f.quote not in facts]
    return requirements, conflicts, check_background(facts, notes, requirements)


def can_merge(vague: CheckedRequirement, clear: CheckedRequirement) -> bool:
    """Only a vague line may disappear, and only into a clear one. Neither may be in a conflict."""
    return (
        vague.source_found
        and clear.source_found
        and bool(find_vague_words(vague.source_quote))
        and not find_vague_words(clear.source_quote)
        and not vague.has_conflict
        and not clear.has_conflict
    )


def can_be_background(r: CheckedRequirement) -> bool:
    """A line where someone asks for something always stays on the list, whatever the AI says."""
    return r.source_found and not r.has_conflict and not r.vague_words and not ASKS_FOR_SOMETHING.search(r.source_quote)
