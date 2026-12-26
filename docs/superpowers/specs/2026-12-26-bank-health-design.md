# Bank health (P2.7)

Approved 2026-12-26. Banks have no F-Score, so they get their own 0-5 score. It is a health check,
not a buy signal: the cutoffs are chosen by judgement and are not tested against returns.

## Data

Quarterly results ("Integrated Filing - Financials") that companies send NSE, standalone XBRL.
Checked on the 61 lenders in the Nifty 500 (September 2026): all 26 banks give every figure, for that
quarter, the two before it and the same quarter a year earlier. None of the 35 other lenders give
bad loans or capital, so they stay "Not scored": profit alone would flatter risky lenders.

- `ReturnOnAssets` is not used: some banks file a quarterly figure and others a yearly one. Profit
  since April is scaled to a year and divided by total assets at the end of the period.
- Total assets come only in the September and March filings, so for June and December results the
  profit check uses the latest of those two.
- `AdditionalTier1Ratio` is not used: two banks file total Tier 1 there. `CET1Ratio` is.
- A bank may label the six months to September as the quarter, so periods are read from the dates.
- Corrected filings are listed as "Revision", sometimes months later; the newest one counts.

## Checks

| Check | Passes when |
|---|---|
| Falling bad loans | gross bad loans are a smaller share of loans than a year ago |
| Low bad loans after provisions | 0.5% of loans or less |
| Bad loans provided for | 70% or more |
| Profit on assets | 1% a year or more |
| Core capital | CET1 of 12% or more |

A missing or impossible figure makes a check "not known", never a fail. With fewer than 4 known
checks, or results over a year old, there is no score.

## Parts

- `src/bank_health.py`: reads filings, applies the checks, decides which banks to ask NSE about.
- `bank_results` and `bank_checks` tables. Both are new and nothing else changes, so the schema
  version stays at 6 and older code can still open the database.
- Run step 5 "Bank health". Like the pledge step it never fails the run, and it stops after three
  refusals in a row. New results are looked for weekly once 95 days have passed since the last
  quarter, and corrections monthly.
- Shown in the F-Score column as "Bank health 4/5", in the verdict and in the list of checks.
  It is separate from the F-Score: filters, the main pick and the breakout scan do not use it.

## Approaches considered

- Yahoo's figures: no bad loans or capital.
- Scoring all lenders on profit and leverage: complete, but hides loan losses.
- Banks only, from NSE filings (chosen).
