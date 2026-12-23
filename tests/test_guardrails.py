import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from sync.guardrails import GOALS_DEFAULT, alerts, load, main, push_text

TODAY = date(2027, 1, 12)  # a Tuesday, not the 1st or 15th


def acct(**kw):
    return {"type": "credit", "balance": -1000, **kw}


def data(before=None, new=None, accounts=None, budgets=None, goals=None):
    before, new = before or {}, new or {}
    g = {**GOALS_DEFAULT, **(goals or {})}
    return dict(accounts=accounts or {"c1": acct(name="Reserve", last4="1983", apr=28, payment=40, owner="Marlys"),
                                      "c2": acct(name="Freedom", last4="2370", payInFull=True, balance=-50),
                                      "k1": {"type": "checking", "balance": 500},
                                      "b1": {"type": "checking", "balance": 900, "business": True}},
                before=before, after={**before, **new}, new=new, goals=g, budgets=budgets or [])


def txn(acct_id, day, amount, category, payee="SHOP", pending=False):
    return {"accountId": acct_id, "date": day, "amount": amount, "category": category, "payee": payee, "pending": pending}


class BudgetTest(unittest.TestCase):
    budgets = [{"category": "Dining", "limit": 900}]

    def test_warns_once_when_crossing_75_percent(self):
        before = {"a": txn("c2", "2027-01-05", -600, "Dining")}
        new = {"b": txn("c2", "2027-01-11", -100, "Dining")}
        lines = alerts(data(before, new, budgets=self.budgets), TODAY)
        self.assertTrue(any("Heads up: Dining is at 78%" in l for l in lines), lines)
        # the next morning nothing new crossed, so it stays quiet
        again = alerts(data({**before, **new}, {}, budgets=self.budgets), TODAY)
        self.assertFalse(any("Dining" in l for l in again))

    def test_over_budget_and_no_warning_after_the_20th(self):
        before = {"a": txn("c2", "2027-01-05", -800, "Dining")}
        lines = alerts(data(before, {"b": txn("c2", "2027-01-21", -150, "Dining")}, budgets=self.budgets), date(2027, 1, 22))
        self.assertTrue(any(l.startswith("Over budget: Dining") for l in lines))
        late = alerts(data({}, {"b": txn("c2", "2027-01-21", -700, "Dining")}, budgets=self.budgets), date(2027, 1, 22))
        self.assertFalse(any("Heads up" in l for l in late))

    def test_business_budget_lines(self):
        goals = {"bizLines": [{"id": "travel", "name": "Travel & client meals", "amount": 1000, "cats": ["Travel & Meals"]}]}
        lines = alerts(data({}, {"x": txn("b1", "2027-01-10", -1200, "Travel & Meals")}, goals=goals), TODAY)
        self.assertTrue(any("Over budget: Get In Tune Travel & client meals" in l for l in lines))


class ChargeTest(unittest.TestCase):
    def test_big_charge_posted_only(self):
        self.assertTrue(any(l.startswith("Big charge: $450.00") for l in alerts(data({}, {"x": txn("c2", "2027-01-11", -450, "Shopping")}), TODAY)))
        self.assertFalse(any("Big charge" in l for l in alerts(data({}, {"x": txn("c2", "2027-01-11", -450, "Shopping", pending=True)}), TODAY)))
        self.assertFalse(any("Big charge" in l for l in alerts(data({}, {"x": txn("b1", "2027-01-11", -3000, "Contractors")}), TODAY)))

    def test_new_subscription_only_for_a_new_merchant(self):
        old = {"o": txn("c2", "2026-12-11", -10, "Subscriptions", payee="NETFLIX")}
        self.assertFalse(any("subscription" in l for l in alerts(data(old, {"n": txn("c2", "2027-01-11", -10, "Subscriptions", payee="NETFLIX")}), TODAY)))
        self.assertTrue(any("New subscription?" in l for l in alerts(data(old, {"n": txn("c2", "2027-01-11", -8, "Subscriptions", payee="NEWAPP")}), TODAY)))

    def test_nudge_for_cards_that_carry_a_balance(self):
        lines = alerts(data({}, {"x": txn("c1", "2027-01-11", -20, "Dining"), "y": txn("c2", "2027-01-11", -20, "Dining")}), TODAY)
        nudge = [l for l in lines if l.startswith("New charges on cards that carry a balance")]
        self.assertEqual(len(nudge), 1)
        self.assertIn("Reserve ·1983 (Marlys) $20.00", nudge[0])
        self.assertNotIn("Freedom", nudge[0])


