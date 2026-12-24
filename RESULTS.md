# Results

## Baseline, clinic_reminders (2026-12-23, gpt-4.1, 3 runs)

The answer key was finished before the AI saw these notes.

| | Result |
|---|---|
| Needs found | 8 of 8, in all 3 runs |
| Status right | 5 of 8, in all 3 runs |
| Extra requirements | 0 |

All three wrong statuses were the same mistake: the app said "ready" where the person had a question.

- Cancelling by text: no deadline for cancelling was given.
- Message content: whether to include the cancellation policy or who the appointment is with.
- Phone call for people who opt out: when to call, and how the preference is known.

The vague word rule also asked what "a lot" means in "a lot of their patients". That question isn't useful.

## Baseline, portfolio_rebalancing (2026-12-23, gpt-4.1, 3 runs)

The answer key was finished before the AI saw these notes.

| | Result |
|---|---|
| Needs found | 6 of 7, in all 3 runs |
| Status right, of the 6 found | 5, 5 and 4 |
| Extra requirements | 0 |

- **Worst mistake, in all 3 runs:** Tom wants automatic trades and Ruth wants approval first. The AI
  left Tom's request out of the list and decided that Ruth "overrides" him. That is the client's decision.
- In 2 of 3 runs it blamed the conflict on the nightly check, which is not part of it.
- In 2 of 3 runs it asked which columns the CSV file needs. The answer key calls that need ready,
  but the question is a fair one.
- The vague word rule asked what "some" means in "some clients". That question isn't useful.

## Limits of these scores

- The answer keys come from one careful person, not a working analyst.
- That person had the finance terms explained while writing the rebalancing key.
- "Found" means the AI quoted the same place in the notes. It does not judge how good its questions are.

## After the fixes (2026-12-23, gpt-4.1, 5 runs of each version, both samples)

| | Before | After |
|---|---|---|
| Needs found | 70 of 75 (93%) | 75 of 75 (100%) |
| Status right, of those found | 46 of 70 (66%) | 56 of 75 (75%) |
| **Too sure:** said ready when the person had a question | 13 of 70 (19%) | 4 of 75 (5%) |
| Too cautious: asked when the person said ready | 6 of 70 (9%) | 15 of 75 (20%) |

By sample, status right went from 25 to 22 of 40 on the clinic notes, and from 21 of 30 to 34 of 35
on the rebalancing notes.

What changed:

1. The AI sorts gaps into must-ask questions and small details. Only must-ask questions stop a need being ready.
2. When people disagree, it lists both requests and never picks a winner.
3. "Some" and "a lot" no longer count as vague words.

What to keep in mind:

- The trade-off was deliberate. A needless question costs an email. A wrong guess gets built.
- Both samples were used to find these problems, so the "after" numbers are not a test on unseen
  notes. That needs new notes that nobody has tuned against.
- Some of the "too cautious" questions are fair, such as what counts as a missed appointment.

## Shorter wording, merging and "Good to know" (2026-12-24, gpt-4.1, 5 runs, all three samples)

**First try, rejected.** Asking one AI call to judge, merge and write short lines made it judge worse.
On the clinic notes, "too sure" went from 3 of 40 to 12 of 40.

**What shipped.** Two calls. The first is unchanged and decides what is ready. The second only tidies
the wording, and fixed rules in `app/tidy.py` limit what it can change. Both versions were scored on
the same first answers, so the difference is not luck.

| | Before | After |
|---|---|---|
| Needs found | 105 of 105 | 105 of 105 |
| Status right | 83 of 105 (79%) | 83 of 105 (79%) |
| Too sure | 7 of 105 (7%) | 7 of 105 (7%) |
| Too cautious | 15 of 105 (14%) | 15 of 105 (14%) |
| Extra requirements | 5 | 0 |

By sample, status right was 20 of 40 (clinic), 33 of 35 (rebalancing) and 30 of 30 (401(k)).

What still goes wrong:

- 20 of 105 titles were longer than the 6 words asked for, mostly by one or two.
- In 2 of 5 rebalancing runs, Tom's request was titled "Execute trades automatically after approval".
  Tom never mentioned approval. The page shows Tom's own words beside Ruth's, so the clash is still clear.
- The clinic notes are still the weak spot, with about half the statuses right.
- All three samples were used while making changes, so none of this is a test on unseen notes.
- The author's 401(k) statuses were written after seeing the app's output for those notes, so that
  perfect score is weaker evidence than the other two.

## Choosing a replacement model (2026-12-24, 3 runs of each sample)

OpenAI retires gpt-4.1 on January 14, 2027, so the possible replacements were scored before it goes.

| | gpt-4.1 | gpt-6-luna, low effort | gpt-6-luna, default effort | gpt-6-sol, low effort | gpt-6.1-sol, low effort |
|---|---|---|---|---|---|
| Needs found | 63 of 63 | 63 of 63 | 62 of 63 | 63 of 63 | 63 of 63 |
| Status right | 79% | 79% | 77% | 78% | 67% |
| Too sure | 6% | 10% | 10% | 10% | 10% |
| Seconds per analysis | 8 | 16 | 30 | 13 | 38 |

**Decision:** keep gpt-4.1 while it lasts, because it is the fastest and the least often too sure. When it
is retired, gpt-6-luna on low effort takes over by itself. More thinking made it slower, not better.

**What the scores hide:** on the clinic notes, every newer model said that texting "every patient" clashes
with calling the patients who asked not to be texted. The answer key does not count that as a
conflict, but it is a fair point, and a good question for the client.

**Not scored:** how well each model handles the client replies step.
