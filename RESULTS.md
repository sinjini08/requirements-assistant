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
