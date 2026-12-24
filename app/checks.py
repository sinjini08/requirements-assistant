"""Fixed rules in plain Python. No AI here, so the same input always gives the same answer."""

import re

from app.schemas import CheckedRequirement, Conflict, DraftRequirement

# Words that sound clear but mean something different to everyone.
# This list is yours to edit. "Some" and "a lot" were removed: in real notes they mostly
# describe the background ("a lot of our patients"), so they led to pointless questions.
VAGUE_WORDS = [
    "fast", "faster", "quick", "quickly", "quicker", "soon", "sooner",
    "easy", "easier", "simple", "simpler", "clear", "clearer",
    "better", "improve", "improved", "modern", "user-friendly", "intuitive",
    "efficient", "flexible", "secure", "robust", "seamless",
    "often", "sometimes", "usually", "too long", "too far", "too many", "as needed", "etc",
]


def normalize(text: str) -> str:
    """Ignore differences that don't matter: capitals, curly quotes and extra spaces."""
    text = text.lower()
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    return " ".join(text.split())


def find_span(quote: str, notes: str) -> tuple[int, int] | None:
    """Where a quote starts and ends in the normalized notes, or None if it isn't there."""
    quote = normalize(quote).strip("\"'. ")
    start = normalize(notes).find(quote)
    if not quote or start == -1:
        return None
    return start, start + len(quote)


def overlap(a: tuple[int, int] | None, b: tuple[int, int] | None) -> int:
    """How many characters two spans share."""
    if a is None or b is None:
        return 0
    return max(0, min(a[1], b[1]) - max(a[0], b[0]))


def find_vague_words(text: str) -> list[str]:
    """Match whole words only, so 'fast' is not found inside 'breakfast'."""
    text = normalize(text)
    return [w for w in VAGUE_WORDS if re.search(rf"\b{re.escape(w)}\b", text)]


def quotes_of(requirement: CheckedRequirement) -> list[str]:
    return [requirement.source_quote, *requirement.more_quotes]


def check_requirement(draft: DraftRequirement, notes: str, conflicts: list[Conflict]) -> CheckedRequirement:
    source_found = find_span(draft.source_quote, notes) is not None
    vague_words = find_vague_words(draft.source_quote)

    # Our rule: a vague word always becomes a question, even if the AI missed it.
    questions = list(draft.questions)
    for word in vague_words:
        if not any(word in find_vague_words(q) for q in questions):
            questions.append(f'What exactly does "{word}" mean here? How would we measure it?')

    has_conflict = any(draft.title in c.requirement_titles for c in conflicts)

    data = draft.model_dump()
    data["questions"] = questions
    if has_conflict:
        data["test"] = None  # nothing to test until the client picks a side
    return CheckedRequirement(
        **data,
        source_found=source_found,
        vague_words=vague_words,
        has_conflict=has_conflict,
        ready=source_found and not questions and not has_conflict,
    )


def check_background(facts: list[str], notes: str, requirements: list[CheckedRequirement]) -> list[str]:
    """Keeps only facts that are really in the notes and not already part of a requirement.

    A line with a vague word may hide a need, so it is left out here and find_skipped_lines shows it.
    """
    used = [find_span(quote, notes) for r in requirements for quote in quotes_of(r)]
    kept = []
    for fact in facts:
        span = find_span(fact, notes)
        already = [find_span(k, notes) for k in kept]
        if any(overlap(span, k) for k in already):
            continue
        if span and not find_vague_words(fact) and not any(overlap(span, u) for u in used):
            kept.append(fact)
    return kept


def find_skipped_lines(notes: str, source_quotes: list[str]) -> list[str]:
    """Sentences with a vague word that no requirement quotes, so the AI may have missed a need."""
    used = [find_span(quote, notes) for quote in source_quotes]
    sentences = re.split(r"(?<=[.?!])\s+|\n+", notes)
    return [
        sentence.strip()
        for sentence in sentences
        if find_vague_words(sentence) and not any(overlap(find_span(sentence, notes), u) for u in used)
    ]
