"""Can a model tell which uptrends will last? An experiment, not part of the app.

Run from this folder:  python research/ml_trend.py <backtest price cache .pkl>

Every fifth session, each liquid Nifty 500 stock in an uptrend is one example. The model sees only
what was known at that close; buying is at the next open and selling 60 sessions later, or
at 20% down. Learns from 2016-2020 and is tested once on 2021-2022. The model's settings are
chosen inside 2016-2020 (learn to 2018, check on 2019-2020). Examples whose outcome runs past the end of
their period are dropped. 2023 onwards is left for research/ml_final.py.

Pass marks, fixed before the first run. The model passes only if all three hold on 2021-2022:
  1. The fifth of uptrends it likes best beats all uptrends after costs, both with the 20% exit,
     with a monthly t of 2 or more.
  2. It is ahead in 2021 and in 2022.
  3. Its chance of a 10% fall within 20 sessions is honest: in every fifth of the examples by
     predicted chance, the real share is within 10 points of the predicted one.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import backtest as b  # noqa: E402

END = pd.Timestamp("2022-12-31")
HOLD, STEP, STOP, COST, FLOOR = 60, 5, 0.20, 0.001, 1e8


def examples(prices: dict[str, pd.DataFrame], last: pd.Timestamp = END) -> pd.DataFrame:
    prices = {s: h[(h.index <= last) & (h["Open"] > 0) & h["Close"].notna()] for s, h in prices.items()}
    nifty = prices.pop(b.BENCHMARK)
    prices = {s: h for s, h in prices.items() if len(h) > 320}
    average = b.AverageStock(prices, FLOOR)
    grid = set(nifty.index[::STEP])
    close = nifty["Close"]
    above = pd.DataFrame({s: h["Close"] > h["Close"].rolling(50).mean() for s, h in prices.items()})
    market = pd.DataFrame({
        "mkt_20": close.pct_change(20), "mkt_60": close.pct_change(60), "mkt_200avg": close / close.rolling(200).mean() - 1,
        "mkt_vol": close.pct_change().rolling(20).std(), "breadth": above.astype(float).mean(axis=1).reindex(nifty.index),
    })
    parts = []
    for symbol, h in prices.items():
        c, v = h["Close"], h["Volume"]
        change, m20, m50, m200 = c.pct_change(), c.rolling(20).mean(), c.rolling(50).mean(), c.rolling(200).mean()
        f = pd.DataFrame({f"ret_{n}": c.pct_change(n) for n in (5, 20, 60, 120, 250)})
        f["to_20"], f["to_50"], f["to_200"], f["cross"] = c / m20 - 1, c / m50 - 1, c / m200 - 1, m50 / m200 - 1
        f["slope_50"] = m50.pct_change(20)
        f["to_high"], f["to_low"] = c / c.rolling(250).max() - 1, c / c.rolling(250).min() - 1
        f["vol_20"], f["vol_60"] = change.rolling(20).std(), change.rolling(60).std()
        f["vol_ratio"], f["worst_day"] = f["vol_20"] / f["vol_60"], change.rolling(20).min()
        f["volume_ratio"] = v.rolling(20).mean() / v.rolling(120).mean()
        f["traded"] = np.log((c * v).rolling(20).mean().clip(lower=1))
        use = (m20 > m50) & (c > m50) & (c > m200) & b.liquid_flags(h, FLOOR) & h.index.isin(grid)
        o, low, cl, days = h["Open"].to_numpy(), h["Low"].to_numpy(), c.to_numpy(), h.index
        rows = []
        for t in np.flatnonzero(use.to_numpy()):
            e = t + 1
            if e + HOLD >= len(h):
                break
            floor, paid = o[e] * (1 - STOP), o[e] * (1 + COST)
            hit = np.flatnonzero(low[e:e + HOLD + 1] <= floor)
            sold = cl[e + HOLD] if not len(hit) else floor if hit[0] == 0 else min(o[e + hit[0]], floor)
            avg = average.between(days[e], days[e + HOLD])
            rows.append((days[t], symbol, days[e], days[e + HOLD], sold * (1 - COST) / paid - 1, avg,
                         low[e:e + 21].min() <= o[e] * 0.9))
        if rows:
            y = pd.DataFrame(rows, columns=["day", "symbol", "entry", "exit", "net", "average", "fell10"])
            parts.append(y.join(f, on="day").join(market, on="day"))
    d = pd.concat(parts, ignore_index=True).replace([np.inf, -np.inf], np.nan).dropna()
    for name in ("vol_60", "ret_60", "ret_250", "to_high", "traded"):
        d[f"rank_{name}"] = d.groupby("day")[name].rank(pct=True)
    d["edge"], d["fell10"] = d["net"] - d["average"], d["fell10"].astype(int)
    return d


def models(kind: str) -> tuple:
    if kind == "linear":
        return (make_pipeline(StandardScaler(), Ridge(alpha=1000)), make_pipeline(StandardScaler(), LogisticRegression(C=0.01, max_iter=1000)))
    leaves, leaf = {"small trees": (4, 1000), "larger trees": (12, 400)}[kind]
    args = dict(max_leaf_nodes=leaves, min_samples_leaf=leaf, learning_rate=0.04, max_iter=150, l2_regularization=10.0, random_state=0)
    return HistGradientBoostingRegressor(**args), HistGradientBoostingClassifier(**args)


def fit(kind: str, learn: pd.DataFrame, test: pd.DataFrame, names: list[str]) -> pd.DataFrame:
    edge, fall = models(kind)
    edge.fit(learn[names], learn["edge"].clip(-0.5, 0.5))
    fall.fit(learn[names], learn["fell10"])
    out = test.copy()
    out["likes"], out["p_fall"] = edge.predict(test[names]), fall.predict_proba(test[names])[:, 1]
    out["top"] = out.groupby("day")["likes"].rank(pct=True) > 0.8
    return out


def gap(d: pd.DataFrame, chosen: pd.Series) -> tuple[float, float, pd.Series]:
    """Average gap between chosen and all uptrends by week, its monthly t, and the gap by year."""
    weekly = (d[chosen].groupby("entry")["net"].mean() - d.groupby("entry")["net"].mean()).dropna()
    monthly = weekly.groupby(weekly.index.to_period("M")).mean()
    return weekly.mean(), b.month_t(monthly, 3) or float("nan"), weekly.groupby(weekly.index.year).mean()


def period(d: pd.DataFrame, start: str, end: str) -> pd.DataFrame:
    return d[(d["entry"] >= start) & (d["exit"] <= end)]


def main() -> None:
    d = examples(pd.read_pickle(sys.argv[1]))
    names = [c for c in d.columns if c not in ("day", "symbol", "entry", "exit", "net", "average", "fell10", "edge")]
    print(f"{len(d):,} examples, {d.symbol.nunique()} stocks, {len(names)} clues")
    learn, check = period(d, "2016-01-01", "2018-12-31"), period(d, "2019-01-01", "2020-12-31")
    scores = {}
    for kind in ("linear", "small trees", "larger trees"):
        r = fit(kind, learn, check, names)
        g, t, _ = gap(r, r["top"])
        scores[kind] = t
        print(f"  choosing on 2019-2020: {kind:13} favourites ahead {g:+.2%} (t {t:.2f}), fall AUC {roc_auc_score(r.fell10, r.p_fall):.3f}")
    kind = max(scores, key=scores.get)
    learn, test = period(d, "2016-01-01", "2020-12-31"), period(d, "2021-01-01", "2022-12-31")
    r = fit(kind, learn, test, names)
    print(f"\nChosen: {kind}. Learned from {len(learn):,}, tested on {len(test):,} ({test.entry.min().date()} to {test.entry.max().date()})")
    g, t, years = gap(r, r["top"])
    print(f"Per buy: all uptrends {r.net.mean():+.2%}, favourites {r[r.top].net.mean():+.2%}, average stock {r.average.mean():+.2%}")
    print(f"Lost money: all {(r.net < 0).mean():.0%}, favourites {(r[r.top].net < 0).mean():.0%}")
    print(f"Favourites ahead by {g:+.2%} (t {t:.2f}); " + ", ".join(f"{y} {x:+.2%}" for y, x in years.items()))
    r["band"] = pd.qcut(r["p_fall"], 5, labels=False)
    bands = r.groupby("band").agg(said=("p_fall", "mean"), real=("fell10", "mean"), net=("net", "mean"), n=("net", "size"))
    print(f"10% fall within 20 sessions: AUC {roc_auc_score(r.fell10, r.p_fall):.3f}; vol_60 alone {roc_auc_score(r.fell10, r.vol_60):.3f}\n{bands.round(3).to_string()}")
    calm = r.groupby("day")["p_fall"].rank(pct=True) <= 0.2
    g2, t2, y2 = gap(r, calm)
    print(f"Safest fifth against all uptrends: {g2:+.2%} (t {t2:.2f}); " + ", ".join(f"{y} {x:+.2%}" for y, x in y2.items()))
    marks = [g > 0 and t >= 2, bool((years > 0).all()) and len(years) == 2, bool(((bands.said - bands.real).abs() <= 0.10).all())]
    for text, ok in zip(("1. favourites beat all uptrends, t 2+", "2. ahead in both years", "3. honest chances"), marks):
        print(f"{'PASS' if ok else 'FAIL'}  {text}")
    print("RESULT:", "PASS" if all(marks) else "FAIL")


if __name__ == "__main__":
    main()
