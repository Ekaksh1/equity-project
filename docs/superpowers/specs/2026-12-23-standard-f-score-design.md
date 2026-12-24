# Standard F-Score (0-9) and cutoffs

Date: 2026-12-23. Status: approved by the owner on 2026-12-23 ("Use 4 or more").
TODO items: P2.1 (match the published F-Score) and P2.3 (review the cutoffs).

## Why

The app weights the nine Piotroski checks 50/30/20 into a 0-100 score, so its numbers match no
published study, and three checks divide by the wrong year's assets. The owner wants the standard
score, so that "strong" means what the research means by it.

## What changes

1. **The score is the count of checks passed, 0-9** (Piotroski 2000). A check Yahoo has no figures
   for earns no point. Fewer than 7 known checks still gives no score.
2. **The paper's denominators.** Return on assets, its change, cash flow and asset turnover use
   total assets at the *start* of the year (the previous year-end). The debt ratio uses *average*
   total assets for the year. The prior year's ratios need a third year of assets; Yahoo's annual
   statements carry four, and a missing year makes that check unknown, not failed.
   (Cash flow above profit compares cash flow with profit, so its denominator cancels.)
3. **Cutoffs.** Strong 7-9, Mixed 4-6, Weak 0-3. The breakout scan looks at stocks scoring
   **4 or more** (the owner's choice; it was "above 30 of 100", about 3 of 9). The Stocks chip is
   "F-Score 7+", the minimum-score slider runs 0-9, and the spread chart has one bar per score.
4. **The weighted score stays in the data, not on screen.** The workbook keeps it as
   "Weighted F-Score" (renamed from "Piotroski F1 Score") and downloads include it; the pages
   show only the 0-9 score. The new 0-9 column is "F-Score".
5. **Old results are converted, not dropped.** Every saved run and the workbook store each
   stock's nine pass/fail results, so the 0-9 score of an old result is its number of passes.
   The history database gains a `standard_score` column (filled from the saved results when the
   app opens it), and the workbook's "F-Score" is filled the same way until the next scoring run.
   So "What changed" and the track record compare like with like from the start. Old results used
   the old denominators, so a converted score can differ by a point from a fresh one.

## Approaches considered

- **Reuse the score column for 0-9 (rejected):** a stored 57.5 would read as "57.5 of 9" until
  rescored, and history would mix scales.
- **Show both scores with a switch (rejected):** a second number to explain, against the owner's
  "easier use, not complexity" aim.
- **New 0-9 column, weighted kept in data, old results converted from their saved checks
  (chosen).**

## Not changing

The nine checks themselves, the 7-known minimum, the bank exclusion, the market-cap cutoff, and
the breakout rule.

## Plan (built inline, each step test first)

1. `models.FinancialAnalysis`: the paper's denominators; `standard_score` (passes) beside the
   weighted `f_score`. Tests: hand-worked statements with four years, a missing third year.
2. Workbook columns: `F_SCORE_COLUMN = "F-Score"`, `WEIGHTED_SCORE_COLUMN = "Weighted F-Score"`;
   step 1 writes both; `models.with_standard_scores(df)` renames the old column and fills a
   missing 0-9 score from the signal columns. Used by `results.load_results` and the pipeline's
   workbook reads.
3. Cutoffs: `F1_THRESHOLD = 4` used as "4 or more"; `views` bands 7/4; chip, slider, chart bins,
   score bars (out of 9), `changes` wording.
4. History: `standard_score` in `run_stocks` and `signals`, added and back-filled on open;
   `changes` and the track record use it.
5. Full suite, browser check on the scratch copy, README "How the F-Score works", TODO.
