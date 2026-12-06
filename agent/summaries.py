"""Daily and final summaries. Built by code from the data files, not by the LLM."""
from agent import alerts
from agent.config import BUDGET_CFG, CONFIG, pairs
from agent.context import pair_summary
from agent.storage import load_alerts, local_str, now_utc, read_jsonl, save_budget


def _table() -> list[str]:
    rows = ["| Route | Date | Target | Latest | Lowest seen | Lookups |", "|---|---|---|---|---|---|"]
    for route, date in pairs():
        s = pair_summary(route, date)
        latest = f"${s['latest']['price']:,.0f}" if s["latest"] else "–"
        lowest = f"${s['lowest']:,.0f}" if s["lowest"] is not None else "–"
        flag = " ✅" if s["lowest"] is not None and s["lowest"] < s["target"] else ""
        rows.append(f"| {route} | {date} | ${s['target']:,.0f} | {latest} | {lowest}{flag} | {s['lookups']} |")
    return rows


def _body(title: str, budget: dict) -> str:
    runs = [r for r in read_jsonl("agent_log.jsonl") if r.get("summary")]
    last = runs[-1]["summary"] if runs else "no runs yet"
    deals = load_alerts()
    lines = [
        f"### {title} · {local_str(now_utc())}",
        "",
        *_table(),
        "",
        f"**Budget:** {budget['lookups_used']} of {BUDGET_CFG['total_lookups']} lookups used over {budget['runs']} runs.",
        f"**Alerts sent:** {len(deals)}",
        f"**Agent's latest summary:** {last}",
    ]
    return "\n".join(lines)


def maybe_post_daily(budget: dict) -> bool:
    now = now_utc()
    today = now.strftime("%Y-%m-%d")
    if now.hour < CONFIG["daily_summary_utc_hour"] or budget.get("last_daily_summary_date") == today:
        return False
    number = alerts.ensure_daily_issue(budget)
    alerts.comment(number, _body("Daily summary", budget))
    budget["last_daily_summary_date"] = today
    save_budget(budget)
    return True


def post_final(budget: dict, reason: str) -> None:
    number = alerts.ensure_daily_issue(budget)
    alerts.comment(number, _body(f"Final summary ({reason})", budget))
    budget["finished"] = True
    save_budget(budget)
