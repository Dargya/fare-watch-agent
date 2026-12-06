"""Loads config.json, the optional local .env file, and paths."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv() -> None:
    """Tiny .env loader for local runs. GitHub Actions passes real env vars instead."""
    path = ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()

CONFIG: dict = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
BUDGET_CFG: dict = CONFIG["budget"]

DATA_DIR = Path(os.environ.get("FARE_DATA_DIR", ROOT / "data"))
DOCS_DIR = Path(os.environ.get("FARE_DOCS_DIR", ROOT / "docs"))
PROMPTS_DIR = ROOT / "prompts"

_PLACEHOLDER_PREFIXES = ("your-", "YOUR_")


def secret(name: str) -> str | None:
    """Return an env var, or None if it is unset or still a placeholder."""
    value = os.environ.get(name, "").strip()
    if not value or value.startswith(_PLACEHOLDER_PREFIXES):
        return None
    return value


def is_placeholder(value: str | None) -> bool:
    return not value or value.startswith(_PLACEHOLDER_PREFIXES)


def mock_serpapi() -> bool:
    """MOCK_SERPAPI=1 returns made-up prices so you can test without using real lookups."""
    return os.environ.get("MOCK_SERPAPI") == "1"


def routes() -> list[str]:
    return [w["route"] for w in CONFIG["watches"]]


def dates() -> list[str]:
    return list(CONFIG["dates"])


def pairs() -> list[tuple[str, str]]:
    return [(r, d) for r in routes() for d in dates()]


def watch(route: str) -> dict:
    for w in CONFIG["watches"]:
        if w["route"] == route:
            return w
    raise KeyError(route)


def target_for(route: str) -> float:
    return float(watch(route)["target_usd"])
