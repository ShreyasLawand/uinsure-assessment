import argparse
import csv
import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path


def _is_true(val: str) -> bool:
    return str(val).strip().lower() == "true"


def _truncate(text: str, max_len: int = 120) -> str:
    text = text.strip()
    return text if len(text) <= max_len else text[:max_len].rstrip() + "…"


def generate_dashboard(triage_path: str, output_path: str = "dashboard.html") -> None:
    """
    Read triage_output.csv and write a self-contained dashboard.html.

    Sections:
      1. Backlog stat cards (Open, Escalated, Critical, High)
      2. Ticket volume by category — Chart.js bar chart
      3. Recurring customer hotspots (2+ tickets)
      4. Risk flag alerts (legal_risk or churn_risk = True)
    """
    with open(triage_path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    if not rows:
        raise ValueError(f"No data found in {triage_path}")

    # ------------------------------------------------------------------ stats
    open_count = sum(1 for r in rows if r.get("status", "").strip() == "Open")
    escalated_count = sum(1 for r in rows if r.get("status", "").strip() == "Escalated")
    priority_counts = Counter(r.get("ai_priority", "") for r in rows)
    critical_count = priority_counts.get("Critical", 0)
    high_count = priority_counts.get("High", 0)

    # --------------------------------------------------------- category chart
    category_counts = Counter(
        r.get("ai_category", "").strip() or r.get("category", "").strip() or "Unknown"
        for r in rows
    )
    # Sort by count descending for the bar chart
    sorted_cats = sorted(category_counts.items(), key=lambda x: x[1], reverse=True)
    chart_labels = [c for c, _ in sorted_cats]
    chart_values = [v for _, v in sorted_cats]

    # ------------------------------------------------- recurring hotspots
    customer_tickets: dict[str, list] = defaultdict(list)
    for r in rows:
        cid = r.get("customer_id", "").strip()
        if cid:
            customer_tickets[cid].append(r)

    hotspots = []
    for cid, tickets in customer_tickets.items():
        if len(tickets) < 2:
            continue
        sorted_tickets = sorted(tickets, key=lambda t: t.get("date_submitted", ""), reverse=True)
        latest = sorted_tickets[0]
        hotspots.append({
            "customer_id": cid,
            "ticket_count": len(tickets),
            "ticket_ids": [t.get("ticket_id", "") for t in sorted_tickets],
            "latest_status": latest.get("status", ""),
            "latest_priority": latest.get("ai_priority", latest.get("priority", "")),
            "open_or_escalated": sum(
                1 for t in tickets if t.get("status", "").strip() in ("Open", "Escalated")
            ),
            "has_legal_risk": any(_is_true(t.get("flag_legal_risk", "")) for t in tickets),
            "has_churn_risk": any(_is_true(t.get("flag_churn_risk", "")) for t in tickets),
        })
    hotspots.sort(key=lambda h: h["ticket_count"], reverse=True)

    # --------------------------------------------------- risk flag tickets
    risk_tickets = [
        r for r in rows
        if _is_true(r.get("flag_legal_risk", "")) or _is_true(r.get("flag_churn_risk", ""))
    ]
    # Sort: legal first, then by ai_priority
    priority_order = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3, "": 4, "ERROR": 5}
    risk_tickets.sort(
        key=lambda r: (
            not _is_true(r.get("flag_legal_risk", "")),
            priority_order.get(r.get("ai_priority", ""), 4),
        )
    )

    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    total = len(rows)

    # ------------------------------------------------------ HTML generation
    def priority_badge(p: str) -> str:
        colours = {
            "Critical": "#dc2626",
            "High": "#ea580c",
            "Medium": "#ca8a04",
            "Low": "#16a34a",
            "ERROR": "#6b7280",
        }
        bg = colours.get(p, "#6b7280")
        return f'<span class="badge" style="background:{bg}">{p or "—"}</span>'

    def status_badge(s: str) -> str:
        colours = {
            "Open": "#dc2626",
            "Escalated": "#7c3aed",
            "Resolved": "#16a34a",
        }
        bg = colours.get(s, "#6b7280")
        return f'<span class="badge" style="background:{bg}">{s or "—"}</span>'

    def flag_pill(label: str, active: bool) -> str:
        if not active:
            return ""
        colours = {"Legal": "#dc2626", "Churn": "#7c3aed"}
        bg = colours.get(label, "#6b7280")
        return f'<span class="pill" style="background:{bg}">{label}</span>'

    # hotspot rows
    hotspot_rows_html = ""
    for h in hotspots:
        ids_str = " ".join(h["ticket_ids"])
        badges = ""
        if h["has_legal_risk"]:
            badges += '<span class="pill" style="background:#dc2626">Legal</span> '
        if h["has_churn_risk"]:
            badges += '<span class="pill" style="background:#7c3aed">Churn</span>'
        hotspot_rows_html += f"""
        <tr class="{'hotrow' if h['open_or_escalated'] > 0 else ''}">
          <td><strong>{h['customer_id']}</strong></td>
          <td style="text-align:center">{h['ticket_count']}</td>
          <td style="text-align:center">{h['open_or_escalated']}</td>
          <td class="ids">{ids_str}</td>
          <td>{status_badge(h['latest_status'])} {priority_badge(h['latest_priority'])}</td>
          <td>{badges}</td>
        </tr>"""

    # risk ticket rows
    risk_rows_html = ""
    for r in risk_tickets:
        legal = _is_true(r.get("flag_legal_risk", ""))
        churn = _is_true(r.get("flag_churn_risk", ""))
        repeat = _is_true(r.get("flag_repeat_ticket", ""))
        flags_html = flag_pill("Legal", legal) + " " + flag_pill("Churn", churn)
        repeat_html = '<span class="pill" style="background:#0284c7">Repeat</span>' if repeat else ""
        risk_rows_html += f"""
        <tr>
          <td><strong>{r.get('ticket_id','')}</strong></td>
          <td>{r.get('customer_id','')}</td>
          <td>{priority_badge(r.get('ai_priority',''))}</td>
          <td>{status_badge(r.get('status',''))}</td>
          <td>{flags_html} {repeat_html}</td>
          <td class="desc">{r.get('ticket_description','')}</td>
          <td class="expl">{r.get('ai_explanation','')}</td>
        </tr>"""

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Support Ticket Triage Dashboard</title>
  <script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
  <style>
    *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: #f1f5f9; color: #1e293b; line-height: 1.5;
    }}
    header {{
      background: #1e293b; color: #f8fafc; padding: 20px 32px;
      display: flex; justify-content: space-between; align-items: center;
    }}
    header h1 {{ font-size: 1.3rem; font-weight: 600; }}
    header .meta {{ font-size: 0.8rem; color: #94a3b8; }}
    main {{ max-width: 1400px; margin: 0 auto; padding: 24px 32px; }}
    h2 {{ font-size: 1rem; font-weight: 600; color: #475569; text-transform: uppercase;
          letter-spacing: 0.05em; margin: 0 0 14px; }}
    section {{ background: #fff; border-radius: 8px; padding: 22px 24px;
               margin-bottom: 24px; box-shadow: 0 1px 3px rgba(0,0,0,.08); }}

    /* stat cards */
    .stats-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; margin-bottom: 24px; }}
    .stat-card {{
      background: #fff; border-radius: 8px; padding: 18px 20px;
      box-shadow: 0 1px 3px rgba(0,0,0,.08); border-left: 4px solid #cbd5e1;
    }}
    .stat-card.open   {{ border-left-color: #dc2626; }}
    .stat-card.esc    {{ border-left-color: #7c3aed; }}
    .stat-card.crit   {{ border-left-color: #ea580c; }}
    .stat-card.high   {{ border-left-color: #ca8a04; }}
    .stat-card .num   {{ font-size: 2rem; font-weight: 700; line-height: 1; }}
    .stat-card .lbl   {{ font-size: 0.8rem; color: #64748b; margin-top: 4px; }}

    /* chart */
    .chart-wrap {{ max-height: 320px; }}

    /* tables */
    table {{ width: 100%; border-collapse: collapse; font-size: 0.85rem; }}
    th {{
      text-align: left; padding: 8px 10px; font-size: 0.75rem; font-weight: 600;
      color: #64748b; text-transform: uppercase; letter-spacing: 0.04em;
      border-bottom: 2px solid #e2e8f0;
    }}
    td {{ padding: 9px 10px; border-bottom: 1px solid #f1f5f9; vertical-align: top; }}
    tr:last-child td {{ border-bottom: none; }}
    tr.hotrow td {{ background: #fff7ed; }}
    td.ids {{ font-size: 0.75rem; color: #475569; }}
    td.desc, td.expl {{ font-size: 0.8rem; color: #475569; }}

    .badge {{
      display: inline-block; padding: 2px 8px; border-radius: 9999px;
      font-size: 0.72rem; font-weight: 600; color: #fff;
    }}
    .pill {{
      display: inline-block; padding: 1px 7px; border-radius: 9999px;
      font-size: 0.7rem; font-weight: 500; color: #fff;
    }}
    .no-data {{ color: #94a3b8; font-style: italic; padding: 16px 0; }}
  </style>
</head>
<body>
<header>
  <h1>Support Ticket Triage Dashboard</h1>
  <span class="meta">{total} tickets &nbsp;|&nbsp; Generated {generated_at}</span>
</header>
<main>

  <!-- Backlog stats -->
  <div class="stats-grid">
    <div class="stat-card open">
      <div class="num">{open_count}</div>
      <div class="lbl">Open Tickets</div>
    </div>
    <div class="stat-card esc">
      <div class="num">{escalated_count}</div>
      <div class="lbl">Escalated</div>
    </div>
    <div class="stat-card crit">
      <div class="num">{critical_count}</div>
      <div class="lbl">Critical Priority</div>
    </div>
    <div class="stat-card high">
      <div class="num">{high_count}</div>
      <div class="lbl">High Priority</div>
    </div>
  </div>

  <!-- Category bar chart -->
  <section>
    <h2>Ticket Volume by Category</h2>
    <div class="chart-wrap">
      <canvas id="categoryChart"></canvas>
    </div>
  </section>

  <!-- Recurring customer hotspots -->
  <section>
    <h2>Recurring Customer Hotspots <span style="font-weight:400;color:#94a3b8">(2+ tickets)</span></h2>
    {'<p class="no-data">No recurring customers found.</p>' if not hotspots else f"""
    <table>
      <thead>
        <tr>
          <th>Customer</th><th>Tickets</th><th>Open/Esc</th>
          <th>Ticket IDs</th><th>Latest Status / Priority</th><th>Risk Flags</th>
        </tr>
      </thead>
      <tbody>{hotspot_rows_html}</tbody>
    </table>"""}
  </section>

  <!-- Risk flag alerts -->
  <section>
    <h2>Risk Flag Alerts <span style="font-weight:400;color:#94a3b8">(legal risk or churn risk)</span></h2>
    {'<p class="no-data">No risk-flagged tickets.</p>' if not risk_tickets else f"""
    <table>
      <thead>
        <tr>
          <th>Ticket</th><th>Customer</th><th>Priority</th><th>Status</th>
          <th>Flags</th><th>Description</th><th>AI Explanation</th>
        </tr>
      </thead>
      <tbody>{risk_rows_html}</tbody>
    </table>"""}
  </section>

</main>

<script>
  const ctx = document.getElementById('categoryChart').getContext('2d');
  new Chart(ctx, {{
    type: 'bar',
    data: {{
      labels: {json.dumps(chart_labels)},
      datasets: [{{
        label: 'Tickets',
        data: {json.dumps(chart_values)},
        backgroundColor: [
          '#3b82f6','#8b5cf6','#10b981','#f59e0b',
          '#ef4444','#06b6d4','#f97316','#6366f1'
        ].slice(0, {len(chart_labels)}),
        borderRadius: 4,
        borderSkipped: false,
      }}]
    }},
    options: {{
      responsive: true,
      maintainAspectRatio: true,
      plugins: {{
        legend: {{ display: false }},
        tooltip: {{ callbacks: {{ label: ctx => ` ${{ctx.parsed.y}} tickets` }} }}
      }},
      scales: {{
        x: {{ grid: {{ display: false }} }},
        y: {{ beginAtZero: true, ticks: {{ stepSize: 1 }}, grid: {{ color: '#f1f5f9' }} }}
      }}
    }}
  }});
</script>
</body>
</html>
"""

    Path(output_path).write_text(html, encoding="utf-8")
    print(f"Dashboard written to {output_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate triage dashboard HTML.")
    parser.add_argument("--input", default="triage_output.csv")
    parser.add_argument("--output", default="dashboard.html")
    args = parser.parse_args()
    generate_dashboard(args.input, args.output)


if __name__ == "__main__":
    main()
