"""Budget guardrails and reminders for the morning push notification.

Compares the database before this morning's sync (`--existing`, the step-5 export) with what the sync adds
(`out/sync.json`), so each alert fires once: when a budget crosses 75% or 100%, or when a new posted charge
lands. Also the dated reminders: cards due in 3 days, Friday's card payoff, the 1st's report card, the 15th's
business income check. Goals come from meta/goals (the "Our Plan" tab); GOALS_DEFAULT must match the page.

Usage:
  python -m sync.guardrails --existing out/existing [--sync out/sync.json] [--today 2027-01-08] [--out out/alerts.json]

Writes {"lines": [...], "push": "<one notification's text>", "home_lines": [...], "home": "<household-only text>"};
push and home are "" when there's nothing to say. "home" leaves out everything about Get In Tune (it's emailed to Hunter).
"""
import argparse
import calendar
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

from .categorize import INCOME, TRANSFER

GOALS_DEFAULT = {"cardGoal": {"home": 4450, "biz": 2550}, "bizIncomeGoal": 20400, "taxPct": 20, "billsSavings": 450,
                 "bigCharge": 200, "bizLines": []}
BIZ_INCOME = ("Contract Income", "LMFT Sessions", "Private Pay", "Groups & Workshops", "Training & Supervision",
              "Program Sales", "Other Income")
NOT_SPENDING = (INCOME, TRANSFER)
# Large, expected business payments that would make the big-charge alert noisy.
NO_BIG_ALERT = (TRANSFER, "Contractors", "Rent & Space", "Owner Draw", "Tax Payment", "Owner Contribution")
CARD_PAY = re.compile(r"PAYMENT|AUTOPAY|AUTO PAY|THANK YOU|PYMT", re.I)
CARD_INT = re.compile(r"INTEREST CHARGE|PURCHASE INTEREST|INTEREST CHG|FINANCE CHARGE", re.I)
WARN_AT, WARN_UNTIL_DAY = 0.75, 20
PUSH_LIMIT = 900


def load(root, sync):
    root = Path(root)
    read_dir = lambda name: {p.stem: json.loads(p.read_text()) for p in sorted((root / name).glob("*.json"))} \
        if (root / name).is_dir() else {}
    accounts, before, meta, budgets = read_dir("accounts"), read_dir("transactions"), read_dir("meta"), read_dir("budgets")
    for a in sync.get("accounts", []):  # today's balance; the dashboard's own fields (business, payment, owner...) stay
        accounts[a["id"]] = {**accounts.get(a["id"], {}), **{k: a.get(k) for k in ("balance", "type", "name", "last4")}}
    after, fresh_ids, new = dict(before), set(), {}
    for t in sync.get("transactions", []):
        fresh_ids.add(t["id"])
        old = before.get(t["id"])
        if old is None:
            row = {k: v for k, v in t.items() if k != "id"}
            after[t["id"]] = new[t["id"]] = row
        else:  # a category picked on the page (or already filled in) wins, as in plan_writes
            keep = old.get("categoryLocked") or old.get("category") not in (None, "Uncategorized")
            after[t["id"]] = {**old, **{k: v for k, v in t.items() if k != "id"},
                              "category": old.get("category") if keep else t.get("category")}
    start = min((t["date"] for t in sync.get("transactions", [])), default=None)
    for tid, old in before.items():  # pending charges come back posted under new ids
        if old.get("pending") and tid not in fresh_ids and start and old.get("date", "") >= start:
            after.pop(tid, None)
    goals = {**GOALS_DEFAULT, **meta.get("goals", {})}
    goals["cardGoal"] = {**GOALS_DEFAULT["cardGoal"], **goals.get("cardGoal", {})}
    return dict(accounts=accounts, before=before, after=after, new=new, goals=goals,
                budgets=[b for b in budgets.values() if float(b.get("limit") or 0) > 0])


def money(v, cents=False):
    return f"${v:,.2f}" if cents else f"${round(v):,}"


def text(t):
    return f"{t.get('payee') or ''} {t.get('description') or ''}"


def label(a):
    name = a.get("nickname") or a.get("name") or "Card"
    last4 = " ·" + a["last4"] if a.get("last4") else ""
    owner = " (" + a["owner"] + ")" if a.get("owner") else ""
    return name + last4 + owner


