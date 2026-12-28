# Pledge warning backtest (TODO P5.6e) — design

Status: approved 2026-12-25

## Why

The app warns when promoters have pledged 25% or more of their shares. The user wants to know
whether that warning earns its place: did such stocks do worse than the average stock?

## Goals

- Test on 2016-2022 (the backtest's development period; filings exist from about 2018).
- Keep 2023 onwards unused, as the backtest already does for every signal.
- Show the result as one more row on the Backtest page, judged by the same pass mark.

Non-goals: changing the warning, the pick, or the live pledges table.

Anti-goals: using a filing before the day it went public; a download that has to start over
after a failure.

## Approaches

1. **Monthly basket (chosen).** At each month's last session, the basket is every stock whose
   newest filing public by that day shows 25% or more pledged. Hold it for the next month, like
   the low-swings basket. Reuses that test, its pass mark and its page row; no stock counts twice.
2. Fixed hold after each filing (about 3 months). Closer to "the next quarter", but holds
   overlap and the pass mark fits less well.

## Design

- `src/pledge_test.py`
  - `download(symbols, session=None, path=None)` reads every past filing of each NSE stock
    (all years) into `pledge_history.json` in the backtest folder. Saved after each stock, so a
    stopped download resumes where it left off. Stocks already in the file are skipped. NSE
    refusing 3 stocks in a row stops it, like the daily step. `python -m src.pledge_test` runs it.
  - A filing counts from its **submission date** (when it was first sent), falling back to its
    broadcast date. NSE lists one row per quarter: a correction replaces the file and gets a
    later broadcast date, sometimes years later. So a corrected quarter uses the corrected
    figures from the first filing day; the report counts such filings. Mid-quarter filings are
    kept; at each month's end the newest quarter public by then wins.
  - A filing `pledges.read_filing` cannot read clearly is skipped, never counted as 0.
  - A filing older than a year at the month's end is ignored (`pledges.is_current`).
  - `pledged_baskets(prices, history, volume_floor)`: month end → stocks at 25% or more that are
    not thin that day.
  - `test(...)` gives the backtest row: the low-swings basket rules (buy the next open, sell the
    month's last close, cost both sides), with how many stocks the basket held each month.
- `src/lowvol.py`: `basket_trades` takes the baskets as an option instead of always ranking by
  calm.
- `src/backtest.py`: `run` adds the pledge row when the history file exists. It never downloads.
- `src/backtest_page.py`: a signal can carry its own note under the table (the pledge note gives
  basket sizes and the pre-2023 caveat).

## Known limits (said on the page or in the TODO)

- Today's Nifty 500 only: stocks that failed or left are missing, which may flatter pledged
  stocks.
- Before about 2023, filings count other encumbered shares too.
- Few stocks pledge that much, so the basket may be small and the result inconclusive.

## Left to the builder

Names of helpers, the history file's exact shape, test fixtures.
