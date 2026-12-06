# Fare Watch Agent

A small AI agent that watches one-way economy fares from Mumbai for five days and opens a GitHub Issue (which GitHub emails to you) when a fare beats your target.

| Route | Target | Dates |
|---|---|---|
| BOM → JFK | under $1,000 | 10 or 11 Jan 2027 |
| BOM → PHL | under $1,200 | 10 or 11 Jan 2027 |

It has a fixed budget of **240 flight lookups** for the whole watch. Claude decides on each run how many to spend and where.

## How it works

```
GitHub Actions (every 2 h, on GitHub's servers)
  └─ python -m agent
       1. guard.py      plain code: stop if 5 days are over or the budget is used up
       2. context.py    builds the "situation" message from data/ files
       3. llm.py        THE AGENT LOOP
                          Claude plans → asks for a tool → tools.py runs it → result goes back → repeat
                          until Claude calls finish_run (max 8 Claude calls per run)
       4. summaries.py  daily summary comment on a GitHub Issue
       5. dashboard/    rebuilds docs/index.html (GitHub Pages)
  └─ commits data/ and docs/ back to the repo
```

**Claude decides; code enforces.** Claude chooses what to search, judges the results, writes alert advice and leaves notes for its next run. Code fetches and saves every price, and enforces all limits: 240 lookups in total, 10 per run, no duplicate alerts, and only allowed routes and dates. Claude never writes prices, so it can't invent one.

**Memory.** Every run starts from nothing. Claude only knows what `context.py` tells it (built from `data/`) and the notes it saved last time in `data/notes.md`.

**If Claude is unavailable** (no key or an API error), `fallback.py` does one rule-based lookup on the route and date checked least recently, and alerts if it's below target.

### Tools Claude can call (`agent/tools.py`)

| Tool | What it does | Uses a lookup? |
|---|---|---|
| `search_flights` | Cheapest 3 fares for one route on one date, via SerpApi (Google Flights) | Yes |
| `get_price_history` | All earlier lookups for a route and date | No |
| `create_alert_issue` | Opens a GitHub Issue for a fare below target. Price, airline and link come from the search; Claude adds advice | No |
| `save_note` | Notes for the next run | No |
| `finish_run` | Ends the run with a one-line summary | No |

## Repo layout

```
.github/workflows/watch.yml   schedule, run, commit
agent/
  main.py          entry point: guard → loop → summaries → dashboard
  guard.py         budget and end-date checks
  context.py       builds Claude's situation message
  llm.py           the agent loop (Anthropic Messages API with tool calling)
  tools.py         tool definitions and implementations, with all the rules
  serpapi_client.py  SerpApi Google Flights search (+ mock mode)
  alerts.py        GitHub Issues: deal alerts, summaries, disabling the schedule
  summaries.py     daily and final summaries
  fallback.py      rule-based run when Claude is unavailable
  storage.py       reads and writes data/
  config.py        loads config.json and .env
prompts/system.md  Claude's standing instructions. Edit this to change its behaviour
dashboard/build.py builds docs/index.html
config.json        routes, dates, targets, budget, model
data/              written by the agent: prices.csv, deals.csv, alerts.json, agent_log.jsonl, budget.json, notes.md
docs/index.html    the dashboard (served by GitHub Pages)
```

## Placeholders to fill in

| What | Where | Notes |
|---|---|---|
| Anthropic API key | GitHub secret `ANTHROPIC_API_KEY` (and `.env` for local runs) | Create a separate key for this project and set a spend limit in the Anthropic Console |
| SerpApi key | GitHub secret `SERPAPI_KEY` (and `.env` for local runs) | Free plan; the agent keeps 10 searches spare |
| Your GitHub username | `config.json` → `github_username` | Alert issues are assigned to you, so you're notified |

No email address is needed. GitHub emails you through your account's notification settings.

## Setup

1. **Create a GitHub repo** (public, so GitHub Pages is free) and push this folder to it.
2. **Add the secrets:** repo → Settings → Secrets and variables → Actions → *New repository secret*: `ANTHROPIC_API_KEY` and `SERPAPI_KEY`.
3. **Set your username** in `config.json`, then commit and push.
4. **Allow the workflow to write:** Settings → Actions → General → Workflow permissions → *Read and write permissions*.
5. **Turn on the dashboard:** Settings → Pages → Source: *Deploy from a branch*, Branch `main`, folder `/docs`. It appears at `https://<username>.github.io/<repo>/` after the first run.
6. **Check notifications:** GitHub → Settings → Notifications: make sure email is on for repos you're watching.
7. **Start it:** Actions tab → *Fare Watch* → *Run workflow*. After that it runs every 2 hours. The 5 days count from this first run.

## Testing locally (no lookups used)

```bash
pip install -r requirements.txt
cp .env.example .env          # fill in ANTHROPIC_API_KEY; keep MOCK_SERPAPI=1 for made-up prices
python -m agent               # one run; alerts are printed instead of opening issues
```

- Without an Anthropic key, the run uses the rule-based fallback.
- To keep test data out of `data/`, set `FARE_DATA_DIR` and `FARE_DOCS_DIR` to another folder.
- Delete the test files in `data/` before going live, or the agent will treat them as real history.

## Cost

- **GitHub Actions:** free (about 1–2 minutes per run).
- **SerpApi:** at most 240 searches, within the free plan.
- **Claude** (Opus 5.5, effort `medium`): about 60 runs × a few calls each, roughly **$5–15** for the whole watch. For a much cheaper run, set `"model": "claude-haiku-5-5"` in `config.json`.

## Stopping

The agent posts a final summary and disables its own schedule when the 5 days end or the budget runs out. To stop earlier: Actions → *Fare Watch* → ⋯ → *Disable workflow*. Afterwards, delete the API keys you created for this project.
