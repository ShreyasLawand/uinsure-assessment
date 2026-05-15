import argparse
import csv
import re
import time
from collections import Counter
from pathlib import Path

from classifier import classify_ticket, get_recurrence_context

EXTRA_COLUMNS = [
    "ai_priority",
    "ai_category",
    "ai_subcategory",
    "flag_repeat_ticket",
    "flag_legal_risk",
    "flag_churn_risk",
    "ai_explanation",
    "prior_ticket_count",
    "prior_ticket_ids",
    "unresolved_prior_tickets",
]

REQUEST_DELAY = 0.5   # seconds between successful API calls
MAX_RETRIES   = 5     # max attempts per ticket on rate-limit errors


def _parse_retry_wait(error_msg: str) -> float:
    """Extract the wait time in seconds from a Groq 429 error message."""
    match = re.search(r"try again in (\d+)m([\d.]+)s", str(error_msg))
    if match:
        return int(match.group(1)) * 60 + float(match.group(2)) + 5  # +5s buffer
    return 60.0  # fallback


def _classify_with_retry(ticket: dict, recurrence_context: dict) -> dict:
    """Call classify_ticket, automatically waiting and retrying on 429s."""
    for attempt in range(MAX_RETRIES):
        try:
            return classify_ticket(ticket, recurrence_context=recurrence_context)
        except Exception as exc:
            msg = str(exc)
            if "429" in msg:
                wait = _parse_retry_wait(msg)
                print(f"rate limited, waiting {wait:.0f}s...", end=" ", flush=True)
                time.sleep(wait)
            else:
                raise
    raise RuntimeError(f"Max retries ({MAX_RETRIES}) exceeded for {ticket.get('ticket_id')}")


def load_csv(path: Path) -> tuple[list[str], list[dict]]:
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        columns = list(reader.fieldnames or [])
        rows = [dict(r) for r in reader]
    return columns, rows


