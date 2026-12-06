"""The tools Claude can call. Every rule (budget, limits, duplicate alerts) is enforced here in code."""
from agent import alerts, serpapi_client
from agent.config import BUDGET_CFG, dates, routes, target_for
from agent.storage import (
    DEAL_FIELDS, PRICE_FIELDS, append_csv, checks, iso, load_alerts, now_utc,
    read_text, save_alerts, save_budget, write_text,
)

MAX_NOTE_CHARS = 800


class RunState:
    """Everything that changes during one run."""

    def __init__(self, budget: dict, lookups_left: int):
        self.budget = budget
        self.lookups_left = lookups_left          # for the whole watch
        self.lookups_this_run = 0
        self.alerts_this_run = 0
        self.results: dict[tuple[str, str], dict] = {}  # this run's searches
        self.finished = False
        self.summary = ""
        self.alert_urls: list[str] = []


# ── tool definitions sent to Claude ───────────────────────────
def _route_date_props() -> dict:
    return {
        "route": {"type": "string", "enum": routes(), "description": "Route code, e.g. BOM-JFK."},
        "date": {"type": "string", "enum": dates(), "description": "Departure date, YYYY-MM-DD."},
    }


TOOL_DEFS = [
    {
        "name": "search_flights",
        "description": (
            "Look up current one-way economy fares for one route on one date. "
            "Uses 1 lookup from the shared budget. Returns the 3 cheapest options, "
            "whether the cheapest beats the target, and how many lookups remain."
        ),
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": _route_date_props(),
            "required": ["route", "date"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_price_history",
        "description": (
            "Get every earlier lookup for one route and date: time and cheapest price. "
            "Free; does not use a lookup."
        ),
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": _route_date_props(),
            "required": ["route", "date"],
            "additionalProperties": False,
        },
    },
    {
        "name": "create_alert_issue",
        "description": (
            "Alert the traveller about a fare below target by opening a GitHub Issue (they get an email). "
            "Only works for a route+date you searched in this run whose cheapest fare is below target. "
            "Price, airline and link are filled in from the search result; you supply only the advice."
        ),
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                **_route_date_props(),
                "advice": {
                    "type": "string",
                    "description": "1-3 sentences: how good this fare is versus history, and book-now or wait.",
                },
            },
            "required": ["route", "date", "advice"],
            "additionalProperties": False,
        },
    },
    {
        "name": "save_note",
        "description": (
            f"Replace your notes for the next run (max {MAX_NOTE_CHARS} characters). "
            "You will see them at the start of the next run. Free."
        ),
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"note": {"type": "string"}},
            "required": ["note"],
            "additionalProperties": False,
        },
    },
    {
        "name": "finish_run",
        "description": "End this run. Give a one-line summary of what you did and why.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"summary": {"type": "string"}},
            "required": ["summary"],
            "additionalProperties": False,
        },
    },
]


# ── dispatcher ────────────────────────────────────────────────
def run_tool(name: str, args: dict, state: RunState) -> tuple[dict, bool]:
    """Run one tool. Returns (result, is_error)."""
    handlers = {
        "search_flights": lambda: do_search(args["route"], args["date"], state),
        "get_price_history": lambda: price_history(args["route"], args["date"]),
        "create_alert_issue": lambda: create_alert(args["route"], args["date"], args["advice"], state),
        "save_note": lambda: save_note(args["note"]),
        "finish_run": lambda: finish(args["summary"], state),
    }
    if name not in handlers:
        return {"error": f"unknown tool {name}"}, True
    try:
        result = handlers[name]()
    except (KeyError, ValueError, TypeError) as exc:
        return {"error": f"bad input: {exc}"}, True
    return result, "error" in result


