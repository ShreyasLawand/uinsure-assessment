import json
from datetime import date as _date
from groq import Groq

_client: Groq | None = None

def _get_client() -> Groq:
    global _client
    if _client is None:
        _client = Groq()
    return _client

_CLASSIFY_TOOL = {
    "type": "function",
    "function": {
        "name": "classify_ticket",
        "description": "Return the triage classification for a support ticket.",
        "parameters": {
            "type": "object",
            "properties": {
                "priority": {
                    "type": "string",
                    "enum": ["Critical", "High", "Medium", "Low"],
                    "description": "Urgency tier for this ticket."
                },
                "category": {
                    "type": "string",
                    "description": "Corrected or confirmed top-level category."
                },
                "subcategory": {
                    "type": "string",
                    "description": "Corrected or confirmed subcategory."
                },
                "signal_flags": {
                    "type": "object",
                    "properties": {
                        "is_repeat_ticket": {
                            "type": "boolean",
                            "description": "True if this ticket references previous tickets or is a recurring issue."
                        },
                        "legal_risk": {
                            "type": "boolean",
                            "description": "True if legal, regulatory, formal complaint, or SLA compensation language is present."
                        },
                        "churn_risk": {
                            "type": "boolean",
                            "description": "True if the customer signals intent to cancel or switch providers."
                        }
                    },
                    "required": ["is_repeat_ticket", "legal_risk", "churn_risk"]
                },
                "explanation": {
                    "type": "string",
                    "description": "2-3 sentences a support manager can act on immediately."
                }
            },
            "required": ["priority", "category", "subcategory", "signal_flags", "explanation"]
        }
    }
}

_SYSTEM_PROMPT = """You are a support triage assistant for an AI SaaS company. \
Your job is to classify inbound support tickets so the team can route and prioritise them correctly.

## Priority definitions

**Critical** — Immediate escalation required. Use when:
- Legal teams or regulators are involved, OR
- The customer's product went live with an active harmful bug (e.g. live hallucinations, live bias), OR
- Formal SLA compensation or a formal end-user complaint has been raised.
Key signals: "legal", "formal complaint", "regulatory", "SLA compensation", "lawsuit", \
"liability", "went live", "going live next week" with an unresolved bug.

**High** — Same-day attention required. Use when:
- Issue is blocking production deployment, OR
- Three or more tickets describe the same root problem (persistent unresolved issue), OR
- Involves safety, compliance, or bias concerns, OR
- Hallucination in a high-stakes context (legal, financial, HR, medical), OR
- Customer has expressed churn intent.

**Medium** — Address within 1-2 business days. Use when:
- Performance degradation is present but not fully blocking operations, OR
- Integration issue exists but a workaround is in place, OR
- Output quality affects UX without causing direct harm.

**Low** — Normal queue. Use for:
- Billing questions, setup help, documentation requests, minor clarifications.

## Signal flag definitions

- **is_repeat_ticket**: True if the description references prior ticket IDs (e.g. "TKT-005"), \
or uses phrases like "follow up", "again", "third time", "fourth", "fifth report", \
"two weeks later", "still happening", "no update", "returning issue".
- **legal_risk**: True if the description mentions "legal", "formal complaint", "lawsuit", \
"regulatory", "SLA compensation", "liability", or involvement of a legal team.
- **churn_risk**: True if the description mentions "cancel", "cancellation", \
"switching providers", "switching provider", "leaving", "considering alternatives", \
"account manager", or any explicit threat to leave. Also True if the customer \
expresses that support has gone silent on them — phrases like "no response to previous ticket", \
"no response", "no update", "still no response", "haven't heard back", or "being ignored" \
in the context of an already-open or escalated issue are strong implicit churn signals \
and should be flagged.

## Category normalisation

Valid categories: Model Output, Integration, Billing, Performance, Safety, Onboarding, Account

Canonical subcategories:
- Model Output → Hallucination | Inconsistency | Bias | Quality | Context Window
- Integration  → API Error | API Timeout | Authentication | Webhook | Data Format
- Billing      → Overage | Pricing | Disputed Charge
- Performance  → Latency | Throughput
- Safety       → Content Filter
- Onboarding   → Setup | Training
- Account      → Cancellation

Correct blank, misspelled, or non-canonical values (e.g. "setup" → "Setup", \
"Overage Charges" → "Overage", "Webhooks" → "Webhook"). \
Return existing values unchanged when they are already correct."""


_EMPTY_CONTEXT = {
    "prior_ticket_count": 0,
    "prior_ticket_ids": [],
    "unresolved_prior_tickets": [],
    "is_repeat": False,
}