def is_card_pay(t):
    return t.get("amount", 0) > 0 and bool(CARD_PAY.search(text(t)))


def is_purchase(t):
    return t.get("amount", 0) < 0 and not CARD_INT.search(text(t))


def spent(txns, accounts, month, cats, business):
    total = 0.0
    for t in txns.values():
        a = accounts.get(t.get("accountId"), {})
        if bool(a.get("business")) == business and t.get("date", "").startswith(month) and t.get("category") in cats:
            total -= t.get("amount", 0)
    return total


def household_spent(txns, accounts, month, cat=None):
    total = 0.0
    for t in txns.values():
        a = accounts.get(t.get("accountId"), {})
        if not a.get("business") and t.get("date", "").startswith(month) and t.get("category") not in NOT_SPENDING \
                and (cat is None or t.get("category") == cat):
            total -= t.get("amount", 0)
    return total


def due_date(day, today):
    for months in (0, 1):
        y, m = (today.year, today.month + months) if today.month + months <= 12 else (today.year + 1, 1)
        d = date(y, m, min(day, calendar.monthrange(y, m)[1]))
        if d >= today:
            return d


def owed(a):
    return max(0.0, -(float(a.get("balance") or 0)))


def budget_lines(data, today, home=False):
    month, out = today.strftime("%Y-%m"), []
    checks = [(b["category"], float(b["limit"]), lambda txns, c=b["category"]: household_spent(txns, data["accounts"], month, c))
              for b in data["budgets"]]
    checks += [(f"Get In Tune {l['name']}", float(l.get("amount") or 0),
                lambda txns, cats=tuple(l.get("cats") or ()): spent(txns, data["accounts"], month, cats, True))
               for l in data["goals"].get("bizLines") or [] if float(l.get("amount") or 0) > 0 and not home]
    for name, limit, f in checks:
        was, now = f(data["before"]), f(data["after"])
        if was <= limit < now:
            out.append(f"Over budget: {name} is at {money(now)} of {money(limit)}.")
        elif today.day <= WARN_UNTIL_DAY and was < WARN_AT * limit <= now <= limit:
            out.append(f"Heads up: {name} is at {round(now / limit * 100)}% of its {money(limit)} budget "
                       f"({money(limit - now)} left) and it's only the {today.day}{suffix(today.day)}.")
    return out


def suffix(n):
    return "th" if 11 <= n % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")


def card_due_lines(data, today, home=False):
    out = []
    for aid, a in data["accounts"].items():
        if home and a.get("business"):
            continue
        if a.get("type") not in ("credit", "loan") or not a.get("dueDay") or owed(a) <= 0:
            continue
        due = due_date(int(a["dueDay"]), today)
        days = (due - today).days
        if days not in (3, 0):
            continue
        since = (due - timedelta(days=28)).isoformat()
        if any(t.get("accountId") == aid and is_card_pay(t) and since < t.get("date", "") <= today.isoformat()
               for t in data["after"].values()):
            continue
        what = "the statement balance" if a.get("payInFull") else \
            f"at least {money(min(owed(a), float(a['payment'])), True)}" if a.get("payment") else "at least the minimum"
        out.append(f"{label(a)} is due {'today' if days == 0 else due.strftime('%b %-d')}: pay {what}.")
    return out


