# Patterson Spending

Household and business budget tracker for the Patterson family. Several Claude sessions work on this repo, so this file keeps them in sync.

## Before you change anything
1. Work on branch **`ccr-dbafe857-rn6jty`**. It's the source of truth, and the daily sync runs from it. Run `git pull origin ccr-dbafe857-rn6jty` first. If your session is on another branch, merge it into this one and push here.
2. The dashboard is one live page: https://claude.ai/artifact/8Aq4chNUNzxC1oL9jMxuBg. Its source is `dashboard/index.html`.
   - Before editing, read the live version (Artifact `read`) and diff it against the file. Someone else may have published since the last commit. Merge their changes into the file and never publish over them.
   - Publish from `dashboard/index.html`, then commit and push in the same turn, so the repo always matches what's live.
3. Run `python3 -m unittest` before every push.
4. Update **Current state** below in the same commit when you add or change a feature, collection or routine step.

## Never
- Commit financial data, account numbers or the SimpleFIN key. Real data goes only in `out/`, which is gitignored, and gets deleted after use.
- Print balances, transactions or the SimpleFIN key in chat.
- Archive the session **"Patterson Spending sync runner"** (`session_01ChAZqxCkdwSczEvntTNUfV`). The daily routine runs in it.
- Store client names or health details for the business. Use client codes or initials only.

## Current state
**Bank sync.** The routine "Patterson Spending daily sync" (`trig_01V6M5B6nfb3KVZThyC58i7n`) runs at 5:49am America/Denver in the sync runner session. It follows `ROUTINE.md`, so change the steps there, not in the trigger. If every account at one bank has a `balanceDate` 2+ days old, the bank connection in SimpleFIN has stalled (Chase does this). The dashboard shows a warning (`staleBanks()`), and the morning sync sends a notification.

**Ask answer queue.** Viewers whose account can't run live Ask (her free account) get a send-a-question box. The routine "Patterson Spending: answer Ask questions" (`trig_01KMWWxzE85d8cXu7dxwXJzw`) runs three times a day (7:52am, 12:52pm and 6:52pm Mountain) in the same runner session, on the owner's account, and follows `ASK_QUEUE.md`. It used to run hourly, but that used up the account's weekly limit and stopped the morning sync (Oct 25–28), so keep it to a few runs a day.
- `sync/` pulls from SimpleFIN (`SIMPLEFIN_ACCESS_URL` is set in the environment settings) and categorizes with `sync/rules.json` for household accounts and `sync/business_rules.json` for business accounts.
- `rules.json` → `priority_merchants` are checked before every other merchant rule (otherwise the longest match wins), so "DRYDEN PARKING" is Rent, not the general "PARKING". "AMAZON GROCERY", "AMAZON FRESH" and "AMZN FRESH" are Groceries (longest match beats "AMAZON" → Shopping); regular Amazon orders can't be told apart, so they stay Shopping. Household categories include Rent (Bilt, Dryden parking), Car Payment (Hyundai, Huntington Bank: the car loan) and Life Insurance (Northwestern Mutual: one policy each for Hunter and Marlys). Get In Tune bought the car and pays the apartment, so from a business account those payments are Vehicle Expenses and Rent & Space (`business_rules.json`); her accountant decides the tax treatment. The Debt Plan's "Rent & car" line stays matched to no category (typed), because those payments leave from business accounts the household plan doesn't see. Pershing stays a transfer: it's their savings. A test checks every household rule uses a dashboard category.
- When an account is marked business after its transactions synced, `plan_writes --business-accounts` swaps their household categories for business ones on the next sync (categories she picked by hand, `categoryLocked`, never change). `BUSINESS_CATEGORIES` in `sync/categorize.py` must match the dashboard's lists; a test checks this.
- `sync/plan_writes.py` turns `out/sync.json` into database batches. The database refuses changes to an existing row unless the write names the row's version, so new rows are sent as-is and changed rows go in a second pass with their versions.

