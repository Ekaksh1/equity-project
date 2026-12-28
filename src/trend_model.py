"""The trend model: which stocks trending up are likeliest to keep beating the rest.

A weighted sum of 28 clues from past prices. Its weights, in trend_model.json, were learned on
2016-2022 and tested once on 2023-2026 on the ml-trend-test branch, where research/ has the
code and results. They are fixed: learning again would leave no unseen years to test it on.
It says nothing reliable about sudden falls.

It ranks each stock against the others, so it needs most of the Nifty 500, and more history
than the app's one-year prices. It keeps its own price file: batch downloads carry no splits,
which the paper portfolios need in theirs.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

from src import config
from src.config import get_logger
from src.models import (
    PRICE_BATCH_SIZE,
    call_yahoo,
    completed_bars,
    price_cache_is_current,
    yahoo_symbol,
)

logger = get_logger(__name__)

WEIGHTS_FILE = Path(__file__).with_suffix(".json")
VOLUME_FLOOR = 1e8  # rupees a day, as when it learned; the Settings page does not change it
FAVOURITES = 0.2  # the share of rising stocks it likes best, as tested
MIN_STOCKS = 300
MIN_SHARE = 0.8  # of the list; fewer means a download went wrong
RANKED = ("vol_60", "ret_60", "ret_250", "to_high", "traded")


def _plain(hist: pd.DataFrame) -> pd.DataFrame:
    out = hist.copy()
    index = pd.DatetimeIndex(out.index)
    out.index = (index.tz_localize(None) if index.tz is not None else index).normalize()
    out = out[~out.index.duplicated(keep="last")].sort_index()
    return out[(out["Open"] > 0) & out["Close"].notna()]


def load_prices(symbols: list[str]) -> dict[str, pd.DataFrame]:
    """Two years of prices for every stock, saved until the next final close."""
    cache = config.FILE_DIR / "trend_model_prices.pkl"
    try:
        if cache.exists() and price_cache_is_current("NIFTY50.NS", cache.stat().st_mtime):
            saved = pd.read_pickle(cache)
            if set(saved["symbols"]) == set(symbols):
                return saved["prices"]
    except Exception as e:
        logger.warning(f"Ignoring unreadable trend model prices: {e}")
    prices: dict[str, pd.DataFrame] = {}
    for start in range(0, len(symbols), PRICE_BATCH_SIZE):
        names = {yahoo_symbol(s): s for s in symbols[start:start + PRICE_BATCH_SIZE]}
        data = call_yahoo(lambda: yf.download(
            list(names), period="2y", group_by="ticker", auto_adjust=True, threads=True, progress=False,  # noqa: B023 - called at once, inside this loop pass
        ), f"prices for the trend model, {len(names)} stocks")
        if data is None or data.empty:
            continue
        for name, symbol in names.items():
            if name not in data.columns.get_level_values(0):
                continue
            hist = data[name].dropna(how="all")
            if not hist.empty:
                if hist.index.tz is None:
                    hist = hist.tz_localize("Asia/Kolkata")
                prices[symbol] = _plain(completed_bars(hist))
    if len(prices) >= MIN_SHARE * len(symbols):
        try:
            pd.to_pickle({"symbols": list(symbols), "prices": prices}, cache)
        except OSError as e:
            logger.warning(f"Could not save the trend model's prices: {e}")
    return prices


def _stock_clues(hist: pd.DataFrame) -> dict[str, float]:
    """One stock's clues at its last close."""
    c, v = hist["Close"], hist["Volume"]
    last, change = c.iloc[-1], c.pct_change()

    def average(n: int, back: int = 0) -> float:
        return c.iloc[len(c) - n - back:len(c) - back].mean()

    m50, m200 = average(50), average(200)
    vol_20, vol_60 = change.iloc[-20:].std(), change.iloc[-60:].std()
    clues = {f"ret_{n}": last / c.iloc[-1 - n] - 1 for n in (5, 20, 60, 120, 250)}
    clues.update(
        to_20=last / average(20) - 1, to_50=last / m50 - 1, to_200=last / m200 - 1, cross=m50 / m200 - 1,
        slope_50=m50 / average(50, back=20) - 1,
        to_high=last / c.iloc[-250:].max() - 1, to_low=last / c.iloc[-250:].min() - 1,
        vol_20=vol_20, vol_60=vol_60, vol_ratio=vol_20 / vol_60 if vol_60 else np.nan, worst_day=change.iloc[-20:].min(),
        volume_ratio=v.iloc[-20:].mean() / v.iloc[-120:].mean() if v.iloc[-120:].mean() else np.nan,
        traded=np.log(max((c * v).iloc[-20:].mean(), 1.0)),
    )
    return clues


