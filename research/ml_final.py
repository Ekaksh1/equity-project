"""The final test of the model from ml_trend.py on 2023 onwards. It is only fair once.

Run from this folder:  python research/ml_final.py <backtest price cache .pkl>

Nothing is chosen here: the same linear model, clues, 60 sessions, 20% limit and costs as before.
It learns from 2016-2022, as it would have been used, and is tested on purchases from 2023.

Pass marks, fixed and committed before the run. The model passes only if all three hold:
  1. Its favourite fifth beats all uptrends after costs, with a monthly t of 2 or more.
  2. It is ahead in at least three of the four years 2023-2026.
  3. Its chance of a 10% fall within 20 sessions is honest: within 10 points in every fifth.
"""

import sys

import pandas as pd
from ml_trend import examples, fit, gap, period
from sklearn.metrics import roc_auc_score


def main() -> None:
    d = examples(pd.read_pickle(sys.argv[1]), pd.Timestamp("2026-12-31"))
    names = [c for c in d.columns if c not in ("day", "symbol", "entry", "exit", "net", "average", "fell10", "edge")]
    learn, test = period(d, "2016-01-01", "2022-12-31"), period(d, "2023-01-01", "2026-12-31")
    r = fit("linear", learn, test, names)
    g, t, years = gap(r, r["top"])
    print(f"Learned from {len(learn):,}, tested on {len(test):,} ({test.entry.min().date()} to {test.entry.max().date()}), {test.symbol.nunique()} stocks")
    print(f"Per buy: all uptrends {r.net.mean():+.2%}, favourites {r[r.top].net.mean():+.2%}, average stock {r.average.mean():+.2%}")
    print(f"Lost money: all {(r.net < 0).mean():.0%}, favourites {(r[r.top].net < 0).mean():.0%}")
    print(f"Favourites ahead by {g:+.2%} (t {t:.2f}); " + ", ".join(f"{y} {x:+.2%}" for y, x in years.items()))
    r["band"] = pd.qcut(r["p_fall"], 5, labels=False)
    bands = r.groupby("band").agg(said=("p_fall", "mean"), real=("fell10", "mean"), net=("net", "mean"), n=("net", "size"))
    print(f"10% fall within 20 sessions: AUC {roc_auc_score(r.fell10, r.p_fall):.3f}; vol_60 alone {roc_auc_score(r.fell10, r.vol_60):.3f}")
    print(bands.round(3).to_string())
    marks = [g > 0 and t >= 2, int((years > 0).sum()) >= 3 and len(years) == 4, bool(((bands.said - bands.real).abs() <= 0.10).all())]
    for text, ok in zip(("1. favourites beat all uptrends, t 2+", "2. ahead in at least 3 of 4 years", "3. honest chances"), marks):
        print(f"{'PASS' if ok else 'FAIL'}  {text}")
    print("RESULT:", "PASS" if all(marks) else "FAIL")


if __name__ == "__main__":
    main()
