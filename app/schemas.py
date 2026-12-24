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
    description: str
    source_quote: str  # copied word for word from the notes
    test: str | None  # how to prove it works, or None if it is too unclear to test
    minor_questions: list[str]  # small details that can be settled while building
    questions: list[str]  # what we must ask the client before building
    dependencies: list[str]  # what this relies on, such as a data feed or an approval


class Conflict(BaseModel):
    """Two or more requirements that cannot all be true as written."""

    requirement_titles: list[str]
    explanation: str


class AIResult(BaseModel):
    """The full reply we require from the AI."""

    requirements: list[DraftRequirement]
    # Listed last on purpose: the AI has to write every requirement before it compares them.
    conflicts: list[Conflict]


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


class RepliesResult(BaseModel):
    """The full reply we require from the AI in a second round."""

    answers: list[AnsweredItem]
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
    replies: str | None
    open_items: list[str]  # what to ask the client, in order
    skipped_lines: list[str]  # vague sentences that no requirement covers
