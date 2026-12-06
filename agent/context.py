"""Builds the 'situation' message Claude sees at the start of each run.

Claude remembers nothing between runs; this message plus notes.md is its whole memory.
"""
from agent.config import BUDGET_CFG, CONFIG, pairs, target_for
from agent.storage import checks, load_alerts, local_str, now_utc, parse_iso, read_jsonl
from agent.tools import current_notes


def _hours_ago(ts: str) -> float:
    return (now_utc() - parse_iso(ts)).total_seconds() / 3600


def pair_summary(route: str, date: str) -> dict:
    history = checks(route, date)
    priced = [c for c in history if c["price"] is not None]
    return {
        "route": route,
        "date": date,
        "target": target_for(route),
        "lookups": len(history),
        "latest": priced[-1] if priced else None,
        "lowest": min(c["price"] for c in priced) if priced else None,
        "recent": [c["price"] for c in priced[-4:]],
        "hours_since": _hours_ago(history[-1]["timestamp_utc"]) if history else None,
    }


def build_situation(budget: dict, guard: dict) -> str:
    now = now_utc()
    first = parse_iso(budget["first_run_utc"])
    ends = parse_iso(guard["ends_utc"])
    hours_left = max(0.0, (ends - now).total_seconds() / 3600)
    runs_left = max(1, int(hours_left // CONFIG["schedule_hours"]) + 1)
    day = int((now - first).total_seconds() // 86400) + 1
    left = guard["lookups_left"]

    lines = [
        f"Now: {local_str(now)} (run #{budget['runs']}). Day {day} of {CONFIG['duration_days']}; "
        f"{hours_left:.0f} hours left (watch ends {local_str(ends)}).",
        f"Lookup budget left for the whole watch: {left} of {BUDGET_CFG['total_lookups']}. "
        f"About {runs_left} runs remain, so roughly {left / runs_left:.1f} lookups per run on average. "
        f"Max {BUDGET_CFG['max_lookups_per_run']} lookups this run.",
        "",
        "Fares so far (cheapest one-way economy per lookup):",
    ]
    for route, date in pairs():
        s = pair_summary(route, date)
        if not s["lookups"]:
            lines.append(f"- {route} {date} (target ${s['target']:,.0f}): never checked.")
            continue
        latest = s["latest"]
        latest_txt = f"latest ${latest['price']:,.0f} ({latest['airline']}, {latest['stops']} stops)" if latest else "no successful lookup yet"
        trend = " → ".join(f"${p:,.0f}" for p in s["recent"]) or "n/a"
        low = f"${s['lowest']:,.0f}" if s["lowest"] is not None else "n/a"
        lines.append(
            f"- {route} {date} (target ${s['target']:,.0f}): {latest_txt}; lowest seen {low}; "
            f"last {len(s['recent'])} lookups {trend}; {s['lookups']} lookups total; "
            f"last checked {s['hours_since']:.1f} h ago."
        )

    alerts = load_alerts()
    lines += ["", "Alerts already sent:"]
    lines += [f"- {a['route']} {a['date']} at ${a['price_usd']:,.0f} ({a['time_utc']})" for a in alerts] or ["- none"]

    runs = [r for r in read_jsonl("agent_log.jsonl") if r.get("summary")]
    if runs:
        lines += ["", f"Your summary from the last run: {runs[-1]['summary']}"]

    notes = current_notes()
    lines += ["", "Your notes from the last run:", notes or "(none yet)"]
    lines += ["", "Decide how to use this run, then act. End by calling save_note and finish_run."]
    return "\n".join(lines)
