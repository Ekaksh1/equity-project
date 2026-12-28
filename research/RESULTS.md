# ML trend test: result, 28 December 2026

Run: `python research/ml_trend.py <price cache>` and `python research/ml_checks.py <price cache>` (needs scikit-learn).

**It passed all three marks, which were fixed before the run.** Learned on 2016-2020 (17,736 examples), tested once on
2021-2022 (13,043). Nifty 500 stocks in an uptrend, held 60 sessions with a 20% limit, after costs.

| Mark | Result |
|---|---|
| Favourite fifth beats all uptrends, t 2+ | +4.28% a purchase, t 3.17 |
| Ahead in both years | 2021 +4.83%, 2022 +3.55% |
| Honest chance of a 10% fall, within 10 points | Yes: largest miss 8 points (said 55%, was 47%) |

Checks made afterwards, which can only weaken it:

- Against equally jumpy stocks: +3.15% (t 2.90). Without its five best stocks: +3.12% (t 2.86).
- On stocks already busy in 2016-2017: +3.64% (t 3.86). None of seven simple clues worked in both years.
- Learned before 2018 and tested on 2018 it lost: -0.70%. 2019 was +2.35% and 2020 +1.71%, neither with t 2.
- At spotting falls it is no better than jumpiness alone (AUC 0.639 against 0.649).

Still against it: the stocks are today's index members, so failures are missing, and two test years are few. In 2019-2020,
used to choose between three models, the winner was ahead by +1.84% (t 1.60).

## Final test on 2023 onwards: passed

`python research/ml_final.py <price cache>`, run once on 28 December 2026. The marks were committed first (a3e6654). Same model and rules,
learned on 2016-2022 (32,750 examples), tested on purchases from 3 January 2023 to 28 September 2026 (32,629).

| Mark | Result |
|---|---|
| Favourite fifth beats all uptrends, t 2+ | +3.40% a purchase, t 3.54 |
| Ahead in at least 3 of 4 years | All four: 2023 +3.88%, 2024 +3.35%, 2025 +1.23%, 2026 +5.76% |
| Honest chance of a 10% fall, within 10 points | Yes: largest miss 9 points (said 49%, was 40%) |

Per purchase: favourites +10.48%, all uptrends +6.57%, average stock +6.68%. Lost money: 36% against 42%.
At spotting falls it is still no better than jumpiness alone (AUC 0.663 against 0.664).

The past is now used up: any later change to the model has no unseen years left to be judged on. The stocks are still today's index
members, which flatters it by an unknown amount. Only a live record, picking before the result is known, can settle that.

# Can a model make money holding stocks for 1, 3 or 5 days?

Not on this evidence. `python research/ml_short.py <price cache> <1, 3 or 5>`, run on 28 December 2026. The marks are at the top of that file
and were written before the first run, but not committed before it. Learned on 2016-2020, tested on 2021-2022: the 10 best stocks each evening,
bought at the next open, sold at the close 1, 3 or 5 sessions later. Costs are 0.42% for a buy and a sell.

| Held | Ahead of the average stock before costs | After costs | 2021 | 2022 | Rs 100 became (average stock) | Result |
|---|---|---|---|---|---|---|
| 1 day | +0.345% (t 4.06) | -0.078% (t -0.89) | +0.124% | -0.282% | 75 (92) | Fail |
| 3 days | +0.576% (t 2.57) | +0.152% (t 0.65) | +0.585% | -0.289% | 150 (126) | Fail |
| 5 days | +1.028% (t 2.67) | +0.601% (t 1.54) | +1.421% | -0.239% | 223 (137) | Fail |

The model does find something, but costs take most or all of it. What is left came from 2021. For 5 days, without its 5 best stocks it was
+0.264% (t 0.96), and it was ahead in 12 of 24 months. The average stock pays no costs here, which is slightly generous to it.
None passed, so 2023 onwards was not used for this. Same-day trading was not tested: it needs live prices.