def _write_csv(output_file: Path, original_columns: list[str], results: list[dict]) -> None:
    output_columns = [c for c in original_columns if c] + EXTRA_COLUMNS
    with open(output_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=output_columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(results)


def process_csv(input_path: str, output_path: str = "triage_output.csv") -> None:
    """Classify every ticket in input_path and write results to output_path."""
    input_file = Path(input_path)
    output_file = Path(output_path)

    original_columns, all_tickets = load_csv(input_file)
    total = len(all_tickets)
    print(f"Loaded {total} tickets from {input_file.name}")
    print(f"Output -> {output_file.name}\n")

    results = _run_batch(all_tickets, all_tickets, original_columns, output_file, total)
    print(f"\nWrote {len(results)} rows to {output_file.name}")
    _print_summary(results)


def retry_errors(output_path: str = "triage_output.csv", input_path: str = "support_tickets.csv") -> None:
    """
    Read an existing triage output CSV, skip rows that already have a valid
    ai_priority, and reprocess only the ERROR rows.
    """
    output_file = Path(output_path)
    if not output_file.exists():
        raise FileNotFoundError(f"{output_path} not found — run a full classification first.")

    original_columns, existing_rows = load_csv(output_file)

    # Load the original source so get_recurrence_context has the full dataset
    source_file = Path(input_path)
    _, all_source_tickets = load_csv(source_file)

    error_rows = [r for r in existing_rows if r.get("ai_priority") == "ERROR"]
    ok_rows    = [r for r in existing_rows if r.get("ai_priority") != "ERROR"]

    if not error_rows:
        print("No ERROR rows found in triage_output.csv — nothing to retry.")
        return

    print(f"Found {len(error_rows)} ERROR row(s) to retry ({len(ok_rows)} already classified).\n")

    # Build a lookup of reprocessed rows keyed by ticket_id
    reprocessed: dict[str, dict] = {}
    n_error = len(error_rows)

    for i, row in enumerate(error_rows, start=1):
        ticket_id   = row.get("ticket_id", f"row-{i}")
        customer_id = row.get("customer_id", "")
        ticket_date = row.get("date_submitted", "")

        ctx = get_recurrence_context(customer_id, ticket_date, all_source_tickets)

        repeat_info = (
            f"{ctx['prior_ticket_count']} prior"
            + (f", {len(ctx['unresolved_prior_tickets'])} unresolved"
               if ctx["unresolved_prior_tickets"] else "")
        )
        print(f"[{i:02d}/{n_error}] {ticket_id:<10} {customer_id:<12} ({repeat_info})", end=" -> ", flush=True)

        try:
            classification = _classify_with_retry(row, recurrence_context=ctx)
            flags    = classification.get("signal_flags", {})
            priority = classification.get("priority", "?")

            reprocessed[ticket_id] = {
                **row,
                "ai_priority":             priority,
                "ai_category":             classification.get("category", ""),
                "ai_subcategory":          classification.get("subcategory", ""),
                "flag_repeat_ticket":      flags.get("is_repeat_ticket", False),
                "flag_legal_risk":         flags.get("legal_risk", False),
                "flag_churn_risk":         flags.get("churn_risk", False),
                "ai_explanation":          classification.get("explanation", ""),
                "prior_ticket_count":      ctx["prior_ticket_count"],
                "prior_ticket_ids":        "|".join(ctx["prior_ticket_ids"]),
                "unresolved_prior_tickets": "|".join(ctx["unresolved_prior_tickets"]),
            }
            print(priority)
        except Exception as exc:
            print(f"ERROR: {exc}")
            reprocessed[ticket_id] = {**row, "ai_priority": "ERROR", "ai_explanation": str(exc)}

        if i < n_error:
            time.sleep(REQUEST_DELAY)

    # Merge: preserve original row order, substitute reprocessed rows
    merged = []
    for row in existing_rows:
        tid = row.get("ticket_id")
        merged.append(reprocessed.get(tid, row))

    _write_csv(output_file, original_columns, merged)
    print(f"\nUpdated {output_file.name} ({len(reprocessed)} rows reprocessed).")
    _print_summary(merged)


def _run_batch(
    tickets_to_process: list[dict],
    all_tickets: list[dict],
    original_columns: list[str],
    output_file: Path,
    total: int,
) -> list[dict]:
    results = []

    for i, row in enumerate(tickets_to_process, start=1):
        ticket_id   = row.get("ticket_id", f"row-{i}")
        customer_id = row.get("customer_id", "")
        ticket_date = row.get("date_submitted", "")

        ctx = get_recurrence_context(customer_id, ticket_date, all_tickets)

        repeat_info = (
            f"{ctx['prior_ticket_count']} prior"
            + (f", {len(ctx['unresolved_prior_tickets'])} unresolved"
               if ctx["unresolved_prior_tickets"] else "")
        )
        print(f"[{i:02d}/{total}] {ticket_id:<10} {customer_id:<12} ({repeat_info})", end=" -> ", flush=True)

        try:
            classification = _classify_with_retry(row, recurrence_context=ctx)
            flags    = classification.get("signal_flags", {})
            priority = classification.get("priority", "?")

            enriched = {
                **row,
                "ai_priority":             priority,
                "ai_category":             classification.get("category", ""),
                "ai_subcategory":          classification.get("subcategory", ""),
                "flag_repeat_ticket":      flags.get("is_repeat_ticket", False),
                "flag_legal_risk":         flags.get("legal_risk", False),
                "flag_churn_risk":         flags.get("churn_risk", False),
                "ai_explanation":          classification.get("explanation", ""),
                "prior_ticket_count":      ctx["prior_ticket_count"],
                "prior_ticket_ids":        "|".join(ctx["prior_ticket_ids"]),
                "unresolved_prior_tickets": "|".join(ctx["unresolved_prior_tickets"]),
            }
            print(priority)
        except Exception as exc:
            print(f"ERROR: {exc}")
            enriched = {
                **row,
                "ai_priority":             "ERROR",
                "ai_category":             "",
                "ai_subcategory":          "",
                "flag_repeat_ticket":      "",
                "flag_legal_risk":         "",
                "flag_churn_risk":         "",
                "ai_explanation":          str(exc),
                "prior_ticket_count":      ctx["prior_ticket_count"],
                "prior_ticket_ids":        "|".join(ctx["prior_ticket_ids"]),
                "unresolved_prior_tickets": "|".join(ctx["unresolved_prior_tickets"]),
            }

        results.append(enriched)

        if i < total:
            time.sleep(REQUEST_DELAY)

    _write_csv(output_file, original_columns, results)
    return results


def _print_summary(rows: list) -> None:
    priority_counts = Counter(r.get("ai_priority") for r in rows)

    def flag_count(key):
        return sum(1 for r in rows if str(r.get(key, "")).lower() == "true")

    print("\n--- Classification Summary ---")
    for level in ["Critical", "High", "Medium", "Low", "ERROR"]:
        n = priority_counts.get(level, 0)
        if n:
            bar = "#" * n
            print(f"  {level:8s} {n:3d}  {bar}")
    print(f"\n  Repeat ticket flag : {flag_count('flag_repeat_ticket')}")
    print(f"  Legal risk flag    : {flag_count('flag_legal_risk')}")
    print(f"  Churn risk flag    : {flag_count('flag_churn_risk')}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Classify support tickets.")
    parser.add_argument("--input", default="support_tickets.csv")
    parser.add_argument("--output", default="triage_output.csv")
    parser.add_argument("--retry-errors", action="store_true",
                        help="Reprocess only ERROR rows in an existing output CSV.")
    args = parser.parse_args()

    if args.retry_errors:
        retry_errors(args.output, args.input)
    else:
        process_csv(args.input, args.output)


if __name__ == "__main__":
    main()
