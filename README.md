# Equity Analysis System

An equity screening and analysis application combining fundamental analysis (Piotroski F-Score, 0-9) with technical breakout and swing pattern detection using Yahoo Finance data.

## Pages

The app has four pages, in a dark grey theme with its fonts kept in `static/fonts/`, so it
looks the same offline:

- **Today** (`/`): when the last run was and when the next is, with **Run now**. During a run
  started there, each of the five steps shows as waiting, running, done or failed, with its
  time and a live **Log**. Then: what changed since the run before; **Picks today**, stocks with an F-Score
  of 8 or more within 10% of their 52-week high (watched first, then the 5 closest; "Nothing
  passes today" when none do); under **More**, the stocks closest to
  their 52-week high and today's breakouts (new ones marked; the backtest found no edge in them); the biggest F-Score
  changes; your watchlist; and the track record so far.
- **Stocks** (`/stocks`): every stock in one table, with quick filters (All, Breakouts,
  F-Score 7+, Value, Watching, Thin trading), search, a sector filter and more filters folded away. Click a stock
  to open it on the right: a one-line verdict, the price chart, its figures, failing checks
  first, and the watch button with your note. Download CSV or Excel from here.
- **Performance** (`/performance`): the track record of breakouts and main picks, and the backtest, as
  two tabs (`/performance?tab=backtest` opens the second).
- **Settings** (`/settings`): the stock list, the daily run, the Yahoo data check and run
  history. Running one step, the scan settings, uploading a CSV, downloading or clearing all
  results and the log sit under **Advanced**.

Old addresses (`/dashboard`, `/results`, `/track`, `/backtest`, `/symbols`, `/pipeline`) still
work and go to the new page.

## Quick Start

### Prerequisites
- Python 3.9+
- Internet connection for market data

### Installation

```bash
# Activate virtual environment
.venv\Scripts\Activate.ps1  # Windows PowerShell
source .venv/bin/activate   # macOS/Linux

# Install dependencies
pip install -r requirements.txt
```

### Running the Application

```bash
# Launch GUI Dashboard (default, http://localhost:8081)
python run.py

# Run complete analysis pipeline via CLI, on a Nifty index or your own CSV
python run.py --mode cli --list nifty50
python run.py --mode cli --csv-file sample_stocks.csv

# Run specific pipeline steps
python run.py --mode cli --step 0 --csv-file sample_stocks.csv  # Gather equity info
python run.py --mode cli --step 1  # Calculate F1 scores
python run.py --mode cli --step 2  # Scan breakout patterns
python run.py --mode cli --step 3  # Scan swing highs/lows
python run.py --mode cli --step 4  # Read promoter pledges from NSE
python run.py --mode cli --step 5  # Read banks' quarterly results from NSE

# Try other scan settings for one run (saved settings stay as they are)
python run.py --mode cli --fscore-cutoff 6 --swing-window 3
# Keep them for every later run, the daily one included
python run.py --fscore-cutoff 6 --fast-window 10 --slow-window 30 --save-settings

# Run unit tests
python run.py --mode test
# or: python -m unittest discover -s tests -t .   (both keep tests away from your data)
```

### Checks

Install the checking tools with `pip install -r requirements-dev.txt`, then:

```bash
python -m ruff check .   # lint: likely bugs, unused names and import order
python -m pytest -q      # the same tests, plus every page rendered with sample data
```

The page tests use NiceGUI's simulated user, which runs only under pytest; `unittest` skips them.

GitHub Actions runs both on Windows after every push (`.github/workflows/ci.yml`).

## Project Structure

```
equity-project/
├── run.py              # Unified CLI / GUI / test entry point
├── app.py              # NiceGUI application configuration & routes
├── src/
│   ├── config.py       # Paths, thresholds, and logging setup
│   ├── models.py       # EquityTicker and FundamentalAnalysis
│   ├── database.py     # SQLite run history (data/history.db)
│   ├── backup.py       # Daily copies of the database
│   ├── cloud.py        # Copy of the database in your own Supabase project
│   ├── store.py        # The current results, in the same database
│   ├── history.py      # Saves each run and its results to the history
│   ├── changes.py      # Compares the latest run with the one before
│   ├── stock_lists.py  # Nifty index lists from niftyindices.com
│   ├── autorun.py      # Daily automatic run after the NSE close
│   ├── data_check.py   # Weekly check that Yahoo still sends the fields the app reads
│   ├── backtest.py     # Backtest of price signals on past prices
│   ├── lowvol.py       # Monthly basket of the calmest stocks, for the backtest
│   ├── pledge_test.py  # Past pledge filings and the pledged basket, for the backtest
│   ├── distress.py     # Altman Z-Score: a warning for weak balance sheets
│   ├── pledges.py      # Promoter pledges from NSE shareholding filings: a risk warning
│   ├── bank_health.py  # A 0-5 health score for banks from their quarterly results on NSE
│   ├── track.py        # Track record of breakouts and main picks against the Nifty 50
│   ├── track_page.py   # The Track record tab
│   ├── paper.py        # Paper portfolio: pretend money trading the main picks
│   ├── paper_page.py   # The Paper portfolio tab
│   ├── trend_model.py  # Ranks rising stocks for the third paper portfolio (weights in trend_model.json)
│   ├── phone.py        # The daily message to your phone
│   ├── ntfy.py         # Sends it as a phone notification
│   ├── whatsapp.py     # Or sends it on WhatsApp
│   ├── backtest_page.py # The Backtest tab
│   ├── theme.py        # Colours, fonts, page frame and chart styling
│   ├── views.py        # Wording and filters the pages share (verdicts, run line)
│   ├── pipeline.py     # 4-step analysis pipeline (gather, F1, breakouts, swings)
│   ├── utils.py        # CSV/Excel I/O, validation, and rate limiting
│   ├── runner.py       # Background runs with progress for the dashboard
│   ├── results.py      # Results filtering and chart data
│   └── pages/          # Today, Stocks, Performance and Settings
├── static/fonts/       # Newsreader and Public Sans (SIL Open Font License)
├── tests/              # Unit tests
├── .github/workflows/  # CI: lint and tests on every push
├── data/               # Processed Excel outputs
├── logs/               # Application logs
├── temp/               # Uploaded CSVs, saved prices and saved financial statements
├── docs/               # Documentation
├── scripts/run.bat     # Windows launcher script
├── sample_stocks.csv   # Sample input CSV
└── pyproject.toml      # Project configuration
```

## Where results are kept

The latest results and their swing levels live in `data/history.db`, next to the run history.
Each save replaces them in one go, so a page never shows half-written results, and nothing
breaks if an Excel file is open. For a spreadsheet, use **Download all results** on Settings →
Advanced: Excel has every column plus the swing levels, CSV the stocks. The Stocks page
downloads the table as filtered.

Results kept before this change in `data/processed_data.xlsx` are copied into the database once,
at the next run or app start, and the file is renamed `processed_data.imported.xlsx` as a backup.
If it is open in Excel then, the copy is kept and only the rename is tried again later. An empty
`data/equity.db` from an old version is deleted.

## Backups

Each day the daily run copies `data/history.db` to `data/backups/history_<date>.db`, after the analysis so the copy has
that day's results. It keeps the newest 7, and one a week for 8 weeks. Settings shows the latest one and has **Back up now**. To restore, close the app and
copy a backup over `data/history.db`.

### A copy in the cloud

The app can also keep a copy of the database in your own free [Supabase](https://supabase.com) project, in case the PC is lost.
The database on the PC stays the main one, so a run works without internet to Supabase. The copy holds the results, watchlist
and paper trades, not the phone message settings.

1. In Supabase, create a new project and keep its database password.
2. Press **Connect** and copy the **Session pooler** link. The direct link does not work on many home connections.
3. Run `python run.py --mode cloud-copy`. It makes `data/cloud.json` (git ignores it).
4. Put the link in that file, with your password in place of `[YOUR-PASSWORD]`. In the password, write `@ : / ? # %` as
   `%40 %3A %2F %3F %23 %25`. Keep the link private: anyone with it can read and change that project.
5. Run the same command again. It copies now, and after every daily run from then on.

A free project switches itself off after a week without use. The daily copy normally prevents that. If it happens, the Today
page, a Windows notification and your phone (if set up) remind you once a day to switch it on again. They also warn when 400 of
the free 500 MB are used, which takes about a year with the Nifty 500.

To bring everything back, for example on a new PC, fill in `data/cloud.json` and run `python run.py --mode cloud-restore`. It
backs up any database already there, and refuses if that one has newer runs unless you add `--replace`.

## Run history

Every run is saved to `data/history.db`, with the date, settings, result and each stock's
score, signals, price, breakout and swing levels. Settings lists past runs, and the Today page shows what changed
since the run before: new and ended breakouts, F-Score changes and the signals behind them.

## Watchlist

Open a stock on the Stocks page and click Watch, with a note of why. Watched stocks are listed
on the Today page with their latest price, day's change and your note, and come first in its
breakouts; they carry a star on the Stocks page (the Watching filter). The watchlist is
kept in `data/history.db`, so clearing the results never removes it.

## Track record

Every breakout is recorded at the first run that finds it, and the Track record tab on Performance shows
what it did next. Each is bought at the first open after it was found (the next session's
open, or that day's open if the run was before 09:15 IST) and measured at the close 5, 20 and
60 sessions later, next to the Nifty 50 over the same days. Returns are before costs and
taxes, and are updated after every run. Breakouts are dated by the price bar that broke out.

Main picks are recorded and measured the same way, on the day a stock becomes one. A stock that
drops out and returns within 28 days is not counted again. The first run with this feature
records every current pick.

## Paper portfolio

The Paper portfolio tab on Performance trades ₹10 lakh of pretend money by fixed rules, starting with the first full
analysis after 26 December 2026. Each new session's analysis orders up to 2 main picks (highest F-Score, then highest
traded value), bought at the next open with 1/20 of the portfolio each and sold after 60 sessions. Tax, fees and an assumed
0.1% slippage come off each trade; dividends are left out, for the Nifty 50 too. "Clear all results" does not touch it.
A stock with no price for 20 sessions is sold at its last one and marked "stopped trading"; a real delisting can lose more.

Amounts on the tab and in the daily message are scaled to a ₹1,000 start (`SHOWN_START` in `src/paper.py`); percentages are the
same either way. A real ₹1,000 would do worse: it cannot buy whole shares of 20 stocks, and the flat selling fee, about ₹16,
would take far more of it.

A second portfolio, "Waits for an uptrend", starts with its own ₹10 lakh and follows the same rules with two changes:

- It buys only main picks that are rising: the 20-day average price is above the 50-day one, and the price is above its
  50-day and 200-day averages. A pick that is not rising is looked at again each day while it stays a main pick.
- It sells a stock that falls 20% below what it paid, at that price or at the open if that is lower. After an overnight fall of
  30% or more it waits 5 sessions, in case it is a split that Yahoo has not listed yet.

On 2016-2022 prices neither change raised the average return. The 20% limit made the worst losses smaller.

A third, "Follows the trend model", has the same 20% limit but does not use the main picks. It buys the favourites of a
formula (`src/trend_model.py`) that weighs 28 clues from past prices and ranks every Nifty 500 stock trending up.
The weights were learned on 2016-2022. In one test on 2023-2026 the fifth it liked best beat all rising stocks by 3.4% per
60-session purchase after costs. That test used today's index members, which flatters it, and it cannot warn of sudden falls. The
portfolio buys the top 2 a day from that fifth, a narrower choice than the one tested. It needs a list of 300 stocks or
more and adds about half a minute to a run. How the model was made and tested is on the `ml-trend-test` branch.

A fourth, "Buys when both agree", buys a stock only when it is a main pick and one of the formula's favourites too, best liked
first, with the same 20% limit. Few stocks pass both (6 on 29 December 2026), so it can hold mostly cash for weeks. The mix
cannot be tested on past prices, because Yahoo gives only 4-5 years of company accounts; this portfolio is its test.

Since 30 December 2026 every portfolio but the first skips a new stock that has the weak balance sheet warning, a promoter pledge
of 25% or more, or an F-Score of 0-3. A figure that is not known does not count against it. Stocks already bought or ordered
are kept. This is meant to avoid some bad falls, not to raise the return. The first stays as it was, to compare with.

**Daily message on your phone.** The daily run can send the day's main pick count, breakouts and paper portfolios as a
notification through [ntfy](https://ntfy.sh), a free app that needs no account.

1. Install ntfy from the Play Store or App Store.
2. Run `python run.py --mode phone-test`. It makes a random channel name in `data/ntfy.json` (git ignores it).
3. In the app, press **+** and type that channel name.
4. Run the same command again to get a test message.

Anyone who knows the channel name can read the messages, so keep it private. To change it, delete the file and start again. ntfy's
server sees the text and keeps it for 12 hours, so a phone that is offline for longer misses that day's message.

WhatsApp is used instead when ntfy is not set up. It goes through [CallMeBot](https://www.callmebot.com), a free, unofficial
service that sees your phone number and the message, and that was not taking new users on 1 January 2027. Get a key from it, run
`python run.py --mode whatsapp-test`, put your number (with +91) and the key in `data/whatsapp.json`, and run it again.

## Daily automatic run

Turn it on from Settings, or with `python run.py --install-schedule`
(`--remove-schedule` turns it off). Windows Task Scheduler then starts
`run.py --mode scheduled` on weekdays at 16:15 India time, every hour until 22:15, and
after you sign in. Each start runs a full analysis of the chosen list only if none has
finished since the latest NSE close, so holidays, finished days and extra starts do
nothing. It runs only while the PC is on; a missed day is caught up at the next sign-in
or start. Scheduled runs appear in the run history with the source "schedule".

### Backtest

The Backtest tab on Performance (or `python run.py --mode backtest --list nifty500 --hold 20`) tests
three signals on daily prices since 2016: the breakout, moving to within 10% of the 52-week high,
and that same move on above-average volume. Each is bought at the next day's open and sold at the
close a set number of sessions later, with 0.10% cost each way, and compared over the same days
with the Nifty 50 and with the average stock on the list. Stocks below the volume floor at the
time are skipped. A signal holds up if it beats the average stock with a t of 2 or more, judged
by month. Try ideas on 2016-2022 only; 2023 onwards is kept aside
for one final check (`--period holdout`), and the report says if it has been used before.
Every run is logged in `data/backtests/log.json`, so the report counts the variations tried.

It also tests low price swings, which is a ranking rather than an event: at each month's last
session it ranks the stocks by how much their daily returns spread over the past year (at
least 200 days), holds the calmest fifth from the next open to that month's last close, and
charges the cost both ways every month. The same pass mark applies, and the report also gives
the basket's swings a year and its worst fall, since smoother returns are its main claim.

And it tests the promoter pledge warning the same way: each month it holds every stock whose
newest NSE filing public by then shows 25% or more pledged. That needs every past filing, which
`python -m src.pledge_test` reads once into `data/backtests/pledge_history.json` (about 4 hours
for the Nifty 500; it carries on where it stopped, and waits and tries again when the connection
drops). Later, `python -m src.pledge_test --update` adds only new quarters. The row appears once
that file exists. A filing counts from the day it was first sent, but NSE serves only the
corrected figures for the few it corrected later, and filings before about 2023 count other
encumbered shares too.

Limits: the stocks are today's index members (companies that dropped out are missing, which
flatters the result), and the main pick is not tested, because Yahoo's statements allow only
about 18 months of past F-Scores.

Result on the Nifty 500, 2016-2022, held 20 sessions (run 25 December 2026): no signal held up.

| Signal | Trades | Gap to average stock | t | Gap to Nifty 50 |
|---|---|---|---|---|
| Breakout | 2,614 | -0.40% | -1.21 | +0.13% |
| Near 52-week high | 4,805 | +0.28% | 0.54 | +0.91% |
| Near 52-week high, on high volume | 3,542 | +0.07% | -0.83 | +0.73% |
| Low price swings (a month each) | 3,854 | -0.42% | -1.11 | +0.04% |

The calm basket swung 15% a year against 22% for the average stock, and its worst fall was
-19% against -37%. It was smoother but did not earn more, so it fails the pass mark; it lagged
most in 2021, when riskier stocks rallied.

Beating the Nifty 50 alone means little here: a check that bought on random days beat it by 0.34% a trade too,
because the list holds today's survivors.

Once a week the daily run also checks that Yahoo still sends every field and statement row
the scores use, for TCS, Maruti and HDFC Bank; the result is on Settings, and
`python run.py --mode check-data` runs it on demand. The log (`logs/equity_analysis.log`) is
moved aside at start-up once it passes 2 MB, keeping the last three.

## Symbols

Pick a Nifty index on Settings (Nifty 50, Next 50, 100, 200, 500, Midcap 150 or
Smallcap 250), or upload your own CSV under Advanced. Index lists are downloaded from NSE's niftyindices.com,
saved in `temp/`, and downloaded again when chosen once they are a month old. Runs use the list
chosen last (saved in `temp/current_list.json`), and the results hold only the stocks on it; earlier results stay in the run history.

In your own CSV, write NSE symbols as they appear on the exchange, such as `RELIANCE`, `M&M` or `BAJAJ-AUTO`;
`.NS` is added for you. Use `RELIANCE.BO` for BSE and `AAPL.US` for US stocks.

Prices use completed trading days only: during market hours today's bar is left out.

## Configuration

### Scan settings

Change these under Settings → Advanced → Scan settings, or on the command line. They are saved
in `data/settings.json` and every run reads them fresh, the daily one included.

| Setting | Default | Allowed | Option |
|---|---|---|---|
| F-Score cutoff for the breakout scan | 4 | 0–9 | `--fscore-cutoff` |
| Market-cap cutoff for scoring | ₹1,000 crore | 0 or more | `--mcap-cutoff-crore` |
| Volume floor (average traded value a day) | ₹10 crore | 0 or more (0 turns it off) | `--volume-floor-crore` |
| Fast moving average | 20 days | 5–100, shorter than the slow | `--fast-window` |
| Slow moving average | 50 days | 10–250 | `--slow-window` |
| Swing window (days each side) | 5 | 2–20 | `--swing-window` |

A command-line option applies to that run only; add `--save-settings` to keep it. For each
setting the value used is, first to last: the command line, an environment variable (only
`F1_MCAP_THRESHOLD`, in rupees, such as `50e9`), the saved value, the default. Settings shows
where each value comes from; one set by an environment variable can't be changed there. The
market-cap cutoff is in rupees; other currencies are converted with Yahoo's rate.

### Other configuration

These live in [src/config.py](src/config.py):
- `DEFAULT_SYMBOL_SUFFIX`: Added to symbols without one (default `.NS`; set to empty to add none)
- `INFO_MAX_AGE_HOURS`: Step 0 re-fetches company info older than this (default `24`), and always info saved before the last market close
- `STATEMENTS_MAX_AGE_DAYS`: Financial statements are downloaded again after this many days (default `7`)
- `PROCESS_DATA_FILE_PATH`: The old results workbook (`data/processed_data.xlsx`), read once to move its results into the database

A number setting that is not a number, or is out of range, is ignored: the app uses the default,
logs a warning and lists it at the top of the Settings page. A bad saved scan setting is ignored
the same way; a bad command-line value stops the run and says why.

## How the F-Score works

The score follows Piotroski (2000): nine yes/no checks, one point each, for a score from 0 to 9.
Return on assets and asset turnover use assets at the start of the year, and the debt ratio uses
average assets, so each check needs three years of balance sheets.

- **Strong** is 7-9, **Mixed** 4-6 and **Weak** 0-3. The breakout scan looks at stocks scoring 4 or more.
- A check is **unknown** when Yahoo lacks the data, and earns no point. With fewer than 7 known checks,
  no score is given.
- The older weighted score (50/30/20 points for profitability, debt and liquidity, and efficiency, out
  of 100) is still saved as `Weighted F-Score` in the results and the downloads, for comparison.
  Workbooks and runs saved before the change get their 0-9 score from their saved checks.
- **Main pick** is an F-Score of 7 or more, plus either value (cheapest fifth by P/B) or near the
  52-week high. It shows on Stocks only, as a chip and a reason line; it stays off Today until its
  live track record shows it works. A stock with an F-Score of 0-3 gets a weak warning.
- **Weak balance sheet** warns in a stock's details and the watchlist when its Altman Z-Score is
  below 1.1 (the version for non-manufacturers and emerging markets, from the latest year's
  statements). Financial, power and property companies are left out. It is a reason to check the
  debt, not a forecast: it also flags some large, steady companies, it cannot be backtested on
  Yahoo's 4-5 years of statements, and it never changes the F-Score or the main pick.
- **Promoter pledge** warns in a stock's details and the watchlist when promoters have pledged
  25% or more of their shares. A price fall can force lenders to sell pledged shares, and Indian
  studies link high pledging to crashes. The figure comes from each NSE stock's latest quarterly
  shareholding filing (`nseindia.in`), read by the run's Pledges step and kept in the database by
  quarter; clearing results keeps it. A stock is read again 95 days after its last quarter; one
  waiting for its next filing is asked weekly, and up to 25 up-to-date stocks a run are checked
  for corrections (each about monthly). A filing that cannot be read clearly is left blank, not
  shown as 0%. Older filings (before about 2023) count other encumbered shares too, and
  say "pledged or otherwise tied up". If NSE cannot be reached, the step keeps the stored
  figures and the run goes on. It never changes the F-Score or the main pick. On 2016-2022 such
  stocks did not trail the average stock, but swung more and fell further (see Backtest).
- **Bank health** gives banks a score of 0-5, since the F-Score does not suit them. One point each for:
  bad loans a smaller share of loans than a year ago; bad loans after provisions of 0.5% of loans or
  less; at least 70% of bad loans provided for; profit of at least 1% of assets a year; and core
  capital (CET1) of at least 12%. The figures come from the quarterly results banks file with NSE,
  read by the run's Bank health step and kept when results are cleared. A figure the bank does not
  give is "not known", never a fail. It is a health check, not a buy signal: the cutoffs are
  judgement and are not tested against returns, and the main pick, the filters and the breakout
  scan do not use it. Other lenders do not file bad loans or capital there, so they stay unscored.
- **Near the 52-week high** means the last close is within 10% of the year's highest price (the
  day's high where known; a stock needs 200 days of prices). Studies of Indian stocks found it a
  steadier signal than plain momentum. The Stocks page has a Near high chip and a From high column;
  the Today page lists the closest ten, thin stocks left out.
- **Value stocks** are the cheapest fifth of your list by price-to-book (Yahoo's figure, already in the
  trading currency). Piotroski found the score works best on them. The Stocks page has a Value chip, a
  P/B column and a Max P/B box under More filters.
- **Banks, insurers and lenders are not scored**, because they do not report figures such as a current
  ratio. They skip the F-Score filter and are scanned for breakouts on price alone.
- **Thin stocks** trade less than the volume floor (₹10 crore a day by default): the average of
  close × volume over the last 20 sessions, in rupees. They are still scored but never flagged as
  breakouts, and the Stocks page shows them only under the Thin trading chip (and Watching), so
  stocks too small to trade at the shown price stay out of the way. The floor is in Settings →
  Advanced → Scan settings; 0 turns it off.
- `F-Score Status` shows the result, such as `6 of 8 passed, 1 unknown`, or why there is no score. The
  `Signal:` columns in the downloads list each signal.

## Documentation

- [Documentation Overview](docs/README.md)
- [Quick Start Guide](docs/QUICKSTART.md)
- [Setup Guide](docs/SETUP.md)
