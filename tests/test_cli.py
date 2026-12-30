import io
import unittest
from contextlib import redirect_stderr, redirect_stdout

from minimum_due_escape.cli import main


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class TestCli(unittest.TestCase):
    def test_single_card_with_budget(self):
        code, out, _ = run([
            "--balance", "50000", "--rate-monthly", "3.5", "--budget", "8000",
        ])
        self.assertEqual(code, 0)
        self.assertIn("ONLY THE MINIMUM DUE", out)
        self.assertIn("EVERY MONTH", out)
        self.assertIn("saves", out)

    def test_annual_rate_and_emi(self):
        code, out, _ = run([
            "--balance", "50000", "--rate-annual", "42",
            "--emi-rate-annual", "14", "--emi-months", "24",
        ])
        self.assertEqual(code, 0)
        self.assertIn("EMI CONVERSION", out)
        self.assertIn("Tip: add --budget", out)

    def test_missing_rate_is_error(self):
        code, _out, err = run(["--balance", "50000"])
        self.assertEqual(code, 2)
        self.assertIn("rate", err)

    def test_no_input_is_error(self):
        code, _out, _err = run([])
        self.assertEqual(code, 2)

    def test_show_months(self):
        code, out, _ = run([
            "--balance", "20000", "--rate-monthly", "3.5",
            "--budget", "5000", "--show-months", "3",
        ])
        self.assertEqual(code, 0)
        self.assertIn("Month   1", out)


if __name__ == "__main__":
    unittest.main()
