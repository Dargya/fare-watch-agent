"""Talks to SerpApi's Google Flights engine. One search() call = one lookup from your budget."""
import hashlib
import math
import random

import requests

from agent.config import CONFIG, mock_serpapi, secret
from agent.storage import now_utc

SEARCH_URL = "https://serpapi.com/search.json"
ACCOUNT_URL = "https://serpapi.com/account.json"  # does not use up a search


def search(route: str, date: str) -> dict:
    """Return {"ok": True, "options": [...], "booking_url", "price_insights"} or {"ok": False, "error"}."""
    if mock_serpapi():
        return _mock_search(route, date)

    api_key = secret("SERPAPI_KEY")
    if not api_key:
        return {"ok": False, "error": "SERPAPI_KEY is not set"}

    origin, destination = route.split("-")
    trip = CONFIG["trip"]
    params = {
        "engine": "google_flights",
        "departure_id": origin,
        "arrival_id": destination,
        "outbound_date": date,
        "type": 2,  # one-way
        "currency": trip["currency"],
        "adults": trip["adults"],
        "travel_class": trip["travel_class"],  # 1 = economy
        "hl": "en",
        "api_key": api_key,
    }
    try:
        resp = requests.get(SEARCH_URL, params=params, timeout=60)
        data = resp.json()
    except (requests.RequestException, ValueError) as exc:
        return {"ok": False, "error": f"request failed: {type(exc).__name__}"}
    if resp.status_code != 200 or "error" in data:
        return {"ok": False, "error": str(data.get("error", f"HTTP {resp.status_code}"))[:200]}

    flights = data.get("best_flights", []) + data.get("other_flights", [])
    options = [_parse_option(f) for f in flights if f.get("price")]
    options.sort(key=lambda o: o["price_usd"])
    return {
        "ok": True,
        "source": "serpapi",
        "options": options[:3],
        "booking_url": data.get("search_metadata", {}).get("google_flights_url", ""),
        "price_insights": {
            k: data.get("price_insights", {}).get(k)
            for k in ("lowest_price", "price_level", "typical_price_range")
        },
    }


def account_searches_left() -> int | None:
    """Searches left on your SerpApi plan this month, or None if unknown."""
    if mock_serpapi():
        return None
    api_key = secret("SERPAPI_KEY")
    if not api_key:
        return None
    try:
        data = requests.get(ACCOUNT_URL, params={"api_key": api_key}, timeout=30).json()
    except (requests.RequestException, ValueError):
        return None
    left = data.get("total_searches_left", data.get("plan_searches_left"))
    return int(left) if isinstance(left, (int, float)) else None


def _parse_option(flight: dict) -> dict:
    legs = flight.get("flights", [])
    airlines = []
    for leg in legs:
        name = leg.get("airline", "")
        if name and name not in airlines:
            airlines.append(name)
    return {
        "price_usd": float(flight["price"]),
        "airline": " + ".join(airlines),
        "stops": len(flight.get("layovers", [])),
        "duration_min": flight.get("total_duration"),
        "departure_time": legs[0].get("departure_airport", {}).get("time", "") if legs else "",
        "flight_numbers": ", ".join(leg.get("flight_number", "") for leg in legs),
    }


def _mock_search(route: str, date: str) -> dict:
    """Fake but plausible prices that drift over time, for testing without SerpApi."""
    now = now_utc()
    seed = int(hashlib.md5(f"{route}{date}{now:%Y%m%d%H}".encode()).hexdigest(), 16)
    rng = random.Random(seed)
    base = {"BOM-JFK": 1060, "BOM-PHL": 1260}.get(route, 1100)
    wave = 90 * math.sin(now.timestamp() / 86400 * 1.7 + (0 if date.endswith("10") else 1.3))
    cheapest = round(base + wave + rng.uniform(-40, 40))
    carriers = [("Air India", 0), ("Emirates", 1), ("Qatar Airways", 1), ("Lufthansa", 1)]
    options = []
    for i, (airline, stops) in enumerate(rng.sample(carriers, 3)):
        options.append({
            "price_usd": float(cheapest + i * rng.randint(20, 90)),
            "airline": airline,
            "stops": stops,
            "duration_min": 960 + stops * 240 + rng.randint(0, 120),
            "departure_time": f"{date} 0{rng.randint(1, 9)}:{rng.choice(['05', '35', '50'])}",
            "flight_numbers": "MOCK",
        })
    return {
        "ok": True,
        "source": "mock",
        "options": options,
        "booking_url": "https://www.google.com/travel/flights",
        "price_insights": {"lowest_price": cheapest, "price_level": "mock", "typical_price_range": None},
    }
