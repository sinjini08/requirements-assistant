"""The saved example. It opens instantly, with no AI call and no database."""

import json
from datetime import datetime
from pathlib import Path

from app.models import AnalysisRow, RequirementRow
from app.schemas import Analysis

FILE = Path(__file__).parent / "example.json"


def load_example(number: int) -> Analysis | None:
    """Round 1 is the sample notes. Round 2 is the same notes after the sample replies."""
    saved = json.loads(FILE.read_text())
    if not 1 <= number <= len(saved["rounds"]):
        return None
    this = saved["rounds"][number - 1]
    row = AnalysisRow(  # built like a database row so it gets the same counts, but never saved
        id=0,
        created_at=datetime.fromisoformat(saved["created_at"]),
        notes=saved["notes"],
        replies=this["replies"],
        conflicts=this["conflicts"],
        good_to_know=saved["good_to_know"],
        requirements=[RequirementRow(**r) for r in this["requirements"]],
    )
    return Analysis.model_validate(row)
