"""Core maths for minimum-due-escape.

Model (stated plainly, because every bank differs a little):
- Each month you pay on the due date. Whatever is still owed after that
  payment is charged one month of interest at the card's monthly rate,
  plus 18% GST on that interest. Both are added to the balance.
- The minimum due is ``min_percent`` of the statement balance or
  ``min_floor`` rupees, whichever is higher (never more than the balance).
  Some issuers add taxes/EMI instalments on top of that; if yours does,
  raise ``min_floor`` to cover it.
- New spending (``monthly_spend``) is added after the payment and is
  charged interest that same month, because once you carry a balance the
  interest-free period is gone and new purchases attract interest from
  their transaction date.

This is an estimate for planning, not your bank's exact figure: banks
charge interest daily from each transaction date and allocate payments in
their own order. The shape of the answer (months, total interest) is what
matters, and that shape is robust to those details.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

GST_ON_INTEREST = Decimal("0.18")
MAX_MONTHS = 600  # 50 years; beyond this we say "does not clear"
ZERO = Decimal("0")


def parse_amount(text) -> Decimal:
    """Parse messy money text: '₹1,00,000', 'Rs. 500/-', '12,500.50', 750."""
    if isinstance(text, Decimal):
        return text
    if isinstance(text, (int, float)):
        return Decimal(str(text))
    cleaned = str(text).strip()
    cleaned = re.sub(r"(?i)^(rs\.?|inr|₹)\s*", "", cleaned)
    cleaned = cleaned.replace("/-", "").replace(",", "").replace(" ", "")
    if cleaned in ("", "-", "."):
        raise ValueError(f"not an amount: {text!r}")
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        raise ValueError(f"not an amount: {text!r}") from None


def parse_percent(text) -> Decimal:
    """Parse '3.5%', '3.5', '0.035' is NOT guessed: plain numbers are percent.

    A value like '3.5' means 3.5%. If someone writes a fraction they must
    write the percent form, so the tool never silently misreads a rate by
    100x in either direction.
    """
    cleaned = str(text).strip().rstrip("%").strip()
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        raise ValueError(f"not a percent: {text!r}") from None


@dataclass
class Card:
    name: str
    balance: Decimal
    monthly_rate_percent: Decimal  # e.g. Decimal("3.5") = 3.5% a month
    min_percent: Decimal = Decimal("5")
    min_floor: Decimal = Decimal("200")
    monthly_spend: Decimal = ZERO

    def __post_init__(self):
        self.balance = parse_amount(self.balance)
        self.monthly_rate_percent = parse_percent(self.monthly_rate_percent)
        self.min_percent = parse_percent(self.min_percent)
        self.min_floor = parse_amount(self.min_floor)
        self.monthly_spend = parse_amount(self.monthly_spend)
        if self.balance < 0:
            raise ValueError(f"{self.name}: balance cannot be negative")
        if self.monthly_rate_percent < 0 or self.monthly_rate_percent > 20:
            raise ValueError(
                f"{self.name}: monthly rate {self.monthly_rate_percent}% looks "
                "wrong (cards are usually 2.5-4% a month; if you have the "
                "yearly rate, divide by 12 or use rate_annual_percent)"
            )
        if self.min_percent <= 0 or self.min_percent > 100:
            raise ValueError(f"{self.name}: minimum percent must be 0-100")
        if self.min_floor < 0 or self.monthly_spend < 0:
            raise ValueError(f"{self.name}: floor/spend cannot be negative")

    @property
    def monthly_rate(self) -> Decimal:
        return self.monthly_rate_percent / Decimal(100)

    @property
    def effective_monthly_percent(self) -> Decimal:
        """Rate after GST on the interest — the number that decides escape."""
        return self.monthly_rate_percent * (1 + GST_ON_INTEREST)

    def minimum_due(self, balance: Decimal) -> Decimal:
        if balance <= 0:
            return ZERO
        due = max(balance * self.min_percent / Decimal(100), self.min_floor)
        return min(due, balance)


@dataclass
class MonthRow:
    month: int
    paid: Decimal
    interest: Decimal
    gst: Decimal
    balance_after: Decimal
    payments: dict = field(default_factory=dict)


@dataclass
class Plan:
    strategy: str
    cleared: bool
    months: int
    total_paid: Decimal
    total_interest: Decimal
    total_gst: Decimal
    final_balance: Decimal
    rows: list = field(default_factory=list)
    cleared_month: dict = field(default_factory=dict)  # card name -> month
    minimum_shortfall_months: int = 0  # months budget < sum of minimums
    first_month_payments: dict = field(default_factory=dict)

    @property
    def total_cost(self) -> Decimal:
        """Interest + GST: the price of borrowing, over and above the bill."""
        return self.total_interest + self.total_gst


def _target_order(cards, balances, strategy):
    live = [i for i, b in enumerate(balances) if b > 0]
    if strategy == "avalanche":  # costliest card first
        live.sort(key=lambda i: (-cards[i].effective_monthly_percent, balances[i]))
    elif strategy == "snowball":  # smallest balance first
        live.sort(key=lambda i: (balances[i], -cards[i].effective_monthly_percent))
    return live


def simulate(cards, monthly_budget=None, strategy="avalanche") -> Plan:
    """Simulate month by month.

    strategy="minimum": pay only each card's minimum due (budget ignored).
    strategy="avalanche"/"snowball": pay every minimum first, then throw
    the rest of ``monthly_budget`` at the target card; when a card clears,
    its money rolls to the next target automatically.
    """
    if strategy not in ("minimum", "avalanche", "snowball"):
        raise ValueError(f"unknown strategy: {strategy}")
    if strategy != "minimum":
        if monthly_budget is None:
            raise ValueError("a monthly budget is needed for this strategy")
        monthly_budget = parse_amount(monthly_budget)
        if monthly_budget <= 0:
            raise ValueError("monthly budget must be more than zero")

    balances = [c.balance for c in cards]
    initial_total = sum(balances, ZERO)
    rows, cleared_month = [], {}
    total_paid = total_interest = total_gst = ZERO
    shortfall_months = 0
    first_payments = {}

    if initial_total == 0:
        return Plan(strategy, True, 0, ZERO, ZERO, ZERO, ZERO)

    month = 0
    while month < MAX_MONTHS:
        month += 1
        payments = [ZERO] * len(cards)
        minimums = [cards[i].minimum_due(balances[i]) for i in range(len(cards))]

        if strategy == "minimum":
            payments = list(minimums)
        else:
            budget_left = monthly_budget
            if sum(minimums, ZERO) > monthly_budget:
                shortfall_months += 1
            # Minimums first, in the order cards were listed.
            for i in range(len(cards)):
                pay = min(minimums[i], budget_left)
                payments[i] = pay
                budget_left -= pay
            # Extra money at the target card(s), cascading as cards clear.
            while budget_left > 0:
                order = _target_order(
                    cards,
                    [balances[i] - payments[i] for i in range(len(cards))],
                    strategy,
                )
                if not order:
                    break
                i = order[0]
                extra = min(balances[i] - payments[i], budget_left)
                payments[i] += extra
                budget_left -= extra

        month_interest = month_gst = ZERO
        for i, card in enumerate(cards):
            balances[i] -= payments[i]
            if balances[i] > 0 or card.monthly_spend > 0:
                balances[i] += card.monthly_spend
                interest = balances[i] * card.monthly_rate
                gst = interest * GST_ON_INTEREST
                balances[i] += interest + gst
                month_interest += interest
                month_gst += gst
            if balances[i] <= 0:
                balances[i] = ZERO
                if card.name not in cleared_month and card.balance > 0:
                    cleared_month[card.name] = month

        paid = sum(payments, ZERO)
        total_paid += paid
        total_interest += month_interest
        total_gst += month_gst
        if month == 1:
            first_payments = {
                cards[i].name: payments[i] for i in range(len(cards))
            }
        rows.append(
            MonthRow(
                month=month,
                paid=paid,
                interest=month_interest,
                gst=month_gst,
                balance_after=sum(balances, ZERO),
                payments={cards[i].name: payments[i] for i in range(len(cards))},
            )
        )
        if sum(balances, ZERO) == 0:
            return Plan(
                strategy, True, month, total_paid, total_interest, total_gst,
                ZERO, rows, cleared_month, shortfall_months, first_payments,
            )
        # Runaway guard: balance exploding means payments never catch up.
        if sum(balances, ZERO) > initial_total * 100 and month > 24:
            break

    return Plan(
        strategy, False, month, total_paid, total_interest, total_gst,
        sum(balances, ZERO), rows, cleared_month, shortfall_months,
        first_payments,
    )


def emi_comparison(principal, annual_rate_percent, months, fee_percent=ZERO):
    """Cost of converting the balance to a fixed EMI loan instead.

    Returns (emi, total_paid_including_fee, total_interest_and_fee).
    """
    principal = parse_amount(principal)
    annual = parse_percent(annual_rate_percent)
    fee_percent = parse_percent(fee_percent)
    if months <= 0:
        raise ValueError("EMI months must be more than zero")
    r = annual / Decimal(1200)
    if r == 0:
        emi = principal / months
    else:
        factor = (1 + r) ** months
        emi = principal * r * factor / (factor - 1)
    fee = principal * fee_percent / Decimal(100)
    fee_with_gst = fee * (1 + GST_ON_INTEREST)
    total = emi * months + fee_with_gst
    return emi, total, total - principal


_HEADER_ALIASES = {
    "name": "name", "card": "name", "card_name": "name",
    "balance": "balance", "outstanding": "balance", "due": "balance",
    "total_due": "balance", "amount": "balance",
    "rate_monthly_percent": "rate_monthly_percent",
    "monthly_rate": "rate_monthly_percent",
    "rate_monthly": "rate_monthly_percent",
    "rate_annual_percent": "rate_annual_percent",
    "annual_rate": "rate_annual_percent",
    "rate_annual": "rate_annual_percent", "apr": "rate_annual_percent",
    "min_percent": "min_percent", "minimum_percent": "min_percent",
    "min_floor": "min_floor", "minimum_floor": "min_floor",
    "monthly_spend": "monthly_spend", "spend": "monthly_spend",
    "new_spend": "monthly_spend",
}


def load_cards_csv(text: str):
    """Load cards from CSV text with forgiving headers and messy amounts."""
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise ValueError("the CSV file is empty")
    mapping = {}
    for raw in reader.fieldnames:
        key = re.sub(r"[^a-z0-9]+", "_", raw.strip().lower()).strip("_")
        if key in _HEADER_ALIASES:
            mapping[raw] = _HEADER_ALIASES[key]
    if "balance" not in mapping.values():
        raise ValueError("CSV needs a balance column (balance/outstanding/due)")

    cards = []
    for line_no, row in enumerate(reader, start=2):
        data = {mapping[k]: (v or "").strip() for k, v in row.items() if k in mapping}
        if not any(data.values()):
            continue
        name = data.get("name") or f"Card {len(cards) + 1}"
        try:
            if data.get("rate_monthly_percent"):
                monthly = parse_percent(data["rate_monthly_percent"])
            elif data.get("rate_annual_percent"):
                monthly = parse_percent(data["rate_annual_percent"]) / Decimal(12)
            else:
                raise ValueError("missing rate (rate_monthly_percent or rate_annual_percent)")
            cards.append(
                Card(
                    name=name,
                    balance=data["balance"],
                    monthly_rate_percent=monthly,
                    min_percent=data.get("min_percent") or "5",
                    min_floor=data.get("min_floor") or "200",
                    monthly_spend=data.get("monthly_spend") or "0",
                )
            )
        except ValueError as exc:
            raise ValueError(f"line {line_no} ({name}): {exc}") from None
    if not cards:
        raise ValueError("no card rows found in the CSV")
    return cards


def indian_format(amount) -> str:
    """₹1,00,000 style grouping, rounded to the rupee."""
    value = int(Decimal(amount).quantize(Decimal("1")))
    sign = "-" if value < 0 else ""
    digits = str(abs(value))
    if len(digits) <= 3:
        grouped = digits
    else:
        head, tail = digits[:-3], digits[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        grouped = ",".join(parts + [tail])
    return f"{sign}₹{grouped}"
