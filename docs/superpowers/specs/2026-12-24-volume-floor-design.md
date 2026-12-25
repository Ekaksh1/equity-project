# Volume floor for thin stocks (P5.2) — short design

Status: approved 2026-12-24 (the owner chose "hide by default").

## Why

The owner wants to screen the Nifty 500, where the F-Score's edge in Indian studies is largest.
Many of those stocks trade too little to buy or sell at the shown price. A stock that trades
under a floor should never be put forward as a breakout, and should stay out of the way unless
asked for.

## What

- **Avg traded value**: per stock, the mean of close × volume over the last 20 trading days,
  in rupees (other currencies converted with `currency.inr_rate`, as the market-cap cutoff is;
  no rate → value left empty and the stock is not called thin). Saved in a new column
  `avg_traded_value`. Worked out in the Breakouts step from the saved year of prices.
- **Floor**: new scan setting `volume_floor`, rupees, default ₹10 crore (10e7; it was ₹5 crore until 2026-12-25), 0 or more,
  0 turns it off. Settings → Scan settings box "Volume floor (₹ crore a day)"; command line
  `--volume-floor-crore`. Recorded with each run like the other settings.
- **Thin**: a stock with a known traded value below the floor. A new bool column `thin`.
  - The breakout scan never flags a thin stock.
  - Today: thin stocks never appear (breakouts are already none; the watchlist still shows a
    watched thin stock, since the owner chose it).
  - Stocks page: thin stocks are hidden from every view but a new "Thin trading N" chip, which
    lists only them. The count line says how many are hidden. Opening one by address
    (`/stocks?stock=X`) still works.
  - Thin stocks are still scored and get swing levels.
- **Prices**: the Breakouts step now prefetches prices for every stock (not only those at the
  F-Score cutoff), so the traded value exists for all; the Swings step reuses the saved prices,
  so a run downloads the same amount.

## Approaches considered

1. Hide by default, keep scored (chosen by the owner).
2. Drop thin stocks before scoring: faster runs, but they vanish without trace (rejected).

## Not in scope

Changing the chosen list, the backtest's rule (P5.5 compares volume checks), or a per-stock
override.

## Left to the builder (my calls)

- Mean of close × volume uses the adjusted close Yahoo sends; fine for a liquidity floor.
- Fewer than 20 days of prices → mean over what there is; no prices → empty, not thin.
- Measure a full run on a copy of the data with the Nifty 500 and record the time in the TODO.
