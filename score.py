"""Scores the AI against the answer keys you wrote.

    .venv/bin/python score.py             runs every sample 3 times
    .venv/bin/python score.py --runs 1    quicker and cheaper
    .venv/bin/python score.py --sample clinic_reminders

To score another model, set OPENAI_MODEL in .env, or run the "Score a model" workflow on GitHub.

There is no AI in the scoring itself. A need counts as found when the AI quotes the same
place in the notes that you did, so the same AI output always gets the same score.
"""

import argparse
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from app.analyzer import AIFailedError, MissingKeyError, analyze_notes
from app.checks import find_skipped_lines, find_span, overlap, quotes_of
from app.schemas import CheckedRequirement
from app.tidy import finish

SAMPLES = Path(__file__).parent / "samples"
STATUSES = ("ready", "ask", "conflict")


class AnswerKeyError(Exception):
    """Something in an answer key needs fixing."""


@dataclass
class Need:
    """One need from your answer key."""

    need: str
    quote: str
    status: str
    ask: str = ""


@dataclass
class Result:
    found: list[tuple[Need, CheckedRequirement]]
    missed: list[Need]
    extra: list[CheckedRequirement]
    seconds: float = 0

    @property
    def status_right(self) -> int:
        return sum(need.status == status_of(r) for need, r in self.found)

    @property
    def too_sure(self) -> int:
        """The app said ready, but you had a question. The risky mistake: someone builds a guess."""
        return sum(need.status != "ready" and status_of(r) == "ready" for need, r in self.found)

    @property
    def too_cautious(self) -> int:
        """You said ready, but the app wanted to ask. Safer, but it costs the client's time."""
        return sum(need.status == "ready" and status_of(r) != "ready" for need, r in self.found)


def status_of(r: CheckedRequirement) -> str:
    if r.has_conflict:
        return "conflict"
    return "ready" if r.ready else "ask"


def read_answers(text: str, notes: str) -> list[Need]:
    blocks: list[dict] = []
    for line in text.splitlines():
        match = re.match(r"\s*(NEED|QUOTE|STATUS|ASK)\s*:\s*(.*)", line, re.IGNORECASE)
        if not match:  # comments and blank lines
            if line.strip() and not line.strip().startswith("#"):
                raise AnswerKeyError(f'I don\'t understand this line: "{line.strip()}"')
            continue
        name, value = match[1].lower(), match[2].strip()
        if name == "need":
            blocks.append({})
        if not blocks:
            raise AnswerKeyError("Each block has to start with a NEED line.")
        blocks[-1][name] = value

    for block in blocks:
        for name in ("need", "quote", "status"):
            if not block.get(name):
                raise AnswerKeyError(f'"{block.get("need") or "A block"}" has no {name.upper()}.')
        block["status"] = block["status"].lower()
        if block["status"] not in STATUSES:
            raise AnswerKeyError(f'"{block["need"]}": STATUS must be ready, ask or conflict.')
        if find_span(block["quote"], notes) is None:
            raise AnswerKeyError(f'"{block["need"]}": the QUOTE is not in the notes. Copy it exactly.')
    return [Need(**block) for block in blocks]


def compare(needs: list[Need], requirements: list[CheckedRequirement], notes: str) -> Result:
    """Pair each need with the requirement that quotes the same place. Each is used only once."""
    pairs = []
    for n, need in enumerate(needs):
        for r, requirement in enumerate(requirements):
            place = find_span(need.quote, notes)
            shared = max(overlap(place, find_span(quote, notes)) for quote in quotes_of(requirement))
            if shared:
                pairs.append((shared, n, r))

    matched: dict[int, int] = {}
    for _, n, r in sorted(pairs, key=lambda p: (-p[0], p[1], p[2])):  # biggest overlap first
        if n not in matched and r not in matched.values():
            matched[n] = r
    return Result(
        found=[(need, requirements[matched[n]]) for n, need in enumerate(needs) if n in matched],
        missed=[need for n, need in enumerate(needs) if n not in matched],
        extra=[r for i, r in enumerate(requirements) if i not in matched.values()],
    )