**Dashboard database collections:**
- `accounts`: synced accounts. Ids starting `m_` were added by hand, and the sync never touches them. Business accounts carry `business: true`.
- `transactions`, `balances/{date}`, `meta/sync`: written by the sync.
- `budgets`, `bills`, `rules`: edited on the page. A `rules` doc with `scope: "business"` is a business merchant rule. Picking a business category also moves her other not-yet-picked charges from the same merchant.
- `invoices`, `mileage`, `taxPayments`, `meta/business`: Business tab.
- `slots`, `sessions`, `meta/sites`, `billing`: Sites & subs (see below).
- `meta/cashplan`: Cash this month, `{ items: [{id, date, name, amount (+ in / − out), side: "home"|"biz"}], skips: [item key], overrides: {item key: {amount (positive), date}} }`. Every line has **Change** (amount and date, inline): an added item is edited in place; an expected one gets an override (marked "changed", with "Back to the estimate").
- `meta/plan`: Debt Plan's monthly plan, `{ income: [{id, name, amount}], spending: [...] }`, monthly amounts after taxes.
- `questions`: the Ask answer queue (see `ASK_QUEUE.md`).
- `rewards`: card perks and points, edited on the Rewards tab.
  - `card_<accountId>`: `product`, `annivMonth`, `used{<perk>_<period>}` (a dollar amount, or a date for every-4-years perks), `perks{<perk>: {amount, off}}`, `custom{<key>: {name, amount, per}}`.
  - `prog_<program>`: `balance`, `asOf`, `cpp`.

**Account types:** checking, savings, credit, loan, investment, and hidden (duplicates or $0 policies, set in `rules.json` → `account_types`).

**Account names:** `rules.json` → `account_names` overrides the names the bank sends, by dashboard id. Example: Chase sends the Ink cards as "H. PATTERSON". The Chase Ink cards are Hunter's and belong on the personal side, not Get In Tune.

**Two sides, picked from the title dropdown** (`SPACES` in `dashboard/index.html`; the choice is remembered per browser):
- **Patterson Spending** (personal): This Month, Our Plan, Where It Goes, Net Worth & Debt, Bills, Rewards, Grow, Fun Facts, Ask.
- **Our Plan** (`viewGoals`, on both sides) is the family's 2027 plan in one place (set up Dec 18, 2026, from a line-by-line walk-through with Marlys). It reads `meta/goals` (`GOALS_DEFAULT` in the page and in `sync/guardrails.py` must match): `cardGoal {home, biz}` (paid to cards per month, minimums included), `bizIncomeGoal`, `bizLines` (Get In Tune budget lines, each matched to business categories), `taxPct` (share of business income to move to taxes), `billsSavings`, `bigCharge`.
  - Panels: this month's figures (household spent vs budgets, Get In Tune costs vs plan, paid to cards vs goal, business money in vs goal); **Pay off what we spend, every Friday** (per card, purchases minus refunds for last Fri–Thu and this week so far, payments since Friday; interest left out); household budgets (the same `budgets` docs as This Month, editable here too); Get In Tune budget lines (editable; tapping one opens the detail panel over all its categories: `S.detail.cats`, `budget`); card payments (minimums, then the goal's extra to the highest rate, `goalPayments()`); the goals form.
  - Accounts carry `owner` ("Marlys", "Hunter" or "Shared"), set on this tab. The sync never writes it.
  - **Do we have extra?** (`extraNow()`/`extraPanel()`, top of Our Plan) says what's safe to move now, per side, from `cashPlan()`: household = lowest expected cash before month end − cushion − card charges not yet paid off (`weeklyPayoff()`) − what's left in this month's budgets; Get In Tune = lowest expected − cushion − `taxPct`% of this month's income. Cushions are `meta/goals.cushion {home, biz}` (defaults `CASH_CUSHION` and 3000), set under Goals and alerts. It suggests the highest-rate card, then the yearly-bills savings, after the Friday payoff. The forecast stops at month end, so next month's rent isn't seen: that's why the business cushion is larger.
  - **Phone alerts:** `python -m sync.guardrails` (ROUTINE.md step 8) compares the database before the sync with what it adds, so each alert fires once: a budget crossing 75% (until the 20th) or 100% (household budgets and `bizLines`), a posted charge over `bigCharge` (not Transfer, Contractors, Rent & Space, owner or tax moves), a new subscription merchant, new charges on cards that carry a balance (not `payInFull`), any card due in 3 days or today with no payment in the 28 days before, pay landing (business income → move `taxPct`%; household Income → its share of `billsSavings`), Fridays: last week's charges per card, the 1st: last month's report card and where the extra goes, the 15th: business money in under half the goal. It writes `out/alerts.json` and prints only a count.
