import argparse
import sys

from batch_classify import process_csv
from dashboard import generate_dashboard


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Classify support tickets with Claude and generate a triage dashboard."
    )
    parser.add_argument(
        "--input",
        default="support_tickets.csv",
        help="Input CSV file (default: support_tickets.csv)",
    )
    parser.add_argument(
        "--output",
        default="triage_output.csv",
        help="Classified output CSV (default: triage_output.csv)",
    )
    parser.add_argument(
        "--dashboard",
        default="dashboard.html",
        help="Dashboard HTML output (default: dashboard.html)",
    )
    parser.add_argument(
        "--dashboard-only",
        action="store_true",
        help="Skip classification and regenerate the dashboard from an existing output CSV.",
    )
    parser.add_argument(
        "--retry-errors",
        action="store_true",
        help="Reprocess only ERROR rows in an existing output CSV, then regenerate the dashboard.",
    )
    args = parser.parse_args()

    if args.retry_errors:
        from batch_classify import retry_errors
        print(f"Retrying ERROR rows in '{args.output}'")
        print("-" * 60)
        try:
            retry_errors(args.output, args.input)
        except (FileNotFoundError, ValueError) as exc:
            print(f"\nError: {exc}", file=sys.stderr)
            sys.exit(1)
        print()
    elif not args.dashboard_only:
        print(f"Step 1/2 - Classifying tickets from '{args.input}'")
        print("-" * 60)
        try:
            process_csv(args.input, args.output)
        except FileNotFoundError as exc:
            print(f"\nError: {exc}", file=sys.stderr)
            sys.exit(1)
        print()

    print(f"Step {'2' if not args.dashboard_only else '1'}/{'2' if not args.dashboard_only else '1'}"
          f" - Generating dashboard from '{args.output}'")
    print("-" * 60)
    try:
        generate_dashboard(args.output, args.dashboard)
    except (FileNotFoundError, ValueError) as exc:
        print(f"\nError: {exc}", file=sys.stderr)
        sys.exit(1)

    print(f"\nAll done. Open {args.dashboard} in your browser.")


if __name__ == "__main__":
    main()