def get_recurrence_context(customer_id: str, ticket_date: str, all_tickets: list) -> dict:
    """
    Find prior tickets from the same customer submitted before ticket_date.

    Parameters
    ----------
    customer_id  : str   e.g. "CUST-1155". Unknown / non-existent IDs return
                         is_repeat=False with zero counts — no errors raised.
    ticket_date  : str   ISO date of the current ticket e.g. "2024-01-11".
                         Empty or unparseable dates treat all tickets as prior.
    all_tickets  : list  All ticket dicts loaded from the CSV.

    Returns
    -------
    dict with keys:
        prior_ticket_count      : int
        prior_ticket_ids        : list[str]
        unresolved_prior_tickets: list[str]  ticket IDs where status != "Resolved"
        is_repeat               : bool
    """
    if not customer_id or not all_tickets:
        return dict(_EMPTY_CONTEXT)

    try:
        cutoff = _date.fromisoformat(ticket_date) if ticket_date else None
    except (ValueError, TypeError):
        cutoff = None

    prior = []
    for t in all_tickets:
        if t.get("customer_id") != customer_id:
            continue
        if cutoff is not None:
            try:
                sub_date = _date.fromisoformat(t.get("date_submitted", ""))
            except (ValueError, TypeError):
                continue
            if sub_date >= cutoff:
                continue
        prior.append(t)

    prior_ids = [t["ticket_id"] for t in prior]
    unresolved = [
        t["ticket_id"] for t in prior
        if t.get("status", "").strip().lower() != "resolved"
    ]

    return {
        "prior_ticket_count": len(prior),
        "prior_ticket_ids": prior_ids,
        "unresolved_prior_tickets": unresolved,
        "is_repeat": len(prior) > 0,
    }


def classify_ticket(ticket: dict, recurrence_context: dict = None) -> dict:
    """
    Classify a single support ticket.

    Parameters
    ----------
    ticket : dict
        Must include 'ticket_description'. Optional: 'ticket_id', 'category',
        'subcategory', 'status'.
    recurrence_context : dict, optional
        Output of get_recurrence_context(). When supplied, customer history is
        included in the prompt so the LLM can factor repeat behaviour into
        priority and signal flags.

    Returns
    -------
    dict with keys: priority, category, subcategory, signal_flags, explanation
    """
    ticket_id = ticket.get("ticket_id", "unknown")
    description = ticket.get("ticket_description", "")
    category = ticket.get("category", "") or "(blank)"
    subcategory = ticket.get("subcategory", "") or "(blank)"
    status = ticket.get("status", "") or "(unknown)"

    user_prompt = f"""Ticket ID: {ticket_id}
Status: {status}
Category: {category}
Subcategory: {subcategory}

Description:
{description}"""

    if recurrence_context is not None:
        count = recurrence_context.get("prior_ticket_count", 0)
        if count > 0:
            prior_ids = ", ".join(recurrence_context.get("prior_ticket_ids", []))
            unresolved = recurrence_context.get("unresolved_prior_tickets", [])
            unresolved_str = ", ".join(unresolved) if unresolved else "none"
            user_prompt += f"""

--- Customer History ---
This customer has submitted {count} prior ticket(s) before this one.
Prior ticket IDs : {prior_ids}
Unresolved among them: {unresolved_str}
Factor this repeat history into your priority assessment and the is_repeat_ticket flag."""
        else:
            user_prompt += "\n\n--- Customer History ---\nNo prior tickets found for this customer."

    response = _get_client().chat.completions.create(
        model="llama-3.3-70b-versatile",
        max_tokens=2048,
        messages=[
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        tools=[_CLASSIFY_TOOL],
        tool_choice={"type": "function", "function": {"name": "classify_ticket"}},
    )

    tool_calls = response.choices[0].message.tool_calls
    if tool_calls:
        return json.loads(tool_calls[0].function.arguments)

    raise RuntimeError(f"No classify_ticket tool call returned for {ticket_id}")


if __name__ == "__main__":
    import csv as _csv

    # Load the real dataset so CUST-9999 test has something to search through
    with open("support_tickets.csv", newline="", encoding="utf-8") as _f:
        _all_tickets = list(_csv.DictReader(_f))

    # --- Test 1: unknown customer ID ---
    print("=== Test: CUST-9999 (does not exist in CSV) ===")
    fake_ctx = get_recurrence_context("CUST-9999", "2024-01-15", _all_tickets)
    print(json.dumps(fake_ctx, indent=2))
    assert fake_ctx["is_repeat"] is False
    assert fake_ctx["prior_ticket_count"] == 0
    assert fake_ctx["prior_ticket_ids"] == []
    print("PASS: Returns clean empty context with no errors.\n")

    # --- Test 2: classify a ticket for CUST-9999 ---
    print("=== Test: classify_ticket for CUST-9999 ===")
    sample = {
        "ticket_id": "TKT-FAKE",
        "customer_id": "CUST-9999",
        "ticket_description": "Getting 429 rate limit errors even though our dashboard shows we are under the limit.",
        "category": "",
        "subcategory": "",
        "status": "Open",
    }
    result = classify_ticket(sample, recurrence_context=fake_ctx)
    print(json.dumps(result, indent=2))