- **Fun Facts** (`viewFun`) is worked out in the browser from synced transactions, so it stores nothing and works on her free account. It has three parts:
  - a fact-of-the-day card with an "Another one" button
  - monthly badges (`funBadges`)
  - last month "wrapped", plus a grid of facts (`funFacts`), such as coffee runs, meals out, most-visited place, no-spend days, round-ups, gas miles and spending pace
  - Coffee and Amazon are matched by the `COFFEE` and `AMAZON` regexes.
- **Get In Tune** (her music therapy practice, getintunemusictherapy.com): Overview, Our Plan, Statements, Invoices, Mileage, Taxes, Setup, Fun Facts, Ask. It has its own brand tokens under `body[data-space="biz"]`, taken from her site: indigo #352c73/#4a439e, violet #a12db5, Oswald headings and Assistant text. Her services are the default service lines in `BIZ_DEFAULTS`. Her logo (from static.wixstatic.com, trimmed to 314×112) is embedded in the header as a WebP data URI (`#bizLogo`), on a light background in dark mode.
- Each side keeps its own Ask conversation and suggestions.
- Budget rows, category bars and merchants open a detail panel. It shows an exact charges − refunds = total breakdown and a pending note (`catMath`), and budget rows carry a short pending/refunds line.
- **The personal side counts household accounts only** (`homeAccts()`). Net worth, its history (`netWorthSeries()`, built from each snapshot's per-account `balances`) and Ask's net worth all leave out `business: true` accounts. Net Worth & Debt notes how many it left out.
- **Card due days and APRs.** SimpleFIN doesn't send them, so they're `dueDay` and `apr` on each account, typed in on Net Worth & Debt.
  - `cardTerms()` estimates them from history: the due day from the day payments usually post, and the APR from the latest interest charge ÷ the average balance in the 31 days of snapshots before it × 365/30.
  - "Fill in estimates" (`cardFills()`) writes only fields that are still empty.
  - Bills shows a Credit cards panel (`cardBillsPanel()`) with each card's next due date and today's balance, and marks it paid when a payment posted in the 4 weeks before.
- **Debt Plan** was its own tab until Dec 18, 2026; Marlys asked to fold it into Our Plan. `debtSections()` (bottom of Our Plan) keeps its pieces: "How the cards are really doing" (the real-family-numbers paydown and the figures below), 0% deadlines, the old monthly plan (collapsed) and Card and loan details (minimum, due day, APR, promo fields, paid in full). Its Pay-this-month table was dropped: Our Plan's card payments replace it. `setTab("plan")`, `#plan` and Grow's links go to Our Plan. The rest of this entry describes those pieces. It is one family plan over every card and loan, household and Get In Tune (business ones carry a pill). Built from Marlys's "income and debt tracker" Google Sheet (Budget and Debt tracker tabs); its numbers go in the database, never the repo.
  - Account fields typed in on the tab: `payment` (minimum), `apr` (rate now), `payInFull` (statement paid off monthly, left out), and for 0% promos `promoEnd` (YYYY-MM-DD), `regApr` (rate after) and `promoAmt` (part on the promo; blank = whole balance).
  - `debtPlan()`: extra = plan income − plan spending − minimums. Extra goes to balances charging interest, highest rate first, then to promos nearest deadline first up to `need` (promo balance ÷ months left), then leftovers.
  - "0% deadlines" shows what each promo needs per month and how short the plan is. An end date in the past shows a red notice, and Grow ranks ended or soon-ending (≤120 days, short) promos near the top.
  - "Left over last month" is household income − spending from the sync, as a check on the plan. Ask gets it all through `planSnapshot()`.
  - **Family left over last month** (`familyFor()`): household and Get In Tune together, because the business receives her Grow pay and pays the apartment, car and their health insurance (it covers Marlys and Hunter). Household Income + Get In Tune income − household spending − Get In Tune expenses − tax payments. Moves between their own accounts are left out: pay from Get In Tune into the household (household Income whose payee matches `FROM_GIT`) and the business's owner draws. Mileage is left out (not cash). Shown only when business accounts are marked. The household-only box undercounts: owner pay and friends paying her back arrive as transfers.
  - `rules.json` → `priority_merchants` has `GET IN TUNE` → Income, so owner pay into household accounts counts as household income. On the business side the same payment should be Owner Draw.
  - Changing the category of money coming in (a refund, a friend paying back by Venmo) on the transaction list sorts that one transaction and saves no merchant rule, so future Venmo deposits aren't all sent to that category.
  - **Real spending** (`realSpend()`): each spending line can be matched to bank categories (`cats` on the line in `meta/plan`; with none saved, `PLAN_GUESS` guesses from the name: food/dining, gas, insurance, utilities, subscriptions). A matched line shows its real average over the last full synced months (up to 3) and this month so far, flagged when 10% over plan; lines sharing a category are compared together. Real money out = all synced household spending (each category once) + typed amounts of lines matched to nothing (rent and savings paid by transfer). "Everything else" lists real spending in categories no line covers.
  - `meta/plan.basis` is `"real"` (default, once there's a full month of history) or `"plan"`. It picks which numbers the extra-for-debt figure uses, and the typed plan's figure is shown next to it. Ask's `propose_set_plan_lines` takes `categories` per line.
  - **Real family numbers** (`familyAvg()`, used when basis is real and business accounts are marked): Extra for debt = average over the same full months as real spending of (household + Get In Tune money in) − (household + Get In Tune spending, tax payments left out) − a steady tax set-aside (`taxOn` the business profit, which includes her Grow pay; Hunter's pay is taxed before it lands) − "add on top" lines. That is **Debt paid down / month** (`paydown`; negative means the cards grew). Card payments are NOT subtracted again, because the spending already includes what was charged to cards (an earlier version did, and overstated the gap by the minimums). The minimums come out of the paydown, and anything above them is the extra the table sends to the highest rate. Her typed income lines were after-tax estimates from her old sheet and ran well below the real money in, which is why this exists.
  - "Add on top" (`onTop`, `onTop` on a spending line in `meta/plan`): a line matched to no bank category that the bank numbers don't include, e.g. savings moved to Pershing (a transfer) or car insurance paid twice a year. Default on for lines named like savings or investing; a tick on each unmatched line changes it. Rent & car and health insurance are paid from Get In Tune accounts, so they're already in the real numbers and stay off.
- **Cash this month** (`cashPanel()`, top of the Bills tab): week by week to the end of the month, household and Get In Tune cash (checking + savings) separately, starting from today's balances. Expected money in = last month's deposits on the same days (household Income other than owner pay, business income), ticked off as this month's deposits from the same payer arrive. Money out = card payments on their due days (minimum, or the balance for cards paid in full; cards with no due day are left out), unpaid bills, Get In Tune's regular payments from its checking (last month, same days), household checking's everyday spending at last month's pace, and items added or skipped by hand (`meta/cashplan`). Card spending itself isn't counted, only card payments. Weeks ending under $1,000 show amber, under $0 red. Ask sees it via `cashSnapshot()`.
  - **Sub pay from Kristin's sheet:** the page reads the GIT Schedule sheet's "Monthly Payments to Subcontractors" tab live (`SUBS_SHEET`) through the viewer's own Google Sheets connector (`mcp` capability, `get_values`, watched every 30 min; it starts by itself only once that connector is allowed for the page, otherwise a button asks). A month's sub pay goes out around the 13th of the next month (the median paid day on the tab). Each sub with an amount entered for last month replaces last month's Contractors payment to that sub (matched by first name in the payee). Without the connector (e.g. Hunter's view), last month's payments are used.
- **Rewards** (`viewRewards`) covers every credit card.
  - `REWARD_CARDS` is the catalog of card products: program, earn rates and perks. A perk has an amount and resets monthly, every 6 months, each calendar year, each card year or every 4 years. Amounts are as of October 2026, so update the catalog when issuers change them.
  - `CARD_GUESS` picks each card's product from its name. Cards the bank sends only as a cardholder name ("M. WOODS") get picked on the page. Chase business cards, including the Sapphire Reserve for Business (`csrb`), arrive this way.
  - The tab has three views (`S.rwView`):
    - **Credits:** a "use before it resets" list, then one collapsible block per card.
    - **Points:** balances by program.
    - **Cards:** setup items first, then every card with Edit.
  - **Card year start** (`rwAnniv()`): a month set on the page wins, and the year starts on the 1st of it. Otherwise the start is estimated as 30 days before the card's last ANNUAL MEMBERSHIP FEE. Chase charges the fee on the first statement *after* the anniversary, so the Sapphire Reserve ·1983's Aug 1 fee means its card year began in early July. Its three July travel credits (exactly $300) belong to the current card year. Estimated resets say "around".
  - **Travel credits applied automatically** (`autoTravel` on the Sapphire Reserve and Reserve for Business): if travel charges (`TRAVELISH`: Travel category, rideshare, parking, tolls, transit) of $25 or more, at least 5 days old, posted after the last credit and got no credit, the $300 is treated as used up (`travelUsedUp()`). The page explains why.
  - Resets are shown as dates ("Resets Aug 1, 2027"). The synced history only goes back about 3 months (`histStart()`), so cards with longer periods say that credits used before then must be marked by hand.
  - **Edit card** (under Cards) sets the card's product, renewal month and name.
  - **Card names.** The name is saved as `nickname` on the account doc. The sync never writes that field, and the page shows it everywhere in place of the bank's name (`bankName` keeps the original).
  - The Southwest Priority card's $75 travel credit ended in 2025, so it's not in the catalog.
  - A perk counts as used from whichever is more: matching statement credits on that card (the perk's `match` regex, positive amounts) or what was logged by hand.
  - Points balances aren't in SimpleFIN, so they're typed in. "Earned since" estimates points from purchases since then × the earn rates.
  - Ask sees the balances and the perks about to reset (`rewardsSnapshot()`).
- **Grow** (`viewGrow`) has two views (`S.growView`).
  - **Suggestions** (`suggestions()`): rule-based tips from the household's own numbers, ranked "Do first" / "Worth doing" / "Good to know". They cover:
    - card balances charging interest (highest APR first) and recent interest paid
    - emergency cushion in months of spending, and idle checking
    - monthly surplus or gap over the last 3 full months
    - a category on pace to run high, and budgets already over
    - subscriptions
    - card credits about to reset
    - card utilization, high-rate loans, and investment accounts that stopped updating

    Each tip can open Ask with a question filled in (`data-sg-ask`). They're general guidance, not financial advice, and the page says so.
  - **Investments** (`viewInvest`):
    - household `investment` accounts summed per daily snapshot (`invSeries()`), shown as a value line chart
    - a day-to-day change bar chart (`changeBars()`)
    - latest-day, past-week and since-start changes
    - a per-account table that flags accounts not updated for 4+ days

    Changes include contributions and withdrawals, and days without a sync are skipped.
- **Statements** (`viewStatements`) replace her monthly "GIT Work Budget" sheet for the accountant: pick a month (or the year so far) and every business transaction is itemized under its category: money in, money out, tax payments, owner's pay, moves between business accounts, and ones that still need a category. Also mileage, and business cash at the start and end from the balance snapshots. Nothing is stored.
  - Downloads go through the page's `downloads` capability: a PDF (jsPDF 2.5.1 + jspdf-autotable 3.8.2, loaded on click from cdnjs with jsdelivr as backup) and a CSV spreadsheet (`csvCell` guards against formulas).
  - Business categories added to match her accountant's lines: Business Coaching, Legal & Accounting, Interest Expense (card interest is matched in `business_rules.json`) and Vehicle Expenses. LMFT Sessions (2026-12-01): her Grow Therapy pay lands in a Get In Tune account; `business_rules.json` sorts "GROW THERAPY" deposits there (like the "LMFT Sessions" row of her old sheet), so they count in profit and Family left over. Health Insurance (2026-12-01): Get In Tune pays their health insurance (both of them), so it has its own line on Statements; it counts as an expense in profit and the tax estimate, though her accountant may treat it as a separate deduction. The Debt Plan keeps her "Health insurance" line typed (business accounts aren't in the household plan).
- **Sites & subs** (`viewSites`) is **hidden** (`SITES_TAB = false`, not in `SPACES.biz.tabs`, Ask's tool and snapshot off): her VA keeps the GIT Schedule sheet, and a helper in her Get In Tune Hub app (the getintune/getintunehub repo) checks sub invoices and drafts Wave invoices. The code stays. It was built to replace the site rows, "Live monthly hours" and "LIve sub recon" tabs of her income and debt tracker sheet.
  - `slots`: one doc per weekly session `{ site, who, day (0=Sun), hours, rate, subRate (0 when she runs it), note, active }`. A site seen on two days has two slots. Individual clients go in by initials or code only.
  - `sessions/{date}_{slotId}` `{ slot, date, held: true }`: one per session ticked as held for that date (unticking deletes it). Loaded from 4 months back.
  - `meta/sites` `{ from, to }` is the billing period (default: this calendar month); "Start next period" runs 4 weeks from the day after.
  - `siteNumbers()`: held hours × billed rate per site = to invoice; held hours × sub rate per sub = sub pay; weekly schedule × 4.33 = expected per month.
  - "Create invoice" adds an `invoices` doc (contract, due in 30 days) and `billing/{from}_{site slug}` `{ invoiceId, amount, hours }`. Sub paid is `billing/{from}_sub_{who slug}` `{ who, paid }`.
  - Ask sees it through `sitesSnapshot()` and can add, change or remove sessions with `propose_set_weekly_sessions` (matched by site + day).
- **Get In Tune also has Fun Facts** (`viewBizFun`): invoices, mileage, profit and badges. It names clients by their code only.
- Ask is a Claude companion. It runs on the viewer's own account through the page's ability to call Claude. It can propose changes, which save only when the viewer taps Apply.
  - Its `propose_*` tools (`proposeTools()`) cover budgets, bills, paid status, categories and accounts. `propose_update_account` also sets the Debt Plan fields (minimum, 0% end date, rate after, amount on the promo, paid in full), and `propose_set_plan_lines` adds, replaces (same name) or removes (amount 0) monthly plan lines, reading `meta/plan` fresh when applied. So Marlys can paste her debt list into Ask instead of typing it. The answer queue accepts the same tools (up to 20 per answer).