def new_charge_lines(data, home=False):
    accounts, goals, out = data["accounts"], data["goals"], []
    posted = {tid: t for tid, t in data["new"].items() if not t.get("pending")}
    big = float(goals.get("bigCharge") or 0)
    seen = {}  # merchant -> dates seen before
    for tid, t in data["after"].items():
        seen.setdefault(merchant(t), []).append((t.get("date", ""), tid))
    balance_cards = {}
    for tid, t in sorted(posted.items(), key=lambda kv: kv[1].get("date", "")):
        a = accounts.get(t.get("accountId"), {})
        if home and a.get("business"):
            continue
        amt = -t.get("amount", 0)
        if big and amt >= big and t.get("category") not in NO_BIG_ALERT and is_purchase(t):
            out.append(f"Big charge: {money(amt, True)} at {short(t)} on {label(a)} ({t.get('category')}).")
        if t.get("category") in ("Subscriptions", "Software & Apps") and amt > 0 and \
                not any(other != tid for _, other in seen.get(merchant(t), [])):
            out.append(f"New subscription? {money(amt, True)} at {short(t)} on {label(a)}. Cancel it if you don't need it.")
        if a.get("type") == "credit" and not a.get("payInFull") and owed(a) > 0 and is_purchase(t) \
                and t.get("category") != TRANSFER:
            n, v = balance_cards.get(t["accountId"], (0, 0.0))
            balance_cards[t["accountId"]] = (n + 1, v + amt)
    if balance_cards:
        bits = [f"{label(accounts[aid])} {money(v, True)}" for aid, (n, v) in balance_cards.items()]
        out.append(f"New charges on cards that carry a balance: {', '.join(bits)}. "
                   "These add interest; use a card you pay in full instead.")
    return out


