"""Entry point: guard → agent loop (or fallback) → summaries → logs → dashboard.

Run from the repo root:  python -m agent
"""
import traceback

import anthropic

from agent import alerts, guard, summaries
from agent.config import CONFIG, mock_serpapi, secret
from agent.context import build_situation
from agent.fallback import run_fallback
from agent.llm import run_agent
from agent.storage import append_jsonl, iso, load_budget, now_utc, save_budget
from agent.tools import RunState
from dashboard.build import build as build_dashboard


def main() -> None:
    started = now_utc()
    budget = load_budget()

    # ── 1. Guard (code only) ──────────────────────────────────
    g = guard.check(budget)
    if not g["ok"]:
        print(f"Not running: {g['reason']}")
        if g["final"] and not budget.get("finished"):
            summaries.post_final(budget, g["reason"])
            disabled = alerts.disable_workflow()
            print("Final summary posted; schedule disabled." if disabled else "Final summary posted.")
        build_dashboard()
        return

    budget["runs"] += 1
    save_budget(budget)
    state = RunState(budget, lookups_left=g["lookups_left"])
    print(f"Run #{budget['runs']}: {g['lookups_left']} lookups left"
          f"{' (MOCK prices)' if mock_serpapi() else ''}")

    # ── 2. Agent loop, or rule-based fallback ────────────────
    record = {"run": budget["runs"], "started_utc": iso(started), "model": CONFIG["model"]}
    if not secret("ANTHROPIC_API_KEY"):
        record["mode"] = "fallback"
        record["detail"] = run_fallback(state, "no ANTHROPIC_API_KEY")
    else:
        situation = build_situation(budget, g)
        try:
            record["mode"] = "agent"
            record.update(run_agent(situation, state))
        except anthropic.APIError as exc:
            print(f"Claude API error: {exc}")
            record["error"] = f"{type(exc).__name__}: {exc}"[:500]
            if state.lookups_this_run == 0:
                record["mode"] = "fallback"
                record["detail"] = run_fallback(state, f"Claude API error ({type(exc).__name__})")
        except Exception:  # keep the data safe; the log shows what broke
            record["error"] = traceback.format_exc()[-1500:]
            print(record["error"])

    record.update({
        "finished_utc": iso(now_utc()),
        "lookups_this_run": state.lookups_this_run,
        "lookups_used_total": budget["lookups_used"],
        "alerts": state.alert_urls,
        "summary": state.summary,
    })
    append_jsonl("agent_log.jsonl", record)
    print(f"Summary: {state.summary}")

    # ── 3. Summaries + dashboard (code only) ─────────────────
    summaries.maybe_post_daily(budget)
    build_dashboard()


if __name__ == "__main__":
    main()