class ReminderTest(unittest.TestCase):
    def test_card_due_in_three_days_unless_paid(self):
        accounts = {"c1": acct(name="Reserve", last4="1983", payment=40, dueDay=15)}
        lines = alerts(data(accounts=accounts), TODAY)
        self.assertIn("Reserve ·1983 is due Jan 15: pay at least $40.00.", lines)
        paid = {"p": txn("c1", "2027-01-02", 40, "Transfer", payee="PAYMENT THANK YOU")}
        self.assertFalse(any("due" in l for l in alerts(data(paid, accounts=accounts), TODAY)))

    def test_payday_moves(self):
        lines = alerts(data({}, {"g": txn("b1", "2027-01-11", 5000, "Contract Income"), "h": txn("k1", "2027-01-11", 3000, "Income")}), TODAY)
        self.assertIn("Get In Tune got $5,000.00 (Contract Income). Move $1,000.00 (20%) to the tax savings account.", lines)
        self.assertTrue(any(l.startswith("Pay landed: $3,000.00. Move $450") for l in lines))

    def test_friday_payoff(self):
        friday = date(2027, 1, 15)
        before = {"a": txn("c1", "2027-01-09", -30, "Dining"), "b": txn("c1", "2027-01-14", -20, "Dining"),
                  "r": txn("c1", "2027-01-10", 5, "Dining"), "p": txn("c1", "2027-01-12", 500, "Transfer", payee="AUTOPAY"),
                  "old": txn("c1", "2027-01-07", -99, "Dining")}
        lines = alerts(data(before), friday)
        self.assertIn("Friday payoff (Jan 8–Jan 14): Reserve ·1983 (Marlys) $45.00. Total $45.00.", lines)
        self.assertFalse(any("Friday" in l for l in alerts(data(before), TODAY)))

    def test_friday_payoff_keeps_a_friends_share_on_the_card(self):
        before = {"a": txn("c2", "2027-01-10", -100, "Dining"),
                  "m_split_a": {**txn("c2", "2027-01-10", 40, "Dining"), "manual": True}}
        lines = alerts(data(before), date(2027, 1, 15))
        self.assertTrue(any("$100.00" in l for l in lines if l.startswith("Friday payoff")), lines)

    def test_first_of_month_report(self):
        before = {"a": txn("c1", "2027-01-05", -1000, "Dining"), "p": txn("c1", "2027-01-20", 300, "Transfer", payee="PAYMENT")}
        lines = alerts(data(before, budgets=[{"category": "Dining", "limit": 900}]), date(2027, 2, 1))
        self.assertTrue(lines[0].startswith("January report card: household spent $1,000 of $900 budgeted (over: Dining $100). Paid $300"), lines)
        self.assertTrue(any("then extra: $960 on Reserve ·1983 (Marlys) (28%)." in l for l in lines), lines)

    def test_fifteenth_business_income(self):
        lines = alerts(data({"g": txn("b1", "2027-01-05", 5000, "Contract Income")}), date(2027, 1, 15))
        self.assertTrue(any(l.startswith("Get In Tune has brought in $5,000") for l in lines))


class HouseholdCopyTest(unittest.TestCase):
    """Hunter's emailed copy (home=True) keeps household alerts and leaves out everything about Get In Tune."""

    def test_leaves_out_business(self):
        goals = {"bizLines": [{"name": "Travel", "amount": 100, "cats": ["Travel & Meals"]}]}
        accounts = {"c1": acct(name="Reserve", last4="1983", apr=28, payment=40),
                    "k1": {"type": "checking", "balance": 500},
                    "b1": {"type": "checking", "balance": 900, "business": True},
                    "bc": acct(name="Biz Reserve", last4="7731", apr=18, payment=900, business=True)}
        new = {"x": txn("bc", "2027-01-11", -450, "Travel & Meals"), "g": txn("b1", "2027-01-11", 5000, "Contract Income"),
               "h": txn("k1", "2027-01-11", 3000, "Income"), "d": txn("c1", "2027-01-11", -300, "Dining")}
        d = data({}, new, accounts=accounts, goals=goals)
        everything, home = alerts(d, TODAY), alerts(d, TODAY, home=True)
        self.assertTrue(any("Get In Tune" in l for l in everything))
        self.assertTrue(any("7731" in l for l in everything))
        self.assertFalse(any("Get In Tune" in l or "7731" in l or "tax savings" in l for l in home), home)
        self.assertTrue(any(l.startswith("Big charge: $300.00") for l in home), home)
        self.assertTrue(any(l.startswith("Pay landed") for l in home), home)
        fifteenth = alerts(data({"g": txn("b1", "2027-01-05", 5000, "Contract Income")}), date(2027, 1, 15), home=True)
        self.assertFalse(any("Get In Tune" in l for l in fifteenth), fifteenth)


class PlumbingTest(unittest.TestCase):
    def test_push_text_stays_short(self):
        text = push_text([f"line {i} " + "x" * 100 for i in range(20)])
        self.assertLessEqual(len(text), 900)
        self.assertIn("more on the Our Plan tab", text)

    def test_main_reads_export_and_sync(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "existing"
            for coll, doc, body in [("accounts", "c1", acct(name="Reserve", apr=28, payment=40)),
                                    ("budgets", "dining", {"category": "Dining", "limit": 100}),
                                    ("meta", "goals", {"bigCharge": 50}),
                                    ("transactions", "a", txn("c1", "2027-01-05", -70, "Dining"))]:
                (root / coll).mkdir(parents=True, exist_ok=True)
                (root / coll / f"{doc}.json").write_text(json.dumps(body))
            sync = {"accounts": [{"id": "c1", "balance": -900, "type": "credit", "name": "Reserve"}],
                    "transactions": [{"id": "b", **txn("c1", "2027-01-11", -60, "Dining")}]}
            (Path(d) / "sync.json").write_text(json.dumps(sync))
            main(["--existing", str(root), "--sync", str(Path(d) / "sync.json"), "--today", "2027-01-12", "--out", str(Path(d) / "alerts.json")])
            out = json.loads((Path(d) / "alerts.json").read_text())
            self.assertTrue(any(l.startswith("Over budget: Dining is at $130") for l in out["lines"]))
            self.assertTrue(any(l.startswith("Big charge: $60.00") for l in out["lines"]))
            self.assertTrue(out["push"])
            self.assertEqual(out["home_lines"], out["lines"])  # nothing about Get In Tune here
            self.assertTrue(out["home"])
            loaded = load(root, sync)
            self.assertEqual(loaded["accounts"]["c1"]["payment"], 40)  # the page's fields survive the sync


if __name__ == "__main__":
    unittest.main()
