"""The shapes of our data: what comes in, what the AI returns, what we send back."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class NotesIn(BaseModel):
    """What the user sends us."""

    notes: str


class RepliesIn(BaseModel):
    """The client's answers to the open questions."""

    replies: str


class DraftRequirement(BaseModel):
    """One requirement as the AI wrote it, before our own rules check it."""

    title: str
    description: str  # empty when the title and quotes already say it all
    source_quote: str  # copied word for word from the notes
    test: str | None  # how to prove it works, or None if it is too unclear to test
    minor_questions: list[str]  # small details that can be settled while building
    questions: list[str]  # what we must ask the client before building, most important first
    dependencies: list[str]  # what this relies on, such as a data feed or an approval


class DraftConflict(BaseModel):
    """Two or more requirements that cannot all be true as written."""

    requirement_titles: list[str]
    explanation: str


class Conflict(DraftConflict):
    """A conflict after tidying."""

    question: str | None = None  # the one question that settles it. Older analyses have none.


class AIResult(BaseModel):
    """The full reply we require from the AI."""

    requirements: list[DraftRequirement]
    # Listed last on purpose: the AI has to write every requirement before it compares them.
    conflicts: list[DraftConflict]


class Edit(BaseModel):
    """Suggested wording for one requirement."""

    requirement_number: int
    explained_by: int | None  # another requirement that says exactly how to meet this vague one
    is_background: bool  # describes how things are today, and asks for nothing
    title: str
    description: str
    questions: list[str]
    test: str | None


class ConflictEdit(BaseModel):
    conflict_number: int
    explanation: str
    question: str


class Fact(BaseModel):
    quote: str  # copied word for word from the notes
    requirement_number: int | None  # the requirement it explains or could hold up


class TidyResult(BaseModel):
    """The full reply we require from the AI when it tidies the wording."""

    edits: list[Edit]
    conflicts: list[ConflictEdit]
    good_to_know: list[Fact]


class AnsweredItem(BaseModel):
    """The AI's suggestion that the client answered one open item."""

    item_number: int
    quote: str  # copied word for word from the replies
    follow_up: str | None  # what is still missing, or None if fully answered


class RequirementUpdate(BaseModel):
    """The AI's suggestion for how a requirement should now read."""

    requirement_number: int
    quote: str  # the client's words that justify the change
    title: str
    description: str
    test: str | None
    dropped: bool  # the client no longer wants it


class OnHold(BaseModel):
    """Something the client says is still being checked or decided."""

    requirement_number: int
    quote: str
    question: str


class RepliesResult(BaseModel):
    """The full reply we require from the AI in a second round."""

    answers: list[AnsweredItem]
    on_hold: list[OnHold]
    updates: list[RequirementUpdate]
    new_requirements: list[DraftRequirement]
    new_conflicts: list[Conflict]


class Answer(BaseModel):
    """What the client said about one question. Kept so every decision can be traced."""

    question: str
    quote: str


class CheckedRequirement(DraftRequirement):
    """A requirement after our fixed rules have looked at it."""

    model_config = ConfigDict(from_attributes=True)

    more_quotes: list[str] = []  # other lines about the same need, merged into this one
    source_found: bool  # does the quote really appear in the notes?
    vague_words: list[str]
    has_conflict: bool
    ready: bool  # clear enough to hand to a developer?
    answers: list[Answer] = []
    dropped: bool = False


class AnalysisIn(BaseModel):
    """The parts of a saved analysis that a new round builds on."""

    model_config = ConfigDict(from_attributes=True)

    requirements: list[CheckedRequirement]
    conflicts: list[Conflict]


class AnalysisSummary(BaseModel):
    """One line in the list of past analyses."""

    model_config = ConfigDict(from_attributes=True)  # lets us build this from a database row

    id: int
    created_at: datetime
    ready_count: int
    total_count: int
    previous_id: int | None  # set when this is a later round, after client replies


class Analysis(AnalysisSummary):
    """One analysis in full."""

    notes: str
    requirements: list[CheckedRequirement]
    conflicts: list[Conflict]
    good_to_know: list[str]
    replies: str | None
    open_items: list[str]  # what to ask the client, in order
    skipped_lines: list[str]  # vague sentences that no requirement covers
