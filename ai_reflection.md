# How I Used AI Reflection (Shreyas Lawand)

---

## Tools used

I used Claude for my initial planning and investigation. I used it before opening my editor to run the initial data quality analysis on the CSV, to work through the priority label problem, and to plan the build sequence before writing code.

Claude Code did the heavier tasks such as constructing the project structure, writing classifier.py, batch_classify.py, dashboard.py, main.py, and README.md, and iterating on each file as problems emerged during the run.

---

## A moment I had to override AI output

The clearest example involved the churn_risk flag on TKT-049 (CUST-8801).

The original prompt defined churn_risk purely around explicit departure vocabulary: "cancel", "switching providers", "leaving", "considering alternatives". TKT-049's description read: "Latency from TKT-038 getting worse. Now 30+ seconds. No response to previous ticket." It contained none of those trigger words, so the model returned flag_churn_risk: False and by its own rules, it was correct.

The problem was the rules were too narrow. "No response to previous ticket" from a customer with three consecutive unresolved issues and worsening performance is a textbook pre-churn pattern. The model was not wrong to follow the definition it was given. I had written an incomplete definition.

I updated the churn_risk signal to include implicit silence-from-support indicators: "no response to previous ticket", "no response", "no update", "haven't heard back", "being ignored" specifically in the context of an already-open or escalated issue. On rerun, TKT-049 correctly returned flag_churn_risk: True, and the explanation referenced the unresolved ticket chain.

This was the most useful thing I did in the whole build. It would not have been visible without actually reading the output row by row and knowing what the underlying data looked like, which is why the investigation came first.

---

## A moment AI saved me time

The dashboard HTML. The brief asked for a dashboard that a support manager would look at first thing in the morning, but left the format entirely open. In one prompt I asked Claude Code to build a self-contained HTML file with four panels: stat cards for the backlog, a Chart.js bar chart by category, a recurring customer hotspots table, and a risk flag alert table.

It produced a working, styled, single-file HTML dashboard, Chart.js loaded from CDN, colour-coded priority badges, highlighted rows for open/escalated customers in one pass. Writing that from scratch would have taken the better part of an hour. It took about three minutes, including the time to verify the data was wiring correctly into each panel.

---

## What the tool cannot reliably do

The churn_risk example above is also the honest answer here: the tool cannot reliably catch signals that were not explicitly written into the prompt. It classifies faithfully within the rules it is given. Expanding signal coverage requires a human who has looked at the data to notice what the rules are missing. With more time I would run the full output past a support manager and ask them to flag any explanations that feel wrong, then trace those back to prompt gaps and fix them iteratively.