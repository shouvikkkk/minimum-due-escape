import unittest
from decimal import Decimal

from minimum_due_escape.core import (
    Card,
    emi_comparison,
    indian_format,
    load_cards_csv,
    parse_amount,
    simulate,
)


def card(balance="50000", rate="3.5", **kw):
    return Card(name="Test", balance=balance, monthly_rate_percent=rate, **kw)


class TestParsing(unittest.TestCase):
    def test_indian_amounts(self):
        self.assertEqual(parse_amount("₹1,00,000"), Decimal("100000"))
        self.assertEqual(parse_amount("Rs. 500/-"), Decimal("500"))
        self.assertEqual(parse_amount("12,500.50"), Decimal("12500.50"))
        self.assertEqual(parse_amount(750), Decimal("750"))

    def test_bad_amount(self):
        with self.assertRaises(ValueError):
            parse_amount("lots")

    def test_indian_format(self):
        self.assertEqual(indian_format(Decimal("100000")), "₹1,00,000")
        self.assertEqual(indian_format(Decimal("12345678")), "₹1,23,45,678")
        self.assertEqual(indian_format(Decimal("999")), "₹999")
        self.assertEqual(indian_format(Decimal("1000.6")), "₹1,001")


class TestMinimumOnly(unittest.TestCase):
    def test_fifty_thousand_trap(self):
        # ₹50,000 at 3.5%/month, 5% minimum, ₹200 floor: the well-known
        # shape is 20+ years and interest several times the bill.
        plan = simulate([card()], strategy="minimum")
        self.assertTrue(plan.cleared)
        self.assertGreater(plan.months, 240)
        self.assertGreater(plan.total_cost, Decimal("150000"))
        # Everything paid is principal + interest + GST.
        self.assertAlmostEqual(
            float(plan.total_paid),
            float(Decimal("50000") + plan.total_cost),
            places=2,
        )

    def test_minimum_below_interest_never_clears(self):
        # 2% minimum vs 3.75% interest (+GST): balance grows forever.
        plan = simulate(
            [card(balance="20000", rate="3.75", min_percent="2")],
            strategy="minimum",
        )
        self.assertFalse(plan.cleared)
        self.assertGreater(plan.final_balance, Decimal("20000"))

    def test_zero_balance(self):
        plan = simulate([card(balance="0")], strategy="minimum")
        self.assertTrue(plan.cleared)
        self.assertEqual(plan.months, 0)

    def test_small_balance_clears_at_floor(self):
        plan = simulate([card(balance="150")], strategy="minimum")
        self.assertTrue(plan.cleared)
        self.assertEqual(plan.months, 1)
        self.assertEqual(plan.total_paid, Decimal("150"))


class TestBudgetPlans(unittest.TestCase):
    def test_fixed_budget_beats_minimum(self):
        minimum = simulate([card()], strategy="minimum")
        escape = simulate([card()], monthly_budget="8000", strategy="avalanche")
        self.assertTrue(escape.cleared)
        self.assertLess(escape.months, 12)
        self.assertLess(escape.total_cost, minimum.total_cost / 10)

    def test_budget_below_interest_never_clears(self):
        # Interest+GST on ₹50,000 at 3.5% is about ₹2,065/month.
        plan = simulate([card()], monthly_budget="1500", strategy="avalanche")
        self.assertFalse(plan.cleared)

    def test_avalanche_not_worse_than_snowball(self):
        cards = [
            Card("Cheap big", "60000", "2.5"),
            Card("Costly small", "8000", "3.75"),
        ]
        avalanche = simulate(cards, monthly_budget="10000", strategy="avalanche")
        snowball = simulate(cards, monthly_budget="10000", strategy="snowball")
        self.assertTrue(avalanche.cleared and snowball.cleared)
        self.assertLessEqual(avalanche.total_cost, snowball.total_cost)

    def test_extra_goes_to_costliest_first(self):
        cards = [
            Card("Cheap big", "60000", "2.5"),
            Card("Costly small", "8000", "3.75"),
        ]
        plan = simulate(cards, monthly_budget="10000", strategy="avalanche")
        # Minimums: 3000 + 400; extra 6600 all to the costly card.
        self.assertEqual(plan.first_month_payments["Costly small"],
                         Decimal("7000"))
        self.assertEqual(plan.first_month_payments["Cheap big"],
                         Decimal("3000"))

    def test_rollover_after_card_clears(self):
        cards = [Card("A", "5000", "3.5"), Card("B", "5000", "3.5")]
        plan = simulate(cards, monthly_budget="6000", strategy="snowball")
        self.assertTrue(plan.cleared)
        self.assertEqual(set(plan.cleared_month), {"A", "B"})
        self.assertLess(plan.months, 4)

    def test_budget_below_minimums_is_flagged(self):
        cards = [Card("A", "60000", "3.5"), Card("B", "40000", "3.5")]
        plan = simulate(cards, monthly_budget="3000", strategy="avalanche")
        self.assertGreater(plan.minimum_shortfall_months, 0)

    def test_monthly_spend_keeps_debt_alive(self):
        plan = simulate(
            [card(balance="10000", monthly_spend="5000")],
            monthly_budget="4000", strategy="avalanche",
        )
        self.assertFalse(plan.cleared)

    def test_bad_inputs(self):
        with self.assertRaises(ValueError):
            simulate([card()], monthly_budget="0", strategy="avalanche")
        with self.assertRaises(ValueError):
            simulate([card()], strategy="avalanche")  # no budget
        with self.assertRaises(ValueError):
            Card("X", "1000", "42")  # yearly rate passed as monthly


class TestEmi(unittest.TestCase):
    def test_emi_cheaper_than_revolving(self):
        emi, _total, cost = emi_comparison("50000", "14", 24, "1")
        self.assertGreater(emi, Decimal("2300"))
        self.assertLess(emi, Decimal("2500"))
        self.assertLess(cost, Decimal("10000"))

    def test_zero_rate_emi(self):
        emi, total, cost = emi_comparison("12000", "0", 12)
        self.assertEqual(emi, Decimal("1000"))
        self.assertEqual(cost, Decimal("0"))


class TestCsv(unittest.TestCase):
    def test_messy_csv(self):
        text = (
            "Card,Outstanding,Rate Annual,Minimum Percent,Minimum Floor\n"
            'HDFC,"₹60,000",42,5,200\n'
            "SBI,20000,40.2,5,200\n"
        )
        cards = load_cards_csv(text)
        self.assertEqual(len(cards), 2)
        self.assertEqual(cards[0].balance, Decimal("60000"))
        self.assertEqual(cards[0].monthly_rate_percent, Decimal("3.5"))

    def test_csv_missing_rate_names_line(self):
        text = "name,balance\nHDFC,60000\n"
        with self.assertRaises(ValueError) as ctx:
            load_cards_csv(text)
        self.assertIn("line 2", str(ctx.exception))

    def test_csv_no_balance_column(self):
        with self.assertRaises(ValueError):
            load_cards_csv("name,rate_monthly_percent\nHDFC,3.5\n")


if __name__ == "__main__":
    unittest.main()