# ── tool implementations ──────────────────────────────────────
def do_search(route: str, date: str, state: RunState) -> dict:
    if route not in routes() or date not in dates():
        return {"error": f"{route} on {date} is not an allowed search"}
    if state.lookups_left <= 0:
        return {"error": "lookup budget for the whole watch is used up"}
    if state.lookups_this_run >= BUDGET_CFG["max_lookups_per_run"]:
        return {"error": f"per-run limit of {BUDGET_CFG['max_lookups_per_run']} lookups reached"}

    # Count the lookup before calling, so a crash can never under-count.
    state.lookups_this_run += 1
    state.lookups_left -= 1
    state.budget["lookups_used"] += 1
    save_budget(state.budget)

    result = serpapi_client.search(route, date)
    ts = iso(now_utc())
    source = result.get("source", "serpapi")

    if not result["ok"] or not result["options"]:
        error = result.get("error", "no flights returned")
        append_csv("prices.csv", PRICE_FIELDS, [{
            "timestamp_utc": ts, "route": route, "date": date, "rank": 0, "error": error, "source": source,
        }])
        return {"error": f"search failed: {error}", "lookups_left_total": state.lookups_left}

    rows = []
    for rank, opt in enumerate(result["options"], start=1):
        rows.append({"timestamp_utc": ts, "route": route, "date": date, "rank": rank,
                     "booking_url": result["booking_url"], "source": source, **opt})
    append_csv("prices.csv", PRICE_FIELDS, rows)

    target = target_for(route)
    cheapest = result["options"][0]
    below = cheapest["price_usd"] < target
    if below:
        append_csv("deals.csv", DEAL_FIELDS, [{
            "timestamp_utc": ts, "route": route, "date": date, "price_usd": cheapest["price_usd"],
            "target_usd": target, "airline": cheapest["airline"], "stops": cheapest["stops"],
            "booking_url": result["booking_url"],
        }])

    state.results[(route, date)] = {**result, "timestamp_utc": ts}
    return {
        "route": route,
        "date": date,
        "cheapest_usd": cheapest["price_usd"],
        "target_usd": target,
        "below_target": below,
        "options": [
            {k: o[k] for k in ("price_usd", "airline", "stops", "duration_min", "departure_time")}
            for o in result["options"]
        ],
        "google_price_level": result["price_insights"].get("price_level"),
        "google_typical_range": result["price_insights"].get("typical_price_range"),
        "lookups_left_total": state.lookups_left,
        "lookups_left_this_run": BUDGET_CFG["max_lookups_per_run"] - state.lookups_this_run,
    }


def price_history(route: str, date: str) -> dict:
    history = checks(route, date)
    prices = [c["price"] for c in history if c["price"] is not None]
    return {
        "route": route,
        "date": date,
        "target_usd": target_for(route),
        "lookups": len(history),
        "lowest_usd": min(prices) if prices else None,
        "history": [{"time_utc": c["timestamp_utc"], "cheapest_usd": c["price"]} for c in history[-30:]],
    }


def create_alert(route: str, date: str, advice: str, state: RunState) -> dict:
    found = state.results.get((route, date))
    if not found:
        return {"error": "search this route and date in this run before alerting"}
    option = found["options"][0]
    price, target = option["price_usd"], target_for(route)
    if price >= target:
        return {"error": f"${price:,.0f} is not below the ${target:,.0f} target; no alert sent"}
    if state.alerts_this_run >= BUDGET_CFG["max_alerts_per_run"]:
        return {"error": "per-run alert limit reached"}

    past = [a for a in load_alerts() if a["route"] == route and a["date"] == date]
    if past:
        last_price = past[-1]["price_usd"]
        if price > last_price - BUDGET_CFG["realert_drop_usd"]:
            return {"error": f"already alerted at ${last_price:,.0f}; re-alert only if it drops "
                             f"${BUDGET_CFG['realert_drop_usd']} more"}

    earlier = [c["price"] for c in checks(route, date)
               if c["price"] is not None and c["timestamp_utc"] != found["timestamp_utc"]]
    issue = alerts.deal_issue(route, date, option, target, found["booking_url"],
                              min(earlier) if earlier else None, advice.strip()[:600])

    history = load_alerts()
    history.append({"time_utc": iso(now_utc()), "route": route, "date": date,
                    "price_usd": price, "issue_url": issue["url"]})
    save_alerts(history)
    state.alerts_this_run += 1
    state.alert_urls.append(issue["url"])
    return {"sent": True, "issue_url": issue["url"], "price_usd": price}


def save_note(note: str) -> dict:
    write_text("notes.md", note.strip()[:MAX_NOTE_CHARS])
    return {"saved": True}


def finish(summary: str, state: RunState) -> dict:
    state.finished = True
    state.summary = summary.strip()[:500]
    return {"finished": True}


def current_notes() -> str:
    return read_text("notes.md").strip()
