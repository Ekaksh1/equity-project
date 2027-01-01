"""Track record of breakouts and main picks: what each one did after you could have acted on it.

A signal is recorded at the first run that found it. Its entry is the open of the first
session after that run, or of the run's own day if it started before the market opened,
so nothing depends on prices you could not have known. Returns are measured from that
open to the close 5, 20 and 60 sessions later, next to the Nifty 50 over the same days.
"""

from datetime import datetime, time
from typing import Any, Optional

import pandas as pd
import yfinance as yf

from src import database
from src.config import get_logger
from src.models import (
    EquityTicker,
    YahooRateLimited,
    call_yahoo,
    completed_bars,
    price_cache_file,
    price_cache_is_current,
)

logger = get_logger(__name__)

HORIZONS = (5, 20, 60)
EXCHANGE_TZ = "Asia/Kolkata"
MARKET_OPENS = time(9, 15)
BENCHMARK = "^NSEI"
MIN_SIGNALS_TO_JUDGE = 20


def _benchmark_prices() -> pd.DataFrame:
    cache = price_cache_file("NIFTY50.NS", 2)
    try:
        if cache.exists() and price_cache_is_current("NIFTY50.NS", cache.stat().st_mtime):
            return completed_bars(pd.read_pickle(cache))
    except Exception as e:
        logger.warning(f"Ignoring unreadable Nifty 50 prices: {e}")
    hist = call_yahoo(lambda: yf.Ticker(BENCHMARK).history(period="2y"), "Nifty 50 prices")
    if hist is not None and not hist.empty:
        hist.to_pickle(cache)
    return completed_bars(hist if hist is not None else pd.DataFrame())


def _stock_prices(symbol: str) -> pd.DataFrame:
    return EquityTicker(symbol, fetch=False).get_historical_data(years_ago=2)


def _days(hist: pd.DataFrame) -> pd.DataFrame:
    """Index prices by plain session date."""
    out = hist.copy()
    out.index = pd.DatetimeIndex(out.index).tz_localize(None).normalize() if out.index.tz is not None \
        else pd.DatetimeIndex(out.index).normalize()
    return out[~out.index.duplicated(keep="last")].sort_index()


def first_tradable_day(signal_date: str, first_seen_at: str) -> pd.Timestamp:
    """The earliest session whose open came after the signal was known."""
    seen = pd.Timestamp(datetime.fromisoformat(first_seen_at).astimezone()).tz_convert(EXCHANGE_TZ)
    day = seen.tz_localize(None).normalize()
    if seen.time() >= MARKET_OPENS:
        day += pd.Timedelta(days=1)  # that day's open had passed
    return max(day, pd.Timestamp(signal_date) + pd.Timedelta(days=1))


def measure(signal: dict[str, Any], prices: pd.DataFrame, nifty: pd.DataFrame) -> dict[str, Any]:
    """Entry and returns for one signal; horizons not reached yet stay None."""
    prices = _days(prices)
    start = first_tradable_day(signal["signal_date"], signal["first_seen_at"])
    after = prices[prices.index >= start]
    values: dict[str, Any] = {c: None for c in database.SIGNAL_RETURN_COLUMNS}
    if after.empty or pd.isna(after["Open"].iloc[0]):
        return values
    entry_day = after.index[0]
    entry = float(after["Open"].iloc[0])
    values["entry_date"] = entry_day.date().isoformat()
    values["entry_price"] = entry
    nifty = _days(nifty) if not nifty.empty else nifty
    for n in HORIZONS:
        if len(after) <= n:
            continue
        exit_day = after.index[n]
        values[f"ret_{n}"] = float(after["Close"].iloc[n]) / entry - 1
        values[f"nifty_{n}"] = _nifty_return(nifty, entry_day, exit_day)
    return values


def _nifty_return(nifty: pd.DataFrame, entry_day: pd.Timestamp, exit_day: pd.Timestamp) -> Optional[float]:
    """Nifty 50 from the entry day's open to the exit day's close. Yahoo skips some days
    for the index, so a missing open uses the previous close, and a missing close the last
    one before the exit day."""
    if nifty.empty:
        return None
    if entry_day in nifty.index and pd.notna(nifty.loc[entry_day, "Open"]):
        start = float(nifty.loc[entry_day, "Open"])
    else:
        before = nifty[nifty.index < entry_day]["Close"].dropna()
        if before.empty:
            return None
        start = float(before.iloc[-1])
    upto = nifty[nifty.index <= exit_day]["Close"].dropna()
    if upto.empty or upto.index[-1] < entry_day:
        return None
    return float(upto.iloc[-1]) / start - 1


def update() -> int:
    """Record new signals from the run history and measure those not finished yet.

    Returns how many signals were measured. Problems with one stock are logged and skipped.
    """
    added = database.record_signals() + database.record_main_picks() + database.record_today_picks()
    if added:
        logger.info(f"Track record: {added} new signals")
    table = database.signals()
    pending = table[table["ret_60"].isna()] if not table.empty else table
    if pending.empty:
        return 0
    try:
        nifty = _benchmark_prices()
    except YahooRateLimited:
        raise
    except Exception as e:
        logger.warning(f"Track record: could not get Nifty 50 prices: {e}")
        nifty = pd.DataFrame()
    measured = 0
    for signal in pending.to_dict("records"):
        try:
            values = measure(signal, _stock_prices(signal["symbol"]), nifty)
        except YahooRateLimited:
            raise
        except Exception as e:
            logger.warning(f"Track record: could not measure {signal['symbol']}: {e}")
            continue
        database.save_signal_returns(signal["symbol"], signal["signal_date"], signal["kind"], values)
        measured += 1
    return measured


def summary(table: pd.DataFrame) -> list[dict[str, Any]]:
    """Per horizon: how many signals are measured, their average return, and against the Nifty 50."""
    rows = []
    for n in HORIZONS:
        done = table.dropna(subset=[f"ret_{n}", f"nifty_{n}"]) if not table.empty else table
        if done.empty:
            rows.append({"horizon": n, "count": 0})
            continue
        excess = done[f"ret_{n}"] - done[f"nifty_{n}"]
        rows.append({
            "horizon": n,
            "count": len(done),
            "average": float(done[f"ret_{n}"].mean()),
            "nifty": float(done[f"nifty_{n}"].mean()),
            "excess": float(excess.mean()),
            "median_excess": float(excess.median()),
            "beat": int((excess > 0).sum()),
        })
    return rows
