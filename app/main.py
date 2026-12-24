"""The web server. Every URL the app answers is defined in this file."""

import logging
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from app.analyzer import AIFailedError, MissingKeyError, analyze_notes, read_replies
from app.database import MissingDatabaseError, get_db
from app.example import load_example
from app.limits import ai_allowance, can_see, network_of, remember_visitor, visitor_of
from app.models import AnalysisRow, RequirementRow
from app.rounds import apply_replies, describe_for_ai
from app.schemas import Analysis, AnalysisIn, AnalysisSummary, NotesIn, RepliesIn
from app.tidy import finish

MAX_LENGTH = 6_000  # characters, roughly 1,000 words. Keeps each AI call cheap.

logger = logging.getLogger("uvicorn.error")
app = FastAPI(title="Requirements Assistant")


@app.exception_handler(MissingDatabaseError)
def missing_database(request, error):
    return JSONResponse({"detail": str(error)}, 503)


@app.exception_handler(SQLAlchemyError)
def database_failed(request, error):
    # Log only the kind of error: the full text can include the client's notes.
    logger.error("Database call failed: %s", type(error).__name__)
    return JSONResponse({"detail": "Could not reach the database. Check DATABASE_URL and try again."}, 503)


@app.get("/health")
def health():
    """Tells us (and later, the cloud host) that the app is running."""
    return {"status": "ok"}


def clean(text: str, name: str) -> str:
    text = text.replace("\x00", "").strip()  # PostgreSQL cannot store the \x00 character
    if not text:
        raise HTTPException(400, f"The {name} are empty. Paste some {name} first.")
    if len(text) > MAX_LENGTH:
        raise HTTPException(400, f"The {name} are too long. The limit is {MAX_LENGTH:,} characters.")
    return text


@app.exception_handler(MissingKeyError)
def missing_key(request, error):
    return JSONResponse({"detail": str(error)}, 503)


@app.exception_handler(AIFailedError)
def ai_failed(request, error):
    logger.error("AI call failed: %r", error.__cause__)  # the real reason, for debugging
    return JSONResponse({"detail": str(error)}, 502)


def find_analysis(analysis_id: int, request: Request, db: Session) -> AnalysisRow:
    row = db.get(AnalysisRow, analysis_id)
    if row is None or not can_see(row, visitor_of(request)):
        raise HTTPException(404, "There is no analysis with that number.")
    return row


def save(db: Session, requirements, conflicts, **details) -> Analysis:
    row = AnalysisRow(
        conflicts=[c.model_dump() for c in conflicts],
        requirements=[RequirementRow(**r.model_dump()) for r in requirements],
        **details,
    )
    db.add(row)
    db.commit()  # saves the analysis and all its requirements together, or nothing at all
    return Analysis.model_validate(row)


@app.post("/analyses", status_code=201)
def create_analysis(body: NotesIn, request: Request, response: Response, db: Session = Depends(get_db)) -> Analysis:
    """Notes in, checked and saved requirements out."""
    notes = clean(body.notes, "notes")
    visitor = remember_visitor(request, response)
    with ai_allowance(db, visitor, network_of(request)):
        db.rollback()  # hand the connection back while we wait for the AI
        requirements, conflicts, background = finish(analyze_notes(notes), notes)
    return save(db, requirements, conflicts, good_to_know=background, notes=notes, visitor=visitor)


def next_round(before: Analysis, previous_id: int | None, body: RepliesIn, request, response, db) -> Analysis:
    replies = clean(body.replies, "replies")
    base = AnalysisIn(requirements=before.requirements, conflicts=before.conflicts)
    visitor = remember_visitor(request, response)
    with ai_allowance(db, visitor, network_of(request)):
        db.rollback()  # hand the connection back while we wait for the AI
        result = read_replies(describe_for_ai(base, replies))
    requirements, conflicts = apply_replies(base, replies, result)
    return save(
        db,
        requirements,
        conflicts,
        good_to_know=before.good_to_know,
        notes=before.notes,
        replies=replies,
        previous_id=previous_id,
        visitor=visitor,
    )


@app.post("/analyses/{analysis_id}/replies", status_code=201)
def add_replies(
    analysis_id: int, body: RepliesIn, request: Request, response: Response, db: Session = Depends(get_db)
) -> Analysis:
    """Client replies in, a new round out. The earlier round is kept as it was."""
    before = Analysis.model_validate(find_analysis(analysis_id, request, db))
    return next_round(before, analysis_id, body, request, response, db)


@app.get("/example/{number}")
def get_example(number: int) -> Analysis:
    """The saved example. Uses no AI and no database, so it works even when a limit is reached."""
    example = load_example(number)
    if example is None:
        raise HTTPException(404, "There is no saved example with that number.")
    return example


@app.post("/example/{number}/replies", status_code=201)
def add_example_replies(
    number: int, body: RepliesIn, request: Request, response: Response, db: Session = Depends(get_db)
) -> Analysis:
    """Lets a visitor try their own replies on the example. The result is saved as theirs."""
    return next_round(get_example(number), None, body, request, response, db)


@app.get("/analyses")
def list_analyses(request: Request, db: Session = Depends(get_db)) -> list[AnalysisSummary]:
    """This visitor's 50 most recent analyses, newest first."""
    visitor = visitor_of(request)
    if not visitor:
        return []
    query = (
        select(AnalysisRow)
        .where(AnalysisRow.visitor == visitor)
        .options(selectinload(AnalysisRow.requirements))  # fetch the requirements in one go
        .order_by(AnalysisRow.id.desc())
        .limit(50)
    )
    return [AnalysisSummary.model_validate(row) for row in db.scalars(query)]


@app.get("/analyses/{analysis_id}")
def get_analysis(analysis_id: int, request: Request, db: Session = Depends(get_db)) -> Analysis:
    return Analysis.model_validate(find_analysis(analysis_id, request, db))


# The web page. This comes last so it doesn't hide the addresses above.
HERE = Path(__file__).parent
app.mount("/samples", StaticFiles(directory=HERE.parent / "samples"))
app.mount("/", StaticFiles(directory=HERE / "static", html=True))
