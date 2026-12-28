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
2023 onwards has not been used.
