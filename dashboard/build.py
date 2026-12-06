"""Builds docs/index.html (served by GitHub Pages) from the data files. No external scripts."""
from datetime import timedelta
from html import escape

from agent.config import BUDGET_CFG, CONFIG, DOCS_DIR, pairs, target_for
from agent.storage import (
    checks, load_alerts, load_budget, local_str, now_utc, parse_iso, read_jsonl, read_text,
)

W, H, PAD_L, PAD_R, PAD_T, PAD_B = 560, 220, 52, 16, 16, 30


def _chart(route: str, date: str, start, end) -> str:
    points = [c for c in checks(route, date) if c["price"] is not None]
    target = target_for(route)
    if not points:
        return '<p class="empty">No lookups yet.</p>'

    prices = [p["price"] for p in points]
    lo, hi = min(prices + [target]) - 40, max(prices + [target]) + 40
    span = max((end - start).total_seconds(), 1)

    def x(ts):
        return PAD_L + (W - PAD_L - PAD_R) * min(max((parse_iso(ts) - start).total_seconds() / span, 0), 1)

    def y(price):
        return PAD_T + (H - PAD_T - PAD_B) * (1 - (price - lo) / (hi - lo))

    parts = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Price history for {route} on {date}">']
    for i in range(5):  # horizontal grid + labels
        value = lo + (hi - lo) * i / 4
        gy = y(value)
        parts.append(f'<line x1="{PAD_L}" x2="{W - PAD_R}" y1="{gy:.1f}" y2="{gy:.1f}" class="grid"/>')
        parts.append(f'<text x="{PAD_L - 6}" y="{gy + 4:.1f}" class="axis" text-anchor="end">${value:,.0f}</text>')
    for day in range(CONFIG["duration_days"] + 1):  # day ticks
        tx = PAD_L + (W - PAD_L - PAD_R) * day / CONFIG["duration_days"]
        parts.append(f'<text x="{tx:.1f}" y="{H - 8}" class="axis" text-anchor="middle">Day {day + 1 if day < CONFIG["duration_days"] else "end"}</text>')
    ty = y(target)
    parts.append(f'<line x1="{PAD_L}" x2="{W - PAD_R}" y1="{ty:.1f}" y2="{ty:.1f}" class="target"/>')
    parts.append(f'<text x="{W - PAD_R}" y="{ty - 5:.1f}" class="target-label" text-anchor="end">target ${target:,.0f}</text>')
    coords = " ".join(f"{x(p['timestamp_utc']):.1f},{y(p['price']):.1f}" for p in points)
    parts.append(f'<polyline points="{coords}" class="line"/>')
    for p in points:
        cls = "dot deal" if p["price"] < target else "dot"
        parts.append(f'<circle cx="{x(p["timestamp_utc"]):.1f}" cy="{y(p["price"]):.1f}" r="3.5" class="{cls}">'
                     f'<title>${p["price"]:,.0f} · {escape(p["airline"])} · {p["timestamp_utc"]}</title></circle>')
    parts.append("</svg>")
    return "".join(parts)


def build() -> None:
    budget = load_budget()
    now = now_utc()
    start = parse_iso(budget["first_run_utc"]) if budget.get("first_run_utc") else now
    end = start + timedelta(days=CONFIG["duration_days"])
    used, total = budget["lookups_used"], BUDGET_CFG["total_lookups"]
    status = "Finished" if budget.get("finished") else ("Running" if budget.get("first_run_utc") else "Not started")

    cards = []
    for route, date in pairs():
        history = [c for c in checks(route, date) if c["price"] is not None]
        latest = f"${history[-1]['price']:,.0f}" if history else "–"
        lowest = min((c["price"] for c in history), default=None)
        target = target_for(route)
        state = "deal" if lowest is not None and lowest < target else "watch"
        cards.append(f"""
        <article class="card">
          <header><h3>{route} · {date}</h3><span class="pill {state}">{"Below target seen" if state == "deal" else "Watching"}</span></header>
          <dl><div><dt>Latest</dt><dd>{latest}</dd></div>
              <div><dt>Lowest</dt><dd>{f"${lowest:,.0f}" if lowest is not None else "–"}</dd></div>
              <div><dt>Target</dt><dd>${target:,.0f}</dd></div>
              <div><dt>Lookups</dt><dd>{len(checks(route, date))}</dd></div></dl>
          <div class="chart">{_chart(route, date, start, end)}</div>
        </article>""")

    alert_rows = "".join(
        f'<tr><td>{escape(a["time_utc"])}</td><td>{a["route"]}</td><td>{a["date"]}</td>'
        f'<td class="num">${a["price_usd"]:,.0f}</td><td><a href="{escape(a["issue_url"])}">issue</a></td></tr>'
        if a["issue_url"].startswith("http") else
        f'<tr><td>{escape(a["time_utc"])}</td><td>{a["route"]}</td><td>{a["date"]}</td>'
        f'<td class="num">${a["price_usd"]:,.0f}</td><td>local</td></tr>'
        for a in reversed(load_alerts())
    ) or '<tr><td colspan="5" class="empty">No alerts yet.</td></tr>'

    run_rows = "".join(
        f'<tr><td>#{r.get("run")}</td><td>{escape(r.get("started_utc", ""))}</td><td>{escape(r.get("mode", ""))}</td>'
        f'<td class="num">{r.get("lookups_this_run", 0)}</td><td>{escape(r.get("summary", "") or r.get("error", "")[:200])}</td></tr>'
        for r in reversed(read_jsonl("agent_log.jsonl")[-15:])
    ) or '<tr><td colspan="5" class="empty">No runs yet.</td></tr>'

    notes = escape(read_text("notes.md").strip() or "No notes yet.")
    pct = min(100, round(100 * used / total)) if total else 0

    html = TEMPLATE.format(
        status=status, updated=local_str(now), start=local_str(start), end=local_str(end),
        used=used, total=total, pct=pct, runs=budget["runs"], cards="".join(cards),
        alert_rows=alert_rows, run_rows=run_rows, notes=notes, model=escape(CONFIG["model"]),
    )
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    (DOCS_DIR / "index.html").write_text(html, encoding="utf-8")
    print(f"Dashboard written to {DOCS_DIR / 'index.html'}")


