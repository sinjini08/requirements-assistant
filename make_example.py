"""Runs the 401(k) sample through the real AI and saves the result as the example on the site.

    .venv/bin/python make_example.py

Run it again whenever the AI instructions change. It makes 2 AI calls.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

from app.analyzer import analyze_notes, read_replies
from app.checks import check_requirement
from app.example import FILE
from app.rounds import apply_replies, describe_for_ai
from app.schemas import AnalysisIn

SAMPLES = Path(__file__).parent / "samples"
notes = (SAMPLES / "statements_401k.txt").read_text().strip()
replies = (SAMPLES / "statements_401k.replies.txt").read_text().strip()

found = analyze_notes(notes)
first = AnalysisIn(
    requirements=[check_requirement(d, notes, found.conflicts) for d in found.requirements],
    conflicts=found.conflicts,
)
requirements, conflicts = apply_replies(first, replies, read_replies(describe_for_ai(first, replies)))
second = AnalysisIn(requirements=requirements, conflicts=conflicts)

FILE.write_text(
    json.dumps(
        {
            "created_at": datetime.now(timezone.utc).isoformat(),
            "notes": notes,
            "rounds": [first.model_dump() | {"replies": None}, second.model_dump() | {"replies": replies}],
        },
        indent=2,
        ensure_ascii=False,
    )
    + "\n"
)
print(f"Saved {FILE.name}: {len(first.requirements)} requirements, then {len(second.requirements)} after replies.")
