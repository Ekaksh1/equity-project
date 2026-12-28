"""Low price swings: each month, hold the calmest fifth of the list for one month.

Indian studies (Joshipura & Joshipura 2020; NSE 2012) found calm stocks did at least as well as
wild ones, with smaller falls. It is a ranking, not an event, so it is tested as a monthly
basket rather than with the event signals' fixed hold:

- At each month's last session, rank the stocks that are not thin by the spread of their daily
  returns over the past year (at least MIN_DAYS of them), using only prices up to that day.
- Buy the calmest FRACTION at the next session's open and sell at that month's last close,
  with the cost on both sides every month, as if the whole basket were replaced.
- Each stock-month is one trade, set against the average stock and the Nifty 50 like the event
  signals, so the same pass mark applies.
"""

import math
from typing import Any, Optional

import numpy as np
import pandas as pd

from src import backtest
from src.track import _nifty_return

KEY = "low_volatility"
TITLE = "Low price swings"
WINDOW = 252  # sessions of daily returns, about a year
MIN_DAYS = 200
FRACTION = 0.2


def _calendar(prices: dict[str, pd.DataFrame]) -> pd.DatetimeIndex:
    days = pd.DatetimeIndex([])
    for hist in prices.values():
        days = days.union(hist.index)
    return days.sort_values()


def _month_ends(days: pd.DatetimeIndex) -> pd.DatetimeIndex:
    if days.empty:
        return days
    frame = pd.Series(days, index=days)
    return pd.DatetimeIndex(frame.groupby(days.to_period("M")).max().to_numpy())


def calm_baskets(prices: dict[str, pd.DataFrame], volume_floor: float) -> dict[pd.Timestamp, list[str]]:
    """For each month's last session, the calmest stocks as known that evening."""
    swings, liquid = {}, {}
    for symbol, hist in prices.items():
        returns = hist["Close"].where(hist["Close"] > 0).pct_change(fill_method=None)
        swings[symbol] = returns.rolling(WINDOW, min_periods=MIN_DAYS).std()
        liquid[symbol] = backtest.liquid_flags(hist, volume_floor)
    baskets = {}
    for day in _month_ends(_calendar(prices)):
        ranked = {s: float(sw.loc[day]) for s, sw in swings.items()
                  if day in sw.index and pd.notna(sw.loc[day]) and bool(liquid[s].loc[day])}
        if not ranked:
            continue
        size = max(1, round(len(ranked) * FRACTION))
        baskets[day] = sorted(ranked, key=lambda s: (ranked[s], s))[:size]
    return baskets


def basket_trades(prices: dict[str, pd.DataFrame], nifty: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp,
                  settings: "backtest.Settings", average: Optional["backtest.AverageStock"] = None,
                  baskets: Optional[dict[pd.Timestamp, list[str]]] = None) -> list[dict[str, Any]]:
    """One trade per stock per month held, with entry and exit both inside the period.

    ``baskets`` (month end -> stocks) replaces the calmest fifth, for other monthly baskets.
    """
    days = _calendar(prices)
    month_ends = set(_month_ends(days))
    rows = []
    if baskets is None:
        baskets = calm_baskets(prices, settings.volume_floor)
    for ranked, basket in baskets.items():
        later = days[days > ranked]
        if later.empty:
            continue
        entry_day = later[0]
        exit_day = later[later.to_period("M") == entry_day.to_period("M")][-1]
        if entry_day < start or exit_day > end or exit_day not in month_ends:
            continue
        nifty_return = _nifty_return(nifty, entry_day, exit_day)
        average_return = average.between(entry_day, exit_day) if average else None
        for symbol in basket:
            hist = prices[symbol]
            if entry_day not in hist.index or exit_day not in hist.index:
                continue
            entry, exit_ = float(hist.loc[entry_day, "Open"]), float(hist.loc[exit_day, "Close"])
            if not (math.isfinite(entry) and math.isfinite(exit_)) or entry <= 0:
                continue
            net = exit_ * (1 - settings.cost) / (entry * (1 + settings.cost)) - 1
            rows.append({
                "symbol": symbol, "signal": ranked.date().isoformat(), "entry": entry_day.date().isoformat(),
                "exit": exit_day.date().isoformat(), "entry_price": entry, "exit_price": exit_,
                "gross": exit_ / entry - 1, "net": net, "nifty": nifty_return,
                "excess": None if nifty_return is None else net - nifty_return,
                "average_stock": average_return,
                "edge": None if average_return is None else net - average_return,
            })
    return rows


def _worst_fall(months: pd.Series) -> Optional[float]:
    if months.empty:
        return None
    value = np.cumprod(1 + months.to_numpy())
    peak = np.maximum.accumulate(np.concatenate([[1.0], value]))[1:]
    return float(min(0.0, (value / peak - 1).min()))


def _swing(months: pd.Series) -> Optional[float]:
    return float(months.std(ddof=1) * math.sqrt(12)) if len(months) > 1 else None


def basket_stats(trades: pd.DataFrame) -> dict[str, Optional[float]]:
    """How much the basket and the average stock swung a year, and their worst fall from a peak."""
    if trades.empty:
        return {}
    by_month = trades.groupby(pd.to_datetime(trades["entry"]).dt.to_period("M"))
    basket = by_month["net"].mean().astype(float)
    average = by_month["average_stock"].mean().dropna().astype(float)
    return {"basket_swing": _swing(basket), "basket_worst_fall": _worst_fall(basket),
            "average_swing": _swing(average), "average_worst_fall": _worst_fall(average)}


def test(prices: dict[str, pd.DataFrame], nifty: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp,
         settings: "backtest.Settings", average: "backtest.AverageStock") -> dict[str, Any]:
    """The basket as one more row of the backtest's comparison."""
    rows = basket_trades(prices, nifty, start, end, settings, average)
    trades = pd.DataFrame(rows)
    hold = 21  # about a month, so neighbouring months are not treated as overlapping
    by_year = []
    if not trades.empty:
        for year, group in trades.groupby(pd.to_datetime(trades["entry"]).dt.year):
            by_year.append({"year": int(year), **backtest.summarise(group, hold)})
    summary = {**backtest.summarise(trades, hold), **basket_stats(trades)}
    return {"key": KEY, "title": TITLE, "summary": summary, "by_year": by_year, "trades": rows}
