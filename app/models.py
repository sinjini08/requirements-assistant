"""The two database tables. One analysis has many requirements."""

from datetime import datetime, timezone

from sqlalchemy import DDL, JSON, DateTime, ForeignKey, Text, event, false
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.checks import find_skipped_lines
from app.rounds import list_open_items
from app.schemas import AnalysisIn


class Base(DeclarativeBase):
    pass


class AnalysisRow(Base):
    __tablename__ = "analyses"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    notes: Mapped[str] = mapped_column(Text)
    conflicts: Mapped[list] = mapped_column(JSON)
    good_to_know: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")
    # Each round of client replies is saved as a new analysis that points back to the one before.
    previous_id: Mapped[int | None] = mapped_column(ForeignKey("analyses.id", ondelete="SET NULL"))
    replies: Mapped[str | None] = mapped_column(Text)
    visitor: Mapped[str | None] = mapped_column(Text, index=True)  # whose browser made it

    requirements: Mapped[list["RequirementRow"]] = relationship(
        cascade="all, delete-orphan", order_by="RequirementRow.id"
    )

    @property
    def total_count(self) -> int:
        """A contradiction counts once, however many requirements it involves."""
        return len(self.conflicts) + sum(not r.dropped and not r.has_conflict for r in self.requirements)

    @property
    def ready_count(self) -> int:
        return sum(r.ready for r in self.requirements)

    @property
    def open_items(self) -> list[str]:
        saved = AnalysisIn.model_validate(self)
        return [item.text for item in list_open_items(saved.requirements, saved.conflicts)]

    @property
    def skipped_lines(self) -> list[str]:
        """Worked out from the notes each time, so it needs no column of its own."""
        return find_skipped_lines(self.notes, [q for r in self.requirements for q in (r.source_quote, *(r.more_quotes or []))])


class RequirementRow(Base):
    __tablename__ = "requirements"

    id: Mapped[int] = mapped_column(primary_key=True)
    # This column links each requirement to its analysis.
    analysis_id: Mapped[int] = mapped_column(ForeignKey("analyses.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    source_quote: Mapped[str] = mapped_column(Text)
    more_quotes: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")
    test: Mapped[str | None] = mapped_column(Text)
    questions: Mapped[list] = mapped_column(JSON)
    minor_questions: Mapped[list] = mapped_column(JSON, server_default="[]")
    dependencies: Mapped[list] = mapped_column(JSON)
    vague_words: Mapped[list] = mapped_column(JSON)
    source_found: Mapped[bool]
    has_conflict: Mapped[bool]
    ready: Mapped[bool]
    answers: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")
    dropped: Mapped[bool] = mapped_column(default=False, server_default=false())


# Supabase also offers a public web API to every table. Turning on row level security
# with no rules closes that door. Our app still works because it owns the tables.
for table in (AnalysisRow.__table__, RequirementRow.__table__):
    event.listen(
        table,
        "after_create",
        DDL(f"ALTER TABLE {table.name} ENABLE ROW LEVEL SECURITY").execute_if(dialect="postgresql"),
    )
