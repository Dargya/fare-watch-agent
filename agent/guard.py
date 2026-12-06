"""Pre-flight checks. Plain code, no LLM: decides whether this run may happen at all."""
from datetime import timedelta

from agent import serpapi_client
from agent.config import BUDGET_CFG, CONFIG
from agent.storage import iso, now_utc, parse_iso, save_budget


def check(budget: dict) -> dict:
    """Return {"ok", "reason", "final", "lookups_left", "ends_utc"}.

    final=True means the whole watch is over (time or budget), so send the final summary.
    """
    now = now_utc()
    if budget["first_run_utc"] is None:
        budget["first_run_utc"] = iso(now)
        save_budget(budget)

    ends = parse_iso(budget["first_run_utc"]) + timedelta(days=CONFIG["duration_days"])
    result = {"ok": False, "final": False, "lookups_left": 0, "ends_utc": iso(ends), "reason": ""}

    if budget.get("finished"):
        result["reason"] = "watch already finished"
        return result
    if now >= ends:
        result.update(final=True, reason=f"{CONFIG['duration_days']}-day watch is complete")
        return result

    left = BUDGET_CFG["total_lookups"] - budget["lookups_used"]

    # Cross-check with SerpApi's own counter (this call is free).
    plan_left = serpapi_client.account_searches_left()
    if plan_left is not None:
        budget["serpapi_searches_left"] = plan_left
        save_budget(budget)
        left = min(left, plan_left - BUDGET_CFG["serpapi_reserve"])

    if left <= 0:
        result.update(final=True, reason="lookup budget is used up")
        return result

    result.update(ok=True, lookups_left=left, reason="ok")
    return result