def payday_lines(data, today, home=False):
    accounts, goals, out = data["accounts"], data["goals"], []
    pct = float(goals.get("taxPct") or 0)
    last_month = (today.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    paychecks = sum(1 for t in data["after"].values() if t.get("category") == INCOME and t.get("amount", 0) > 0
                    and t.get("date", "").startswith(last_month) and not accounts.get(t.get("accountId"), {}).get("business"))
    for t in data["new"].values():
        if t.get("pending") or t.get("amount", 0) <= 0:
            continue
        a = accounts.get(t.get("accountId"), {})
        if a.get("business") and t.get("category") in BIZ_INCOME and pct and not home:
            out.append(f"Get In Tune got {money(t['amount'], True)} ({t.get('category')}). "
                       f"Move {money(t['amount'] * pct / 100, True)} ({pct:g}%) to the tax savings account.")
        elif not a.get("business") and t.get("category") == INCOME and goals.get("billsSavings"):
            per = float(goals["billsSavings"]) / max(1, paychecks)
            out.append(f"Pay landed: {money(t['amount'], True)}. Move {money(per)} to the yearly-bills savings "
                       f"({money(float(goals['billsSavings']))} a month).")
    return out


def friday_lines(data, today, home=False):
    if today.weekday() != 4:
        return []
    start, end = (today - timedelta(days=7)).isoformat(), (today - timedelta(days=1)).isoformat()
    rows = []
    for aid, a in data["accounts"].items():
        if a.get("type") != "credit" or (home and a.get("business")):
            continue
        net = -sum(t.get("amount", 0) for t in data["after"].values()
                   if t.get("accountId") == aid and not t.get("manual") and start <= t.get("date", "") <= end and not is_card_pay(t)
                   and not (t.get("amount", 0) < 0 and CARD_INT.search(text(t))))
        if net >= 0.5:
            rows.append((net, a))
    if not rows:
        return ["Friday payoff: no new card charges last week. 🎉"]
    rows.sort(key=lambda r: -r[0])
    total = sum(v for v, _ in rows)
    return [f"Friday payoff ({(today - timedelta(days=7)).strftime('%b %-d')}–{(today - timedelta(days=1)).strftime('%b %-d')}): "
            + ", ".join(f"{label(a)} {money(v, True)}" for v, a in rows) + f". Total {money(total, True)}."]


def extra_plan(data, business):
    """Minimums, then the goal's extra to the highest rate first, each card up to what it owes (like the page)."""
    goals, accounts = data["goals"], data["accounts"]
    debts = [a for a in accounts.values() if a.get("type") in ("credit", "loan") and bool(a.get("business")) == business
             and owed(a) > 0 and not a.get("payInFull")]
    mins = {id(a): min(owed(a), float(a.get("payment") or 0)) for a in debts}
    extra = max(0.0, float(goals["cardGoal"]["biz" if business else "home"]) - sum(mins.values()))
    steps = []
    for a in sorted(debts, key=lambda a: (-float(a.get("apr") or 0), owed(a))):
        put = min(extra, owed(a) - mins[id(a)])
        if put >= 1:
            steps.append((put, a))
            extra -= put
    return sum(mins.values()), steps


def first_lines(data, today, home=False):
    if today.day != 1:
        return []
    accounts, goals = data["accounts"], data["goals"]
    month = (today - timedelta(days=1)).strftime("%Y-%m")
    name = (today - timedelta(days=1)).strftime("%B")
    budget = sum(float(b["limit"]) for b in data["budgets"])
    total = household_spent(data["after"], accounts, month)
    over = [f"{b['category']} {money(household_spent(data['after'], accounts, month, b['category']) - float(b['limit']))}"
            for b in data["budgets"] if household_spent(data["after"], accounts, month, b["category"]) > float(b["limit"])]
    paid = sum(t["amount"] for t in data["after"].values() if t.get("date", "").startswith(month) and is_card_pay(t)
               and accounts.get(t.get("accountId"), {}).get("type") in ("credit", "loan")
               and not (home and accounts.get(t.get("accountId"), {}).get("business")))
    goal = float(goals["cardGoal"]["home"]) + (0 if home else float(goals["cardGoal"]["biz"]))
    lines = [f"{name} report card: household spent {money(total)}"
             + (f" of {money(budget)} budgeted" if budget else "")
             + (f" (over: {', '.join(over)})" if over else "") + f". Paid {money(paid)} to cards (goal {money(goal)})."]
    for business, side in ((False, "household"),) + (() if home else ((True, "Get In Tune"),)):
        mins, steps = extra_plan(data, business)
        if steps:
            where = [f"{money(v)} on {label(a)}" + (f" ({a['apr']}%)" if a.get("apr") else "") for v, a in steps[:3]]
            lines.append(f"This month, {side}: pay the minimums ({money(mins)}), then extra: {', then '.join(where)}.")
    return lines


def fifteenth_lines(data, today):
    if today.day != 15:
        return []
    goal = float(data["goals"].get("bizIncomeGoal") or 0)
    month = today.strftime("%Y-%m")
    got = sum(t.get("amount", 0) for t in data["after"].values() if t.get("date", "").startswith(month)
              and t.get("category") in BIZ_INCOME and data["accounts"].get(t.get("accountId"), {}).get("business"))
    if goal and got < goal * 0.5:
        return [f"Get In Tune has brought in {money(got)} so far this month. It needs about {money(goal)}, "
                f"so it's {money(goal * 0.5 - got)} behind halfway."]
    return []


def merchant(t):
    words = re.sub(r"\s+", " ", re.sub(r"[#*]\S*|\d+", " ", text(t).upper())).strip().split(" ")
    return " ".join(words[:3])


def short(t):
    return (t.get("payee") or t.get("description") or "unknown").strip()[:40]


def alerts(data, today, home=False):
    """All alert lines; home=True leaves out everything about Get In Tune (Hunter's copy)."""
    return (card_due_lines(data, today, home) + budget_lines(data, today, home) + new_charge_lines(data, home)
            + payday_lines(data, today, home) + friday_lines(data, today, home) + first_lines(data, today, home)
            + ([] if home else fifteenth_lines(data, today)))


def push_text(lines):
    out = []
    for i, line in enumerate(lines):
        more = f"+{len(lines) - i} more on the Our Plan tab."
        if len("\n".join(out + [line])) > PUSH_LIMIT - len(more) - 1 and i < len(lines) - 1:
            return "\n".join(out + [more])
        out.append(line)
    return "\n".join(out)[:PUSH_LIMIT]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--existing", required=True)
    p.add_argument("--sync", default="out/sync.json")
    p.add_argument("--today", help="YYYY-MM-DD; defaults to today")
    p.add_argument("--out", default="out/alerts.json")
    args = p.parse_args(argv)
    today = date.fromisoformat(args.today) if args.today else date.today()
    data = load(args.existing, json.loads(Path(args.sync).read_text()))
    lines, home = alerts(data, today), alerts(data, today, home=True)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps({"lines": lines, "push": push_text(lines) if lines else "",
                                          "home_lines": home, "home": push_text(home) if home else ""}, indent=1))
    print(f"{len(lines)} alert lines, {len(home)} household lines -> {args.out}")  # never the lines themselves: they hold amounts
    return 0


if __name__ == "__main__":
    sys.exit(main())
