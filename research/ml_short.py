"""Can a model make money holding stocks for only 1, 3 or 5 sessions? An experiment, not part of the app.

Run from this folder:  python research/ml_short.py <backtest price cache .pkl> <1, 3 or 5>

Every evening it scores every liquid Nifty 500 stock on what was known at that close. The 10 best are bought
at the next open and sold at the close that many sessions later. The money is split evenly over the
overlapping days, so it is always invested. Costs are the paper portfolio's: 0.42% for a buy and a sell.
It learns on 2016-2020 and is tested on 2021-2022. The kind of model is chosen inside 2016-2020.

Pass marks, fixed before the first run. A holding time passes only if all three hold on 2021-2022:
  1. After costs, its trades beat simply holding the average liquid stock over the same days, with a monthly t
     of 2.4 or more (not 2, because three holding times are tried).
  2. It is ahead in 2021 and in 2022.
  3. Rs 100 traded this way ends above Rs 100 left in the average stock.
Only a holding time that passes is then tested on 2023-2026, after learning on 2016-2022, by the same marks (mark 2: at
least three of the four years). Those years were already seen by the trend model, so even that is a weaker test.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import backtest as b  # noqa: E402

BUY, SELL, TAX_ONLY = 0.002185, 0.002035, 0.001
FLOOR, PICKS = 1e8, 10


def load(path: str, hold: int) -> tuple[pd.DataFrame, list[str]]:
    prices = pd.read_pickle(path)
    nifty = prices.pop(b.BENCHMARK)
    days = nifty.index
    o, h, lo, c, v = (pd.DataFrame({s: p[k] for s, p in prices.items()}).reindex(days).astype("float64")
                      for k in ("Open", "High", "Low", "Close", "Volume"))
    o = o.where(o > 0)
    change = c.pct_change(fill_method=None)
    f = {f"ret_{n}": c.pct_change(n, fill_method=None) for n in (1, 2, 3, 5, 10, 20, 60, 250)}
    f["day_move"], f["gap"] = c / o - 1, o / c.shift(1) - 1
    f["place_in_day"] = ((c - lo) / (h - lo)).where(h > lo, 0.5)
    f["day_range"] = (h - lo) / c
    f["volume_today"] = v / v.rolling(20).mean()
    f["volume_week"] = v.rolling(5).mean() / v.rolling(60).mean()
    for n in (5, 20, 50, 200):
        f[f"to_{n}"] = c / c.rolling(n).mean() - 1
    f["vol_5"], f["vol_20"], f["vol_60"] = change.rolling(5).std(), change.rolling(20).std(), change.rolling(60).std()
    f["to_high"], f["to_low20"] = c / c.rolling(250).max() - 1, c / lo.rolling(20).min() - 1
    f["traded"] = np.log((c * v).rolling(20).mean().clip(lower=1))
    liquid = (c * v).rolling(20).mean() >= FLOOR
    for name in ("ret_1", "ret_5", "ret_20", "vol_20", "volume_today", "to_high", "traded"):
        f[f"rank_{name}"] = f[name].where(liquid).rank(axis=1, pct=True)
    index = nifty["Close"]
    market = {f"mkt_{n}": index.pct_change(n) for n in (1, 5, 20)}
    market["mkt_vol"] = index.pct_change().rolling(20).std()
    market["breadth"] = (change > 0).sum(axis=1) / change.notna().sum(axis=1)
    entry, leave = o.shift(-1), c.shift(-1 - hold)
    sane = (entry / c - 1).abs() < 0.25  # a wilder open is a data error, or could not have been bought
    gross = (leave / entry - 1).where(sane & liquid)
    d = pd.DataFrame({k: x.to_numpy("float32").ravel() for k, x in f.items()})
    for k, x in market.items():
        d[k] = np.repeat(x.to_numpy("float32"), c.shape[1])
    names = list(d.columns)
    d["gross"] = gross.to_numpy().ravel()
    d["day"] = np.repeat(days.to_numpy(), c.shape[1])
    d["n"] = np.repeat(np.arange(len(days)), c.shape[1])
    d["exit"] = np.repeat(pd.Series(days).shift(-1 - hold).to_numpy(), c.shape[1])
    d["symbol"] = np.tile(c.columns.to_numpy(), len(days))
    d = d[d["gross"].notna()].replace([np.inf, -np.inf], np.nan).dropna().reset_index(drop=True)
    d["average"] = d.groupby("day")["gross"].transform("mean")
    d["edge"] = (d["gross"] - d["average"]).clip(-0.2, 0.2)
    return d, names


def model(kind: str):
    if kind == "linear":
        return make_pipeline(StandardScaler(), Ridge(alpha=1000))
    return HistGradientBoostingRegressor(max_leaf_nodes=8, min_samples_leaf=2000, learning_rate=0.05, max_iter=120,
                                         l2_regularization=10.0, random_state=0)


def period(d: pd.DataFrame, start: str, end: str) -> pd.DataFrame:
    return d[(d["day"] >= start) & (d["exit"] <= end)]


def judge(d: pd.DataFrame, names: list[str], kind: str, learn: tuple[str, str], test: tuple[str, str], hold: int) -> dict:
    a, t = period(d, *learn), period(d, *test)
    fitted = model(kind).fit(a[a["n"] % 3 == 0][names], a[a["n"] % 3 == 0]["edge"])
    t = t.assign(likes=fitted.predict(t[names]))
    best = t[t["likes"].rank(method="first").groupby(t["day"]).rank(ascending=False) <= PICKS]
    daily = pd.DataFrame({"gross": best.groupby("day")["gross"].mean(), "average": t.groupby("day")["gross"].mean()})
    daily["net"] = (1 + daily["gross"]) * (1 - SELL) / (1 + BUY) - 1
    daily["tax_only"] = (1 + daily["gross"]) * (1 - TAX_ONLY) / (1 + TAX_ONLY) - 1

    def ahead(column: str) -> tuple[float, float, pd.Series]:
        x = daily[column] - daily["average"]
        return x.mean(), b.month_t(x.groupby(x.index.to_period("M")).mean(), 1) or float("nan"), x.groupby(x.index.year).mean()

    # Each day's share of the money, 1/(hold+1), is tied up for hold+1 sessions.
    grown = {k: 100 * float((1 + daily[k] / (hold + 1)).prod()) for k in ("gross", "tax_only", "net", "average")}
    return {"daily": daily, "ahead": ahead("net"), "before": ahead("gross"), "tax": ahead("tax_only"), "grown": grown,
            "won": float((best["gross"] > BUY + SELL).mean()), "trades": len(best), "best": best}


def report(r: dict, years_needed: int) -> bool:
    d, (gap, t, years), g = r["daily"], r["ahead"], r["grown"]
    print(f"  a trade: before costs {d.gross.mean():+.2%}, after {d.net.mean():+.2%}; average stock {d.average.mean():+.2%}; "
          f"{r['won']:.0%} of {r['trades']:,} trades made money")
    print(f"  ahead of the average stock: before costs {r['before'][0]:+.3%} (t {r['before'][1]:.2f}), after only the tax "
          f"{r['tax'][0]:+.3%} (t {r['tax'][1]:.2f}), after costs {gap:+.3%} (t {t:.2f})")
    print("  after costs by year: " + ", ".join(f"{y} {x:+.3%}" for y, x in years.items()))
    print(f"  Rs 100 became: before costs {g['gross']:.0f}, only the tax {g['tax_only']:.0f}, after costs {g['net']:.0f}; "
          f"average stock {g['average']:.0f}")
    marks = [gap > 0 and t >= 2.4, int((years > 0).sum()) >= years_needed, g["net"] > g["average"]]
    print("  marks: " + ", ".join("PASS" if m else "FAIL" for m in marks))
    return all(marks)


def main() -> None:
    hold = int(sys.argv[2])
    d, names = load(sys.argv[1], hold)
    print(f"HOLD {hold}: {len(period(d, '2016-01-01', '2022-12-31')):,} examples to 2022, {len(names)} clues")
    tried = {k: judge(d, names, k, ("2016-01-01", "2018-12-31"), ("2019-01-01", "2020-12-31"), hold) for k in ("linear", "trees")}
    for k, r in tried.items():
        print(f"  choosing on 2019-2020: {k:6} ahead before costs {r['before'][0]:+.3%} (t {r['before'][1]:.2f}), after {r['ahead'][0]:+.3%}")
    kind = max(tried, key=lambda k: tried[k]["ahead"][1])
    print(f" 2021-2022, {kind}:")
    passed = report(judge(d, names, kind, ("2016-01-01", "2020-12-31"), ("2021-01-01", "2022-12-31"), hold), 2)
    print(f" RESULT {hold}: {'PASS' if passed else 'FAIL'}")
    if passed:
        print(f" 2023-2026, {kind}:")
        final = report(judge(d, names, kind, ("2016-01-01", "2022-12-31"), ("2023-01-01", "2026-12-31"), hold), 3)
        print(f" FINAL {hold}: {'PASS' if final else 'FAIL'}")


if __name__ == "__main__":
    main()
