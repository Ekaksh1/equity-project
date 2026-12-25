# Promoter pledge warning (P5.6, "Later" item) — short design

Status: approved 2026-12-25.

## Why

When promoters pledge their shares against loans, a price fall can force lenders to sell those
shares, which pushes the price down further. Indian studies (Chauhan, Mishra & Spahr 2021)
link high pledging to more crash risk. The owner wants second opinions beside the F-Score. This
is a risk flag, like the Altman warning: it tells the owner to look closer, and it never changes
the score or the main pick.

## Source (checked 2026-12-25)

- NSE moved to `https://www.nseindia.in`. Its pledge page and `/api/corporate-pledgedata` return
  empty tables, even for a year, so they are not used.
- `/api/corporate-share-holdings-master?index=equities&symbol=X` lists every quarter's
  shareholding filing (back to 2015), each with a link to its XBRL file (from June 2018 on).
  It needs the cookies NSE sets when its page is opened first, and a browser User-Agent.
- Each XBRL file (about 300 KB, about 0.7 s) gives, in the promoter group's context
  (`ShareholdingOfPromoterAndPromoterGroup_ContextI`, or `...GroupI` in older files):
  - `NumberOfShares`: promoter shares.
  - Newer files: `NumberOfSharesEncumberedUnderPledged`, pledged shares only.
  - Older files (before about 2023): `PledgedOrEncumberedNumberOfShares`, pledged plus other
    encumbered shares.
- Checked on Adani Enterprises: 10 of 10 sampled quarters read, 30.8% (2018) down to 0.8% (2026).

## Approaches

1. **Database table, filled once a quarter by the daily run** (recommended). Stores every
   quarter read, so the history is there for the backtest later. Costs one new table.
2. A pickle cache like the statements cache. Simpler, but the backtest would need it moved into
   the database later anyway.
3. Fetch on demand when a stock's details open. No run cost, but slow pages, and no warning on
   Today or the watchlist.

## What

- **New module `src/pledges.py`**: opens an NSE session, lists a stock's filings, reads the
  latest XBRL file, and returns quarter date, promoter shares, pledged shares, and whether the
  figure is "pledged" or "pledged or encumbered". Only NSE stocks (`.NS`); others get nothing.
- **Storage**: new table `pledges(symbol, quarter, promoter_shares, pledged_shares, kind,
  read_at)`, one row per stock per quarter. Kept when results are cleared, like the watchlist,
  because it is slow to rebuild.
- **When**: a new "Pledges" step in the full run, after scoring. For each stock it lists the
  filings only if its newest stored quarter is over 95 days old or missing, and it reads only
  quarters not stored yet. The first run on the Nifty 500 takes about 6 to 10 minutes. Later
  runs check only stocks due a new quarter. A failure for one stock is logged and skipped. If
  NSE refuses three in a row, the step stops and the run goes on. The live run status shows the
  step like the others.
- **Measure**: pledged share = pledged shares / promoter shares, from the latest stored quarter.
  Saved in a new results column `Promoter pledge`. Empty when there are no promoters or no data.
- **Warning**: at 25% or more, "Promoters have pledged 32% of their shares (Sep 2026)", or
  "pledged or otherwise tied up" for older-layout figures. Shown where the Altman warning is
  shown: a stock's details, Today and the watchlist. In a stock's figures, always shown when
  known: "0.8% of promoter shares pledged (Sep 2026)".
- **Not changed**: the F-Score, the main pick, the breakout and swing scans.

## Later (not in this change)

- Backtest on 2018–2022: does a stock with 25% or more pledged do worse over the next quarter
  than the average stock? It needs every quarter for the Nifty 500 (about 37 files a stock,
  about 3 to 4 hours once). The older figures include other encumbered shares, so the test
  measures something slightly broader than pledging.

## My calls (correct any)

- 25% as the line: a common Indian cut-off for "high" promoter pledging. A fixed constant,
  not a setting, until the backtest says otherwise.
- The latest quarter only, no trend ("rising pledges") in this change.
- Old-layout figures are shown, with the broader wording, rather than hidden.

## Tests

- XBRL reading on two saved sample files, one of each layout (trimmed to the needed tags).
- Due logic: skip a stock with a quarter under 95 days old; read only new quarters.
- NSE failures: one bad stock is skipped; three refusals stop the step without failing the run.
- Warning text at 24.9%, 25% and missing, and both wordings; page tests for details, Today
  and the watchlist.
