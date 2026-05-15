# Support Ticket Triage Tool

A small CLI that reads a CSV of customer support tickets, classifies each one using Groq's `llama-3.3-70b-versatile` model, and produces both an enriched CSV and a self-contained HTML dashboard. For every ticket it assigns a priority tier (Critical / High / Medium / Low), corrects the category and subcategory if needed, raises three signal flags (repeat ticket, legal risk, churn risk), and writes a 2–3 sentence explanation a support manager can act on immediately. Before calling the model it builds a customer history lookup so the LLM knows how many prior unresolved tickets the same customer already has — making the priority signal sharper for repeat submitters.

## Prerequisites

- Python 3.11 or later
- A Groq API key ([console.groq.com](https://console.groq.com))

Install dependencies:

```bash
pip install -r requirements.txt
```

## Set your API key

**macOS / Linux**
```bash
export GROQ_API_KEY="gsk_..."
```

**Windows (PowerShell)**
```powershell
$env:GROQ_API_KEY = "gsk_..."
```

**Windows (Command Prompt)**
```cmd
set GROQ_API_KEY=gsk_...
```

The key is read automatically by the Groq SDK — no code changes needed.

## How to run

```bash
python main.py --input support_tickets.csv
```

This runs two steps:

1. Classifies every ticket and writes **`triage_output.csv`**
2. Reads the classified CSV and writes **`dashboard.html`**

Open `dashboard.html` in any browser when it finishes.

### Optional flags

| Flag | Default | Description |
|------|---------|-------------|
| `--input` | `support_tickets.csv` | Input ticket CSV |
| `--output` | `triage_output.csv` | Classified output CSV |
| `--dashboard` | `dashboard.html` | HTML dashboard path |
| `--dashboard-only` | off | Skip classification, regenerate dashboard from an existing output CSV |

Regenerate the dashboard without re-running the API:
```bash
python main.py --dashboard-only --output triage_output.csv
```

## Output columns added to triage_output.csv

| Column | Description |
|--------|-------------|
| `ai_priority` | Critical / High / Medium / Low |
| `ai_category` | Corrected or confirmed category |
| `ai_subcategory` | Corrected or confirmed subcategory |
| `flag_repeat_ticket` | True if ticket references prior tickets or uses repeat language |
| `flag_legal_risk` | True if legal, regulatory, or SLA compensation language detected |
| `flag_churn_risk` | True if customer signals cancellation intent |
| `ai_explanation` | 2–3 sentence triage note for the support manager |
| `prior_ticket_count` | Number of prior tickets from the same customer |
| `prior_ticket_ids` | Pipe-separated list of those ticket IDs |
| `unresolved_prior_tickets` | Pipe-separated list of unresolved prior ticket IDs |

## Sample output

```
Step 1/2 - Classifying tickets from 'support_tickets.csv'
------------------------------------------------------------
Loaded 50 tickets from support_tickets.csv
Output -> triage_output.csv

[01/50] TKT-001    CUST-4421    (0 prior) -> Medium
[02/50] TKT-002    CUST-2891    (0 prior) -> Medium
[03/50] TKT-003    CUST-3310    (0 prior) -> Medium
[04/50] TKT-004    CUST-4421    (1 prior) -> High
[05/50] TKT-005    CUST-1155    (0 prior) -> Medium
[06/50] TKT-006    CUST-5502    (0 prior) -> High
[07/50] TKT-007    CUST-2234    (0 prior) -> High
[08/50] TKT-008    CUST-6671    (0 prior) -> Medium
[09/50] TKT-009    CUST-3310    (1 prior) -> Critical
[10/50] TKT-010    CUST-4892    (0 prior) -> Low
[11/50] TKT-011    CUST-1155    (1 prior) -> Medium
[12/50] TKT-012    CUST-7743    (0 prior) -> Medium
[13/50] TKT-013    CUST-2891    (1 prior) -> Medium
[14/50] TKT-014    CUST-8801    (0 prior) -> High
[15/50] TKT-015    CUST-5502    (1 prior, 1 unresolved) -> Medium
[16/50] TKT-016    CUST-3344    (0 prior) -> Medium
[17/50] TKT-017    CUST-4421    (2 prior) -> High
[18/50] TKT-018    CUST-9921    (0 prior) -> Low
[19/50] TKT-019    CUST-1155    (2 prior) -> High
[20/50] TKT-020    CUST-6671    (1 prior) -> Low
[21/50] TKT-021    CUST-2234    (1 prior, 1 unresolved) -> High
[22/50] TKT-022    CUST-4892    (1 prior) -> Medium
[23/50] TKT-023    CUST-7743    (1 prior) -> Medium
[24/50] TKT-024    CUST-3310    (2 prior) -> High
[25/50] TKT-025    CUST-5502    (2 prior, 1 unresolved) -> Medium
[26/50] TKT-026    CUST-8801    (1 prior, 1 unresolved) -> High
[27/50] TKT-027    CUST-1122    (0 prior) -> Low
[28/50] TKT-028    CUST-9921    (1 prior) -> Medium
[29/50] TKT-029    CUST-4421    (3 prior, 1 unresolved) -> High
[30/50] TKT-030    CUST-6671    (2 prior) -> Medium
[31/50] TKT-031    CUST-3344    (1 prior) -> Medium
[32/50] TKT-032    CUST-2891    (2 prior) -> Low
[33/50] TKT-033    CUST-7743    (2 prior) -> Low
[34/50] TKT-034    CUST-1155    (3 prior, 1 unresolved) -> High
[35/50] TKT-035    CUST-5502    (3 prior, 1 unresolved) -> Critical
[36/50] TKT-036    CUST-4892    (2 prior) -> Low
[37/50] TKT-037    CUST-2234    (2 prior, 2 unresolved) -> High
[38/50] TKT-038    CUST-8801    (2 prior, 2 unresolved) -> High
[39/50] TKT-039    CUST-3310    (3 prior, 1 unresolved) -> High
[40/50] TKT-040    CUST-9921    (2 prior) -> Low
[41/50] TKT-041    CUST-1122    (1 prior) -> Low
[42/50] TKT-042    CUST-6671    (3 prior) -> High
[43/50] TKT-043    CUST-7743    (3 prior) -> Low
[44/50] TKT-044    CUST-4421    (4 prior, 2 unresolved) -> High
[45/50] TKT-045    CUST-5502    (4 prior, 2 unresolved) -> Critical
[46/50] TKT-046    CUST-3344    (2 prior) -> Medium
[47/50] TKT-047    CUST-2891    (3 prior) -> Medium
[48/50] TKT-048    CUST-1155    (4 prior, 2 unresolved) -> High
[49/50] TKT-049    CUST-8801    (3 prior, 3 unresolved) -> High
[50/50] TKT-050    CUST-9921    (3 prior) -> Low

Wrote 50 rows to triage_output.csv

--- Classification Summary ---
  Critical   3  ###
  High      18  ##################
  Medium    18  ##################
  Low       11  ###########

  Repeat ticket flag : 33
  Legal risk flag    : 2
  Churn risk flag    : 2

Step 2/2 - Generating dashboard from 'triage_output.csv'
----------------------------------------------------------
Dashboard written to dashboard.html
```
