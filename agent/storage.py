"""All reads and writes of the data/ folder. Only code writes here, never the LLM directly."""
import csv
import json
from datetime import datetime, timedelta, timezone

from agent.config import CONFIG, DATA_DIR

PRICE_FIELDS = [
    "timestamp_utc", "route", "date", "rank", "price_usd", "airline", "stops",
    "duration_min", "departure_time", "flight_numbers", "booking_url", "source", "error",
]
DEAL_FIELDS = [
    "timestamp_utc", "route", "date", "price_usd", "target_usd", "airline", "stops", "booking_url",
]

DEFAULT_BUDGET = {
    "first_run_utc": None,
    "lookups_used": 0,
    "runs": 0,
    "last_daily_summary_date": None,
    "daily_issue_number": None,
    "finished": False,
    "serpapi_searches_left": None,
}


# ── time helpers ──────────────────────────────────────────────
def now_utc() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def local_str(dt: datetime) -> str:
    offset = timedelta(minutes=CONFIG.get("display_utc_offset_minutes", 0))
    label = CONFIG.get("display_timezone_label", "UTC")
    return (dt + offset).strftime("%d %b %H:%M ") + label


# ── generic file helpers ──────────────────────────────────────
def _path(name: str):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return DATA_DIR / name


def read_json(name: str, default):
    path = _path(name)
    if not path.exists():
        return json.loads(json.dumps(default))  # deep copy
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(name: str, obj) -> None:
    _path(name).write_text(json.dumps(obj, indent=2), encoding="utf-8")


def append_csv(name: str, fields: list[str], rows: list[dict]) -> None:
    path = _path(name)
    new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        if new:
            writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in fields})


def read_csv(name: str) -> list[dict]:
    path = _path(name)
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def append_jsonl(name: str, obj) -> None:
    with _path(name).open("a", encoding="utf-8") as f:
        f.write(json.dumps(obj, default=str) + "\n")


def read_jsonl(name: str) -> list[dict]:
    path = _path(name)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def read_text(name: str) -> str:
    path = _path(name)
    return path.read_text(encoding="utf-8") if path.exists() else ""


def write_text(name: str, text: str) -> None:
    _path(name).write_text(text, encoding="utf-8")


# ── domain helpers ────────────────────────────────────────────
def load_budget() -> dict:
    budget = read_json("budget.json", DEFAULT_BUDGET)
    for key, value in DEFAULT_BUDGET.items():
        budget.setdefault(key, value)
    return budget


def save_budget(budget: dict) -> None:
    write_json("budget.json", budget)


def load_alerts() -> list[dict]:
    return read_json("alerts.json", [])


def save_alerts(alerts: list[dict]) -> None:
    write_json("alerts.json", alerts)


def checks(route: str, date: str) -> list[dict]:
    """One entry per lookup of this route+date, oldest first. price is None if the lookup failed."""
    out = []
    for row in read_csv("prices.csv"):
        if row["route"] != route or row["date"] != date or row["rank"] not in ("1", "0"):
            continue
        out.append({
            "timestamp_utc": row["timestamp_utc"],
            "price": float(row["price_usd"]) if row["price_usd"] else None,
            "airline": row["airline"],
            "stops": row["stops"],
            "booking_url": row["booking_url"],
            "error": row["error"],
        })
    return out
