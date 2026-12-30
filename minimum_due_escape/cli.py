"""Command line: compare minimum-only vs a fixed monthly escape plan."""

from __future__ import annotations

import argparse
import sys
from decimal import Decimal

from .core import Card, emi_comparison, indian_format, load_cards_csv, simulate


def _years_months(months: int) -> str:
    years, rest = divmod(months, 12)
    if years and rest:
        return f"{months} months ({years} yr {rest} mo)"
    if years:
        return f"{months} months ({years} years)"
    return f"{months} months"


def _plan_lines(title, plan, cards):
    lines = [title]
    if plan.cleared:
        lines.append(f"  Debt-free in:      {_years_months(plan.months)}")
    else:
        lines.append(
            f"  Debt-free in:      NEVER at this pace "
            f"(still owes {indian_format(plan.final_balance)} "
            f"after {_years_months(plan.months)})"
        )
    lines.append(f"  Total you pay:     {indian_format(plan.total_paid)}")
    lines.append(
        f"  Interest + GST:    {indian_format(plan.total_cost)} "
        f"(interest {indian_format(plan.total_interest)}, "
        f"GST {indian_format(plan.total_gst)})"
    )
    if len(cards) > 1 and plan.cleared_month:
        cleared = ", ".join(
            f"{name} in month {m}"
            for name, m in sorted(plan.cleared_month.items(), key=lambda kv: kv[1])
        )
        lines.append(f"  Cards clear:       {cleared}")
    if plan.minimum_shortfall_months:
        lines.append(
            f"  WARNING: in {plan.minimum_shortfall_months} month(s) your "
            "budget does not even cover all the minimum dues. The unpaid "
            "minimum means late fees and a credit-score hit — raise the "
            "budget or talk to the bank before that month arrives."
        )
    return lines


def build_parser():
    parser = argparse.ArgumentParser(
        prog="minimum-due-escape",
        description=(
            "See how long a credit-card bill really takes to clear if you "
            "pay only the minimum due, and what fixed monthly payment "
            "actually gets you out."
        ),
    )
    parser.add_argument("--csv", help="CSV file with one row per card")
    parser.add_argument("--balance", help="single card: total amount due, e.g. 50000")
    parser.add_argument("--name", default="My card", help="single card: name")
    parser.add_argument(
        "--rate-monthly", help="single card: interest %% per month, e.g. 3.5"
    )
    parser.add_argument(
        "--rate-annual", help="single card: interest %% per year, e.g. 42"
    )
    parser.add_argument("--min-percent", default="5",
                        help="minimum due as %% of balance (default 5)")
    parser.add_argument("--min-floor", default="200",
                        help="minimum due floor in rupees (default 200)")
    parser.add_argument("--monthly-spend", default="0",
                        help="new spending added every month (default 0)")
    parser.add_argument(
        "--budget",
        help="fixed amount you can pay every month across all cards, e.g. 8000",
    )
    parser.add_argument(
        "--strategy", choices=["avalanche", "snowball", "both"], default="both",
        help="where extra money goes (default: show both)",
    )
    parser.add_argument("--emi-rate-annual",
                        help="compare converting to EMI at this %% per year")
    parser.add_argument("--emi-months", type=int, default=24,
                        help="EMI tenure in months (default 24)")
    parser.add_argument("--emi-fee-percent", default="0",
                        help="EMI processing fee as %% of balance (default 0)")
    parser.add_argument("--show-months", type=int, default=0, metavar="N",
                        help="also print the first N months of the escape plan")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.csv:
            with open(args.csv, encoding="utf-8-sig") as handle:
                cards = load_cards_csv(handle.read())
        elif args.balance:
            if args.rate_monthly:
                monthly = Decimal(str(args.rate_monthly).rstrip("%"))
            elif args.rate_annual:
                monthly = Decimal(str(args.rate_annual).rstrip("%")) / Decimal(12)
            else:
                print("Give --rate-monthly (e.g. 3.5) or --rate-annual (e.g. 42).",
                      file=sys.stderr)
                return 2
            cards = [Card(
                name=args.name, balance=args.balance,
                monthly_rate_percent=monthly, min_percent=args.min_percent,
                min_floor=args.min_floor, monthly_spend=args.monthly_spend,
            )]
        else:
            print("Give --csv cards.csv, or --balance with a rate. "
                  "See --help.", file=sys.stderr)
            return 2
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    total_balance = sum((c.balance for c in cards), Decimal(0))
    print(f"You owe {indian_format(total_balance)} across {len(cards)} card(s).")
    for card in cards:
        print(
            f"  {card.name}: {indian_format(card.balance)} at "
            f"{card.monthly_rate_percent}%/month "
            f"({card.effective_monthly_percent:.2f}% after GST on interest), "
            f"minimum due now {indian_format(card.minimum_due(card.balance))}"
        )
    print()

    minimum_plan = simulate(cards, strategy="minimum")
    for line in _plan_lines("IF YOU PAY ONLY THE MINIMUM DUE:", minimum_plan, cards):
        print(line)
    print()

    escape_plans = []
    if args.budget:
        strategies = (
            ["avalanche", "snowball"] if args.strategy == "both"
            else [args.strategy]
        )
        for strategy in strategies:
            try:
                plan = simulate(cards, monthly_budget=args.budget,
                                strategy=strategy)
            except ValueError as exc:
                print(f"Error: {exc}", file=sys.stderr)
                return 2
            escape_plans.append(plan)
            label = {
                "avalanche": "costliest card first (cheapest overall)",
                "snowball": "smallest balance first (quick wins)",
            }[strategy]
            for line in _plan_lines(
                f"IF YOU PAY {indian_format(Decimal(str(args.budget).replace(',', '')))}"
                f" EVERY MONTH — {label}:", plan, cards,
            ):
                print(line)
            first = ", ".join(
                f"{name} {indian_format(amount)}"
                for name, amount in plan.first_month_payments.items()
                if amount > 0
            )
            print(f"  Month 1 split:     {first}")
            if minimum_plan.cleared and plan.cleared:
                saved = minimum_plan.total_cost - plan.total_cost
                sooner = minimum_plan.months - plan.months
                print(
                    f"  vs minimum-only:   saves {indian_format(saved)} in "
                    f"interest+GST, debt-free {sooner} months sooner"
                )
            print()
    else:
        print("Tip: add --budget 8000 (what you can pay monthly) to see "
              "your escape plan.")
        print()

    if args.emi_rate_annual:
        emi, _total, cost = emi_comparison(
            total_balance, args.emi_rate_annual, args.emi_months,
            args.emi_fee_percent,
        )
        print(
            f"EMI CONVERSION at {args.emi_rate_annual}%/year for "
            f"{args.emi_months} months: {indian_format(emi)}/month, "
            f"interest+fee {indian_format(cost)} total."
        )
        print("  (Only worth it if you stop using the card; a fresh balance "
              "on top of an EMI is how people end up with two debts.)")
        print()

    if args.show_months and escape_plans:
        plan = escape_plans[0]
        print(f"First {min(args.show_months, len(plan.rows))} months "
              f"({plan.strategy}):")
        for row in plan.rows[: args.show_months]:
            print(
                f"  Month {row.month:>3}: pay {indian_format(row.paid)}, "
                f"interest+GST added {indian_format(row.interest + row.gst)}, "
                f"still owe {indian_format(row.balance_after)}"
            )
        print()

    print("Estimate only: your bank charges interest daily from each "
          "transaction date, so its exact figure will differ a little. "
          "Stop new spending on a card you are clearing — with a carried "
          "balance there is no interest-free period.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
