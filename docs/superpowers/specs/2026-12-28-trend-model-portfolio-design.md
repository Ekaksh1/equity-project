# Third paper portfolio: follows the trend model

Status: approved in chat on 28 December 2026, built the same day.

## Why
The model passed its tests on past prices (branch `ml-trend-test`, `research/RESULTS.md`), but those use today's Nifty 500 members,
and no unseen years are left. Picking before the result is known is the only fair test that remains.

## Approaches
1. **Save the tested weights as plain numbers (chosen).** Exactly the tested model, and no new package.
2. Run scikit-learn in the app. A large package for one weighted sum.
3. Learn again every month. It would become a different, untested model.

## Rules
- Each full analysis ranks all liquid Nifty 500 stocks trending up. The best fifth are favourites, as tested.
- It orders the top 2 favourites a day not already held. The test bought the whole fifth, so this is narrower.
- 20 stocks, 60 sessions, the 20% limit and costs, as in the uptrend portfolio.
- With fewer than 300 stocks, or prices for less than 80% of the list, it orders nothing that day but still values and sells.

## Parts
- `src/trend_model.py` and `trend_model.json`: clues, weights and favourites. Its prices are kept apart from the app's, because
  batch downloads carry no splits, which the portfolios need.
- `src/paper.py`: a third `Rules`. The tab, chart and daily message each gain it.
- Checked: on eight days of 2023-2026 its scores matched the research code's, apart from one newly listed stock.
