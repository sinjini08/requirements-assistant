"""Runs the 401(k) sample through the real AI and saves the result as the example on the site.

    .venv/bin/python make_example.py

Run it again whenever the AI instructions change. It makes 3 AI calls.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

from app.analyzer import analyze_notes, read_replies
from app.example import FILE
from app.rounds import apply_replies, describe_for_ai
from app.schemas import AnalysisIn
from app.tidy import finish

SAMPLES = Path(__file__).parent / "samples"
notes = (SAMPLES / "statements_401k.txt").read_text().strip()
replies = (SAMPLES / "statements_401k.replies.txt").read_text().strip()

requirements, conflicts, good_to_know = finish(analyze_notes(notes), notes)
first = AnalysisIn(requirements=requirements, conflicts=conflicts)
requirements, conflicts = apply_replies(first, replies, read_replies(describe_for_ai(first, replies)))
second = AnalysisIn(requirements=requirements, conflicts=conflicts)

FILE.write_text(
    json.dumps(
        {
            "created_at": datetime.now(timezone.utc).isoformat(),
            "notes": notes,
            "good_to_know": good_to_know,
            "rounds": [first.model_dump() | {"replies": None}, second.model_dump() | {"replies": replies}],
        },
        indent=2,
        ensure_ascii=False,
    )
    + "\n"
)
print(f"Saved {FILE.name}: {len(first.requirements)} requirements, then {len(second.requirements)} after replies.")