TEMPLATE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Fare Watch</title>
<style>
:root {{ --bg:#F5F7FA; --surface:#FFFFFF; --ink:#18212C; --muted:#5B6776; --line:#D3D9E1;
        --accent:#2C6E8F; --good:#2F7D46; --good-soft:#E3F2E7; --warn:#9A6A00; --warn-soft:#FBF1D9; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg:#11151B; --surface:#1A2029; --ink:#E5E9EF; --muted:#9AA5B3;
        --line:#323C49; --accent:#6DB3D6; --good:#79C68F; --good-soft:#1C3024; --warn:#E3B54F; --warn-soft:#352A12; color-scheme: dark; }} }}
* {{ box-sizing: border-box; }}
body {{ margin:0; background:var(--bg); color:var(--ink); font:15px/1.5 "Segoe UI", system-ui, sans-serif; }}
main {{ max-width:1180px; margin:0 auto; padding:32px 16px 64px; display:flex; flex-direction:column; gap:28px; }}
h1,h2,h3 {{ margin:0; }} h1 {{ font-size:1.8rem; }} h2 {{ font-size:1.2rem; margin-bottom:10px; }} h3 {{ font-size:1rem; }}
.meta {{ color:var(--muted); }}
.budget {{ background:var(--surface); border:1px solid var(--line); border-radius:8px; padding:14px 16px; }}
.bar {{ height:10px; background:var(--line); border-radius:5px; overflow:hidden; margin-top:8px; }}
.bar span {{ display:block; height:100%; background:var(--accent); }}
.cards {{ display:grid; grid-template-columns:repeat(auto-fit, minmax(340px, 1fr)); gap:16px; }}
.card {{ background:var(--surface); border:1px solid var(--line); border-radius:8px; padding:14px 16px; min-width:0; }}
.card header {{ display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap; }}
.pill {{ font-size:.75rem; padding:2px 10px; border-radius:99px; }}
.pill.deal {{ background:var(--good-soft); color:var(--good); }} .pill.watch {{ background:var(--warn-soft); color:var(--warn); }}
dl {{ display:grid; grid-template-columns:repeat(4, 1fr); gap:8px; margin:12px 0; }}
dt {{ font-size:.75rem; color:var(--muted); }} dd {{ margin:0; font-weight:600; font-variant-numeric:tabular-nums; }}
.chart svg {{ width:100%; height:auto; display:block; }}
.grid {{ stroke:var(--line); stroke-width:1; }} .axis {{ fill:var(--muted); font-size:11px; }}
.target {{ stroke:var(--good); stroke-width:1.5; stroke-dasharray:5 4; }} .target-label {{ fill:var(--good); font-size:11px; }}
.line {{ fill:none; stroke:var(--accent); stroke-width:2; }} .dot {{ fill:var(--accent); }} .dot.deal {{ fill:var(--good); }}
.tablewrap {{ overflow-x:auto; }}
table {{ width:100%; border-collapse:collapse; background:var(--surface); border:1px solid var(--line); font-size:.9rem; }}
th,td {{ text-align:left; padding:8px 10px; border-bottom:1px solid var(--line); vertical-align:top; }}
th {{ font-size:.75rem; color:var(--muted); text-transform:uppercase; letter-spacing:.05em; }}
.num {{ font-variant-numeric:tabular-nums; }} .empty {{ color:var(--muted); }}
a {{ color:var(--accent); }}
pre {{ background:var(--surface); border:1px solid var(--line); border-radius:8px; padding:12px 14px; white-space:pre-wrap; margin:0; }}
</style></head>
<body><main>
<header>
  <h1>Fare Watch</h1>
  <p class="meta">BOM → JFK under $1,000 · BOM → PHL under $1,200 · departing 10 or 11 Jan 2027<br>
  {status} · watch window {start} → {end} · updated {updated} · model {model}</p>
</header>
<section class="budget"><strong>{used} of {total} lookups used</strong> <span class="meta">across {runs} runs</span>
  <div class="bar"><span style="width:{pct}%"></span></div></section>
<section><h2>Prices</h2><div class="cards">{cards}</div></section>
<section><h2>Alerts sent</h2><div class="tablewrap"><table>
  <thead><tr><th>Time (UTC)</th><th>Route</th><th>Date</th><th>Price</th><th>Link</th></tr></thead>
  <tbody>{alert_rows}</tbody></table></div></section>
<section><h2>Recent runs</h2><div class="tablewrap"><table>
  <thead><tr><th>Run</th><th>Started (UTC)</th><th>Mode</th><th>Lookups</th><th>Agent's summary</th></tr></thead>
  <tbody>{run_rows}</tbody></table></div></section>
<section><h2>Agent's notes for its next run</h2><pre>{notes}</pre></section>
</main></body></html>
"""

if __name__ == "__main__":
    build()
