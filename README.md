# minimum-due-escape

**Your credit-card bill shows two numbers: total due and minimum due. This tool shows what the minimum due really costs you — and the fixed monthly payment that actually gets you out.**

Paying only the minimum keeps your account regular. It does not clear your debt. As Business Standard put it in October 2026: "The minimum due is a late fee shield. It is not a repayment plan." ([source](https://www.business-standard.com/amp/finance/personal-finance/paying-only-the-minimum-credit-card-bill-here-s-what-it-may-cost-you-126102301286_1.html)) Indian cards typically charge 2.5–4% interest **per month** on a carried balance, plus 18% GST on that interest — and once you carry any balance, the interest-free period stops, so even new purchases attract interest from the day you make them.

Bank statements print the minimum due in big type. Nobody prints "this will take 22 years." This tool does, offline, for all your cards together, without uploading your statements anywhere.

## The shock, in one example

A ₹50,000 bill at 3.5% a month, paying only the 5% minimum due, no new spending:

```
IF YOU PAY ONLY THE MINIMUM DUE:
  Debt-free in:      273 months (22 yr 9 mo)
  Total you pay:     ₹2,21,445
  Interest + GST:    ₹1,71,445 (interest ₹1,45,292, GST ₹26,153)
```

You pay more than four times the bill. The minimum shrinks as the balance shrinks, which is exactly why it takes decades.

Same bill, a fixed ₹8,000 a month instead:

```
IF YOU PAY ₹8,000 EVERY MONTH — costliest card first (cheapest overall):
  Debt-free in:      8 months
  Total you pay:     ₹56,318
  Interest + GST:    ₹6,318 (interest ₹5,355, GST ₹964)
  vs minimum-only:   saves ₹1,65,126 in interest+GST, debt-free 265 months sooner
```

## How to use it

You need Python 3.10 or newer. No installation, no account, no internet:

```bash
git clone https://github.com/shouvikkkk/minimum-due-escape
cd minimum-due-escape
python3 -m minimum_due_escape --balance 50000 --rate-monthly 3.5 --budget 8000
```

- `--balance` — total amount due on the card
- `--rate-monthly` — interest % per month from your statement/MITC (commonly 3.35–3.75). If you only know the yearly rate, use `--rate-annual 42` instead.
- `--budget` — what you can actually pay every month
- `--min-percent` / `--min-floor` — your card's minimum-due formula (default 5% or ₹200, whichever is higher)
- `--monthly-spend` — new spending you will keep adding each month (default 0; try it and watch the plan break — that is the point)
- `--emi-rate-annual 14 --emi-months 24 --emi-fee-percent 1` — also compare converting the balance to a bank EMI
- `--show-months 6` — print the first months so you can see the balance move

### More than one card?

Put them in a CSV file (see `examples/cards.csv`) and give one monthly budget for all of them:

```csv
name,balance,rate_monthly_percent,min_percent,min_floor
HDFC card,60000,3.75,5,200
SBI card,20000,3.35,5,200
```

```bash
python3 -m minimum_due_escape --csv examples/cards.csv --budget 12000
```

The tool pays every card's minimum first (missing a minimum means late fees), then throws the rest of your budget at one target card. It shows both orders:

- **Costliest card first** (avalanche) — cheapest overall, less interest.
- **Smallest balance first** (snowball) — one card gone quickly, which keeps some people going.

When a card clears, its money automatically rolls to the next one. If your budget does not even cover all the minimum dues in some month, the tool warns you plainly instead of pretending the plan works. And if your payment is smaller than the monthly interest, it says the debt **never** clears at that pace — because with some cards the minimum percentage (2%) is lower than the interest rate, so paying the minimum makes the balance grow.

## How the maths works

Each month: you pay on the due date; whatever is still owed is charged one month of interest at the card's rate, plus 18% GST on that interest; both are added to the balance. New spending is added after the payment and charged interest the same month, because a carried balance kills the interest-free period.

## Honest limitations

- **Estimate, not your bank's figure.** Banks charge interest daily from each transaction date and allocate payments in their own order (some add taxes and EMI instalments on top of the minimum-due percentage). Your exact rupees will differ a little; the months and the size of the interest will not.
- Late fees are not modelled. Paying less than the minimum is treated as a warning, not priced.
- It assumes the rate and your budget stay the same, and that you stop new spending unless you tell it otherwise with `--monthly-spend`.
- This is arithmetic, not financial advice. If the numbers say you cannot cover the minimums, talk to your bank about restructuring before you miss payments — that conversation is cheaper than the interest.

## Why not just use a website calculator?

Single-card web calculators exist and the maths is not secret. The gap is: all your cards together, your real monthly budget, the order to attack them in, the never-clears warning, and an EMI comparison — without typing your debts into a stranger's website. This runs on your computer and forgets everything when it exits.

## Tests

```bash
python3 -m unittest discover -s tests
```

25 tests: the ₹50,000 minimum-only trap (22+ years, interest over 3x the bill), minimum-below-interest never clearing, budget-below-interest, avalanche vs snowball ordering and rollover, budget-below-minimums warning, EMI comparison, messy Indian amounts (`₹1,00,000`, `Rs. 500/-`), and forgiving CSV headers.

## License

MIT. Copyright (c) 2026 Shouvik Maji.
