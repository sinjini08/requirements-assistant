# Requirements Assistant

Turns messy client meeting notes into sourced requirements, tests and open questions.

**Try it:** https://requirements-assistant-production.up.railway.app (choose "Use sample notes")

**How well it works:** see [RESULTS.md](RESULTS.md) for the scores, what went wrong and what was fixed.

```mermaid
flowchart LR
  A[Meeting notes] --> B[AI finds the needs]
  B --> C[Python rules check every quote]
  C --> D[AI shortens the wording]
  D --> E[Python rules accept or refuse]
  E --> F[(PostgreSQL)]
  F --> G[Results page and spreadsheet]
```

The AI suggests. Plain Python decides what counts as ready, so the same input always gets the same decision.

## Run it

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --reload --port 8001
```

Then open http://127.0.0.1:8001

## Use it

1. Copy `.env.example` to `.env` and add your OpenAI key.
2. Open http://127.0.0.1:8001, choose "Use sample notes", or paste your own and choose "Analyze notes".

"Download spreadsheet" saves the results as a CSV file that opens in Excel or Google Sheets.

Or from a second terminal:

```bash
jq -Rs '{notes: .}' samples/statements_401k.txt | curl -s --json @- http://127.0.0.1:8001/analyses | jq
```

## Test the rules (no key needed)

```bash
.venv/bin/python -m pytest
```

Results are saved in PostgreSQL. Put its address in `.env` as `DATABASE_URL`. The app makes its own tables.

| Address | What it does |
|---|---|
| `POST /analyses` | Analyze notes and save the result |
| `POST /analyses/{id}/replies` | Add client replies and save a new round |
| `GET /analyses` | List past analyses |
| `GET /analyses/{id}` | Open one analysis |
| `GET /health` | Check the app is running |

## Score it

Each sample in `samples/` has an answer key, written by a person and not by AI.

```bash
.venv/bin/python score.py
```

It prints how many needs the AI found, whether it judged each one correctly (ready, ask or conflict), and anything extra it added.

To compare models without putting a key on your computer, add `OPENAI_API_KEY` under Settings, Secrets
and variables, Actions. Then open the Actions tab, choose "Score a model" and enter a model name.

## Two AI steps

1. The first call finds the needs, and fixed rules in `app/checks.py` decide what is ready.
2. The second call shortens the wording, merges lines about the same need and picks out background
   facts. Rules in `app/tidy.py` stop it adding or removing questions, or hiding a request.

If the second call fails, the plain result is shown instead.

## Client replies

Paste the client's answers into "Add client replies" to start a new round. The AI suggests what was
answered, and fixed rules in `app/rounds.py` decide: a question closes only if the AI quotes words
that really appear in the replies. Vague answers become new questions. Earlier rounds are kept.

**Known limit:** the rules prove the client said those words, not that the words answer the question.
Each card shows the question next to the client's words so a person can check.

## Running it in public

- There is no login. A random cookie ties each analysis to the browser that made it.
- AI use is capped per browser (6 an hour, 15 a day), per network (20 an hour) and in total (100 a day). See `.env.example` to change the caps.
- GitHub Actions runs the tests, then builds and starts the Docker image, on every push to main.
- Railway is set to wait for those checks, then builds the same Dockerfile and moves traffic over once `/health` answers.

```bash
docker build -t requirements-assistant .
docker run --env-file .env -p 8000:8000 requirements-assistant
```
