"""Notifications through GitHub Issues. GitHub then emails you and pushes to its mobile app.

Without GITHUB_TOKEN (local runs) messages are printed and saved to data/local_alerts.log instead.
"""
import os

import requests

from agent.config import CONFIG, is_placeholder, secret
from agent.storage import append_jsonl, iso, now_utc

API = "https://api.github.com"


def _repo() -> str | None:
    return os.environ.get("GITHUB_REPOSITORY")  # "owner/repo", set automatically in Actions


def _gh(method: str, path: str, payload: dict | None = None) -> dict | None:
    token, repo = secret("GITHUB_TOKEN"), _repo()
    if not token or not repo:
        return None
    resp = requests.request(
        method,
        f"{API}/repos/{repo}{path}",
        json=payload,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json() if resp.content else {}


def _local(kind: str, title: str, body: str) -> str:
    print(f"\n[{kind}] {title}\n{body}\n")
    append_jsonl("local_alerts.log", {"time": iso(now_utc()), "kind": kind, "title": title, "body": body})
    return "local (no GITHUB_TOKEN)"


def create_issue(title: str, body: str) -> dict:
    """Returns {"url", "number"}; number is None for local runs."""
    payload = {"title": title, "body": body}
    user = CONFIG.get("github_username")
    if not is_placeholder(user):
        payload["assignees"] = [user]
    try:
        data = _gh("POST", "/issues", payload)
    except requests.RequestException as exc:
        return {"url": _local("issue-failed", title, f"{body}\n\n(GitHub error: {exc})"), "number": None}
    if data is None:
        return {"url": _local("issue", title, body), "number": None}
    return {"url": data["html_url"], "number": data["number"]}


def comment(number: int | None, body: str) -> None:
    if number is None:
        _local("comment", "Daily summary", body)
        return
    try:
        _gh("POST", f"/issues/{number}/comments", {"body": body})
    except requests.RequestException as exc:
        _local("comment-failed", "Daily summary", f"{body}\n\n(GitHub error: {exc})")


def deal_issue(route: str, date: str, option: dict, target: float, booking_url: str,
               lowest_before: float | None, advice: str) -> dict:
    price = option["price_usd"]
    title = f"✈️ Deal: {route} on {date} at ${price:,.0f} (target ${target:,.0f})"
    stops = "nonstop" if option["stops"] == 0 else f"{option['stops']} stop(s)"
    hours = f"{option['duration_min'] // 60}h {option['duration_min'] % 60}m" if option.get("duration_min") else "?"
    history = f"${lowest_before:,.0f}" if lowest_before is not None else "no earlier data"
    body = "\n".join([
        f"**{route} · {date} · ${price:,.0f}** (${target - price:,.0f} under target)",
        "",
        "| | |", "|---|---|",
        f"| Airline | {option['airline']} |",
        f"| Stops | {stops} |",
        f"| Duration | {hours} |",
        f"| Departs | {option.get('departure_time') or '?'} |",
        f"| Flights | {option.get('flight_numbers') or '?'} |",
        f"| Lowest seen before this | {history} |",
        "",
        f"**Agent's advice:** {advice}",
        "",
        f"[Open in Google Flights]({booking_url})" if booking_url else "",
        "",
        "_Prices change quickly; confirm on the booking site before buying._",
    ])
    return create_issue(title, body)


def ensure_daily_issue(budget: dict) -> int | None:
    if budget.get("daily_issue_number"):
        return budget["daily_issue_number"]
    issue = create_issue("📊 Fare Watch: daily summaries",
                         "The agent adds one comment here each day with prices and budget.")
    budget["daily_issue_number"] = issue["number"]
    return issue["number"]


def disable_workflow() -> bool:
    """Turn off the schedule once the watch is over (needs `actions: write` permission)."""
    try:
        return _gh("PUT", "/actions/workflows/watch.yml/disable") is not None
    except requests.RequestException:
        return False
