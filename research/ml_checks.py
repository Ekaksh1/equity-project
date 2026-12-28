"""Why did the model pass? Checks made after seeing the result, so they can only weaken it.

Run from this folder:  python research/ml_checks.py <backtest price cache .pkl>
"""

import sys

import numpy as np
import pandas as pd
from ml_trend import examples, fit, gap, models, period


def line(label: str, d: pd.DataFrame, chosen: pd.Series) -> None:
    g, t, years = gap(d, chosen)
    print(f"  {label:44} {g:+.2%} (t {t:5.2f})  " + ", ".join(f"{y} {x:+.2%}" for y, x in years.items()))


def top(d: pd.DataFrame, column: str) -> pd.Series:
    return d.groupby("day")[column].rank(pct=True) > 0.8


prices = pd.read_pickle(sys.argv[1])
d = examples(prices)
names = [c for c in d.columns if c not in ("day", "symbol", "entry", "exit", "net", "average", "fell10", "edge")]
learn, test = period(d, "2016-01-01", "2020-12-31"), period(d, "2021-01-01", "2022-12-31")
r = fit("linear", learn, test, names)

print("One simple clue instead of the model (top fifth, 2021-2022):")
line("the model", r, r["top"])
for c in ("vol_60", "ret_60", "ret_120", "ret_250", "to_200", "to_low", "traded"):
    line(c, r, top(r, c))
r["simple"] = r.groupby("day")["vol_60"].rank(pct=True) + r.groupby("day")["ret_250"].rank(pct=True)
line("jumpiness + one-year rise, equal parts", r, top(r, "simple"))

print("The model against equally jumpy stocks:")
r["band"] = r.groupby("day")["vol_60"].transform(lambda x: pd.qcut(x, 5, labels=False, duplicates="drop"))
r["same"] = r["net"] - r.groupby(["day", "band"])["net"].transform("mean")
weekly = r[r["top"]].groupby("entry")["same"].mean()
from src import backtest as b  # noqa: E402

monthly = weekly.groupby(weekly.index.to_period("M")).mean()
print(f"  ahead {weekly.mean():+.2%} (t {b.month_t(monthly, 3):.2f})")

print("Only stocks least helped by using today's list:")
early = learn[learn["entry"] < "2018-01-01"].groupby("symbol")["traded"].median()
size = early.rank(pct=True)
for label, keep in (("traded well enough already in 2016-2017", early.index), ("the busiest half of those", size[size > 0.5].index)):
    part = r[r["symbol"].isin(keep)].copy()
    part["top"] = top(part, "likes")
    line(f"{label} ({part.symbol.nunique()})", part, part["top"])
part = r[~r["symbol"].isin(early.index)].copy()
part["top"] = top(part, "likes")
line(f"stocks that became busy later ({part.symbol.nunique()})", part, part["top"])

best = r[r["top"]].groupby("symbol")["net"].sum().nlargest(5)
print("Biggest single contributors:", ", ".join(best.index))
part = r[~r["symbol"].isin(best.index)].copy()
part["top"] = top(part, "likes")
line("without those five", part, part["top"])
years = {}
for y in (2018, 2019, 2020):
    a, t = period(d, "2016-01-01", f"{y - 1}-12-31"), period(d, f"{y}-01-01", f"{y}-12-31")
    f = fit("linear", a, t, names)
    line(f"learned before {y}, tested on {y}", f, f["top"])
model = models("linear")[0].fit(learn[names], learn["edge"].clip(-0.5, 0.5))
weights = pd.Series(model[-1].coef_, names)
print("Strongest clues:", ", ".join(f"{k} {v * 100:+.2f}" for k, v in weights.reindex(weights.abs().sort_values(ascending=False).index).head(8).items()))
print("Swings of favourites", f"{r[r.top].net.std():.0%}", "against all", f"{r.net.std():.0%}", "worst 5%", np.round([r[r.top].net.quantile(.05), r.net.quantile(.05)], 2))
