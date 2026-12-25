# Comparing the signals in one backtest (P5.5)

Approved in chat on 2026-12-25.

## Why

The Today page leads with breakouts, and the main pick (P5.4) is shown on Stocks only, because
neither has been shown to work. This compares the signals fairly before anything is promoted.

## Approaches considered

- **Backtest the main pick from Yahoo's statements.** Rejected: Yahoo allows about 18 months of past
  F-Scores, with no publication dates and figures that may have been restated later.
- **Backtest price-only signals, and record the main pick live.** Chosen.

## The test

- Three signals: the breakout as the scan uses it; moving to within 10% of the 52-week high;
  the same move only when that day's volume is above its 20-day average.
- Nifty 500, 2016-2022, bought at the next open, held 20 sessions, 0.10% cost each way.
- Stocks below the volume floor on the signal day are skipped, using only that day and earlier.
- Yardsticks over the same days: the Nifty 50, and the average stock on the same list that was
  not thin. The second one matters more: it carries the same missing-delisted-companies flattery.
- Evidence is judged by entry month, and the t-value allows for trades that overlap months.

## Pass mark

Ahead of the average stock after costs with t of 2 or more on 2016-2022, then still ahead in one
final check on 2023 onwards. That check is run only when the user asks for it.

## Live record

Each stock that newly becomes a main pick in a finished run is saved and measured after 5, 20
and 60 sessions, like breakouts. One that drops out and returns within 28 days is not new.
The first run with this feature records every current pick, as they can all be bought then.

## Not changed

The Today page keeps its main list until the user has seen the numbers.