def run_once(needs: list[Need], notes: str) -> tuple[Result, list[str]]:
    start = time.monotonic()
    checked, _, _ = finish(analyze_notes(notes), notes)
    result = compare(needs, checked, notes)
    result.seconds = time.monotonic() - start
    return result, find_skipped_lines(notes, [q for r in checked for q in quotes_of(r)])


def percent(part: int, whole: int) -> str:
    return f"{part} of {whole} ({round(100 * part / whole)}%)" if whole else "none"


def print_run(number: int, result: Result, skipped: list[str], notes: str) -> None:
    total = len(result.found) + len(result.missed)
    print(f"\n  Run {number}: found {len(result.found)} of {total}, status right on {result.status_right}")
    for need in result.missed:
        saved = any(overlap(find_span(need.quote, notes), find_span(line, notes)) for line in skipped)
        note = " (our vague word rule flagged it)" if saved else ""
        print(f"    MISSED        {need.need}{note}")
    for need, r in result.found:
        if need.status != status_of(r):
            print(f"    WRONG STATUS  {need.need}: you said {need.status}, the app said {status_of(r)}")
    for r in result.extra:
        print(f"    EXTRA         {r.title}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Score the AI against your answer keys.")
    parser.add_argument("--runs", type=int, default=3, help="times to run each sample (default 3)")
    parser.add_argument("--sample", default="*", help="score one sample, such as clinic_reminders")
    args = parser.parse_args()
    runs = max(1, args.runs)

    # Read every key first, so a typo is caught before any AI call is paid for.
    samples = {}
    for path in sorted(SAMPLES.glob(f"{args.sample}.answers.txt")):
        name = path.name.removesuffix(".answers.txt")
        notes = (SAMPLES / f"{name}.txt").read_text()
        try:
            needs = read_answers(path.read_text(), notes)
        except AnswerKeyError as error:
            raise SystemExit(f"Please fix samples/{path.name}: {error}")
        if needs:
            samples[name] = (needs, notes)
        else:
            print(f"Skipping {name}: its answer key is empty.")
    if not samples:
        raise SystemExit("Nothing to score yet. Fill in an answer key in the samples folder first.")

    with ThreadPoolExecutor(max_workers=3) as pool:  # a few at a time, to stay quick
        jobs = {name: [pool.submit(run_once, *data) for _ in range(runs)] for name, data in samples.items()}
        try:
            results = {name: [job.result() for job in work] for name, work in jobs.items()}
        except (MissingKeyError, AIFailedError) as error:
            raise SystemExit(f"Could not finish scoring: {error}")

    every_run = []
    for name, outcomes in results.items():
        print(f"\n{name}")
        for number, (result, skipped) in enumerate(outcomes, start=1):
            print_run(number, result, skipped, samples[name][1])
            every_run.append(result)

    found = sum(len(r.found) for r in every_run)
    needed = found + sum(len(r.missed) for r in every_run)
    print(f"\nSCORE for {os.getenv('OPENAI_MODEL') or 'gpt-4.1'} over {len(samples)} sample(s), {runs} run(s) each")
    print(f"  Needs found:   {percent(found, needed)}")
    print(f"  Status right:  {percent(sum(r.status_right for r in every_run), found)} of those found")
    print(f"  Too sure:      {percent(sum(r.too_sure for r in every_run), found)}, said ready when you had a question")
    print(f"  Too cautious:  {percent(sum(r.too_cautious for r in every_run), found)}, asked when you said ready")
    print(f"  Extra:         {sum(len(r.extra) for r in every_run)} requirement(s) not in your keys")
    print(f"  Time:          {sum(r.seconds for r in every_run) / len(every_run):.0f} seconds per analysis")


if __name__ == "__main__":
    main()
