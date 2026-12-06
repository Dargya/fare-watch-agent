"""Rule-based run used when Claude is unavailable (no key, API error). No LLM involved.

It spends 1 lookup on the route+date checked least recently and alerts if it beats target.
"""
from agent.config import pairs, target_for
from agent.storage import checks
from agent.tools import RunState, create_alert, do_search


def run_fallback(state: RunState, reason: str) -> dict:
    def last_checked(pair):
        history = checks(*pair)
        return history[-1]["timestamp_utc"] if history else ""

    route, date = min(pairs(), key=last_checked)
    result = do_search(route, date, state)
    alert = None
    if not result.get("error") and result["below_target"]:
        advice = (f"Rule-based alert (the AI agent was unavailable: {reason}). "
                  f"Fare is ${target_for(route) - result['cheapest_usd']:,.0f} under your target.")
        alert = create_alert(route, date, advice, state)  # skips duplicates itself

    price = f"${result['cheapest_usd']:,.0f}" if not result.get("error") else result["error"]
    state.finished = True
    state.summary = f"Fallback run ({reason}): checked {route} {date}: {price}."
    return {"fallback_reason": reason, "search": result, "alert": alert}