def _is_rising(hist: pd.DataFrame) -> bool:
    c = hist["Close"]
    m20, m50, m200 = (c.iloc[-n:].mean() for n in (20, 50, 200))
    return bool(m20 > m50 and c.iloc[-1] > m50 and c.iloc[-1] > m200)


def scores(prices: dict[str, pd.DataFrame], nifty: pd.DataFrame) -> pd.DataFrame:
    """Every liquid stock trending up at the Nifty's last close, with its clues and ``likes``, best first."""
    close = _plain(nifty)["Close"]
    day = close.index[-1]
    today = {s: h[h.index <= day] for s, h in prices.items()}
    today = {s: h for s, h in today.items() if len(h) and h.index[-1] == day}
    above = [len(h) >= 50 and h["Close"].iloc[-1] > h["Close"].iloc[-50:].mean() for h in today.values()]
    market = {"mkt_20": close.iloc[-1] / close.iloc[-21] - 1, "mkt_60": close.iloc[-1] / close.iloc[-61] - 1,
              "mkt_200avg": close.iloc[-1] / close.iloc[-200:].mean() - 1,
              "mkt_vol": close.pct_change().iloc[-20:].std(), "breadth": float(np.mean(above)) if above else np.nan}
    rows = [{"symbol": s, **_stock_clues(h), **market} for s, h in today.items()
            if len(h) > 250 and _is_rising(h) and (h["Close"] * h["Volume"]).iloc[-20:].mean() >= VOLUME_FLOOR]
    if not rows:
        return pd.DataFrame()
    table = pd.DataFrame(rows).replace([np.inf, -np.inf], np.nan).dropna().reset_index(drop=True)
    for name in RANKED:
        table[f"rank_{name}"] = table[name].rank(pct=True)
    model = json.loads(WEIGHTS_FILE.read_text(encoding="utf-8"))
    table["likes"] = model["intercept"] + sum(
        (table[name] - clue["mean"]) / clue["scale"] * clue["weight"] for name, clue in model["clues"].items())
    return table.sort_values(["likes", "symbol"], ascending=[False, True]).reset_index(drop=True)


def favourites(symbols: list[str], nifty: pd.DataFrame) -> list[str]:
    """The fifth of rising stocks the model likes best, best first. Empty when it cannot judge fairly."""
    if len(symbols) < MIN_STOCKS:
        logger.warning(f"Trend model: needs a list of {MIN_STOCKS} stocks or more, such as the Nifty 500; this one has {len(symbols)}")
        return []
    if nifty.empty or len(nifty) < 200:
        logger.warning("Trend model: too few Nifty 50 prices")
        return []
    prices = load_prices(symbols)
    if len(prices) < max(MIN_STOCKS, MIN_SHARE * len(symbols)):
        logger.warning(f"Trend model: only {len(prices)} of {len(symbols)} stocks have prices, too few to rank")
        return []
    table = scores(prices, nifty)
    if table.empty:
        return []
    return table[table["likes"].rank(pct=True) > 1 - FAVOURITES]["symbol"].tolist()
