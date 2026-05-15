# Investigation Note on Support Tickets Dataset by Shreyas Lawand

Before building anything I ran a full data quality pass on support_tickets.csv (50 tickets, 14 columns) to understand what was reliable, what was messy, and what the recurring-ticket pattern actually looked like in practice.

---

## What I can rely on

category, subcategory, ticket_description, date_submitted, and customer_id are all clean enough to build on. Category covers 49 of 50 rows with 7 consistent values. Subcategory has three spelling variants (Setup vs setup, Webhook vs Webhooks, Overage Charges vs Overage) that need normalising but are otherwise solid. The free-text ticket_description field is the richest signal in the dataset, it contains explicit recurrence language ("third time reporting this", "no response to previous ticket") that maps directly to the recurrence flag the brief asks for.

---

## What I decided to ignore or treat carefully

satisfaction_score and resolution_time_hours are only populated post-resolution, so using them as classification features would leak outcome information into the prediction. I excluded both from the per-ticket analysis. resolution_notes is only present in roughly two-thirds of tickets and is structurally tied to resolution status that is useful context but not reliable for live triage.

---

## The priority label problem

Priority is null for 30% of tickets (15/50). Twelve of those are resolved tickets where priority was apparently never entered the routine low-stakes closures. The remaining three are open tickets with no agent assigned, which are arguably the most neglected in the queue.

Separately, the label space is inconsistent: 48 tickets use a three-level scale (Low/Medium/High) while two late-stage escalations (TKT-037, TKT-048) use Critical, which appears to have been introduced informally. A trained classifier would have only two examples of the Critical class - not workable.

My decision: retain Critical as a distinct priority tier but infer it from language signals in the description (formal complaint language, legal involvement, SLA references, production systems going live with an active bug) rather than treating it as a learnable label from the existing data.

---

## The recurring-ticket pattern

Six customers account for 26 of the 50 tickets. The pattern is not just repeated contacts, it is compounding escalation:

- CUST-1155 raised the same inconsistency issue five times and is now at formal complaint with SLA compensation requested (Escalated, Critical)
- CUST-4421 has had a content filter blocking legitimate compliance queries for five tickets since signing an enterprise agreement (Open, High)
- CUST-5502 went live with an active hallucination bug still open; now running in production with it (Open, Critical)
- CUST-2234 is at legal involvement with end-user formal complaints (Escalated, Critical)
- CUST-3310 never had their hallucination issue resolved and has filed cancellation (Open, High)
- CUST-8801 has four tickets across hallucination and latency, and no agent has ever been assigned to any of their open tickets (Open, unattended)

Recurrence in this dataset is not noise. It is the main risk signal.

---

## Edge case I handled

A customer with no prior history in the file returns a clean "no prior tickets" context (prior_ticket_count: 0, is_repeat: false) rather than an error or a false flag. Verified with a synthetic CUST-9999 test before the full run.

---

## What informed the build

These findings pushed me toward LLM-based classification rather than a trained model. The label space is too small and inconsistent for a supervised approach, and the 15 unlabelled rows would need to be either dropped or imputed. The Groq API handles those rows naturally, it classifies from the description, not from historical labels.

More importantly, passing customer recurrence context into the classification prompt (not just tagging it post-hoc) means the model's explanation actually references prior history. That is the part of the output a support manager acts on. The dashboard is structured around the six recurring-customer hotspots, open/unattended ticket backlog, and risk flag alerts the views a manager would look at first thing in the morning.