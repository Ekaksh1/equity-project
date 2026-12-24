"""An honest backtest of the Classic Breakout rule on past prices.

Rules that keep it honest:
- The scan and the backtest share one rule (``pipeline.breakout_flags``); each day sees only
  that day and earlier.
- A signal at a day's close is bought at the next day's open and sold at the close
  ``hold`` sessions later, with a cost on each side. A stock already held is not bought again.
- Every trade is set against the Nifty 50 over the same days, and the report gives Nifty 50
  buy-and-hold over the whole period.
- 2016-2022 is for development. 2023 onwards is kept aside; each use of it is counted and
  shown, because a second look is no longer a fair test.
- Every run is logged, so the report says how many variations were tried.

What it cannot do: the F-Score filter is left out, because Yahoo has only 4-5 years of
statements and no publication dates. And the stocks are today's index members, so companies
that fell out of the index or were delisted are missing, which flatters the results.
"""

import hashlib
import json
import math
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import numpy as np
import pandas as pd
import yfinance as yf

from src import settings, stock_lists
from src.config import DATA_DIR, FILE_DIR, get_current_csv_file, get_logger
from src.models import PRICE_BATCH_SIZE, call_yahoo
from src.pipeline import breakout_flags
from src.track import BENCHMARK, _nifty_return

logger = get_logger(__name__)

PERIODS = {
    "development": ("2016-01-01", "2022-12-31"),
    "holdout": ("2023-01-01", None),  # to the latest final day
}
PRICES_FROM = "2015-06-01"  # the rule needs 60 sessions of history before the first signal
DEFAULT_LIST = "nifty100"


@dataclass(frozen=True)
class Settings:
    hold: int = 20  # sessions from the entry open to the exit close
    cost: float = 0.001  # per side, as a fraction of the price (0.10%)
    lower_window: int = field(default_factory=lambda: settings.current().fast_window)
    upper_window: int = field(default_factory=lambda: settings.current().slow_window)


def _folder() -> Path:
    path = DATA_DIR / "backtests"
    path.mkdir(parents=True, exist_ok=True)
    return path


# ---------------------------------------------------------------- prices

def _plain_dates(frame: pd.DataFrame) -> pd.DataFrame:
    frame = frame.dropna(how="all").copy()
    index = pd.DatetimeIndex(frame.index)
    frame.index = (index.tz_localize(None) if index.tz is not None else index).normalize()
    return frame[~frame.index.duplicated(keep="last")].sort_index()


def _download(symbols: list[str]) -> dict[str, pd.DataFrame]:
    prices: dict[str, pd.DataFrame] = {}
    for start in range(0, len(symbols), PRICE_BATCH_SIZE):
        batch = symbols[start:start + PRICE_BATCH_SIZE]
        data = call_yahoo(lambda: yf.download(
            batch, start=PRICES_FROM, group_by="ticker", auto_adjust=True, threads=True, progress=False,  # noqa: B023 - called at once, inside this loop pass
        ), f"past prices for {len(batch)} symbols")
        if data is None or data.empty:
            continue
        for symbol in batch:
            if isinstance(data.columns, pd.MultiIndex):
                if symbol not in data.columns.get_level_values(0):
                    continue
                frame = data[symbol]
            else:
                frame = data
            frame = _plain_dates(frame)
            if not frame.empty and {"Open", "Close", "Volume"} <= set(frame.columns):
                prices[symbol] = frame
    return prices


def load_prices(symbols: list[str]) -> dict[str, pd.DataFrame]:
    """Daily prices since PRICES_FROM, saved for a day so reruns do not download again."""
    key = hashlib.sha1(",".join(sorted(symbols)).encode()).hexdigest()[:12]
    cache = FILE_DIR / "backtest_cache" / f"prices_{key}_{datetime.now():%Y%m%d}.pkl"
    if cache.exists():
        try:
            return pd.read_pickle(cache)
        except Exception as e:
            logger.warning(f"Ignoring unreadable backtest prices: {e}")
    prices = _download(symbols)
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        for old in cache.parent.glob(f"prices_{key}_*.pkl"):
            old.unlink(missing_ok=True)
        pd.to_pickle(prices, cache)
    except OSError as e:
        logger.warning(f"Could not save backtest prices: {e}")
    return prices


def universe(list_key: Optional[str] = None) -> tuple[str, list[str]]:
    """The stocks to test: a named Nifty list, else the chosen list, else the Nifty 100."""
    if list_key is None:
        current = stock_lists.describe(get_current_csv_file())
        if current is not None:
            frame = pd.read_csv(current.path)
            frame.columns = [str(c).strip().upper() for c in frame.columns]
            return current.title, sorted(set(frame["SYMBOL"].dropna().astype(str)))
        list_key = DEFAULT_LIST
    info = stock_lists.saved(list_key) or stock_lists.download(list_key)
    return info.title, sorted(set(pd.read_csv(info.path)["SYMBOL"].dropna().astype(str)))


# ---------------------------------------------------------------- trades

def stock_trades(symbol: str, hist: pd.DataFrame, nifty: pd.DataFrame, start: pd.Timestamp,
                 end: pd.Timestamp, settings: Settings) -> list[dict[str, Any]]:
    """Every trade the rule makes in one stock whose entry and exit both fall in the period."""
    flags = breakout_flags(hist, settings.lower_window, settings.upper_window).to_numpy()
    opens, closes, days = hist["Open"].to_numpy(), hist["Close"].to_numpy(), hist.index
    trades, free_from = [], 0
    for t in np.flatnonzero(flags):
        if t < free_from:
            continue  # still holding the last trade
        entry_i, exit_i = t + 1, t + 1 + settings.hold
        if exit_i >= len(hist):
            break
        if days[entry_i] < start or days[exit_i] > end:
            continue
        entry, exit_ = float(opens[entry_i]), float(closes[exit_i])
        if not (math.isfinite(entry) and math.isfinite(exit_)) or entry <= 0:
            continue
        net = exit_ * (1 - settings.cost) / (entry * (1 + settings.cost)) - 1
        nifty_return = _nifty_return(nifty, days[entry_i], days[exit_i])
        trades.append({
            "symbol": symbol, "signal": days[t].date().isoformat(), "entry": days[entry_i].date().isoformat(),
            "exit": days[exit_i].date().isoformat(), "entry_price": entry, "exit_price": exit_,
            "gross": exit_ / entry - 1, "net": net, "nifty": nifty_return,
            "excess": None if nifty_return is None else net - nifty_return,
        })
        free_from = exit_i  # a signal on the exit day can buy the next morning
    return trades


def summarise(trades: pd.DataFrame) -> dict[str, Any]:
    if trades.empty:
        return {"trades": 0}
    excess = trades["excess"].dropna()
    # Trades in the same weeks move together, so testing them one by one overstates the
    # evidence. Average each entry month first and test the months instead.
    months = trades.dropna(subset=["excess"]).groupby(pd.to_datetime(trades["entry"]).dt.to_period("M"))["excess"].mean()
    t_stat = None
    if len(months) > 2 and months.std(ddof=1) > 0:
        t_stat = float(months.mean() / (months.std(ddof=1) / math.sqrt(len(months))))
    return {
        "trades": int(len(trades)),
        "stocks": int(trades["symbol"].nunique()),
        "average_net": float(trades["net"].mean()),
        "median_net": float(trades["net"].median()),
        "won": float((trades["net"] > 0).mean()),
        "average_nifty": float(trades["nifty"].dropna().mean()) if trades["nifty"].notna().any() else None,
        "average_excess": float(excess.mean()) if len(excess) else None,
        "median_excess": float(excess.median()) if len(excess) else None,
        "beat_nifty": float((excess > 0).mean()) if len(excess) else None,
        "t_stat": t_stat,
        "months": int(len(months)),
        "months_beat_nifty": float((months > 0).mean()) if len(months) else None,
        "best": float(trades["net"].max()),
        "worst": float(trades["net"].min()),
    }


def buy_and_hold(nifty: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp) -> Optional[dict[str, float]]:
    span = nifty[(nifty.index >= start) & (nifty.index <= end)]["Close"].dropna()
    if len(span) < 2:
        return None
    total = float(span.iloc[-1] / span.iloc[0] - 1)
    years = (span.index[-1] - span.index[0]).days / 365.25
    return {"total": total, "per_year": (1 + total) ** (1 / years) - 1 if years > 0 else total,
            "from": span.index[0].date().isoformat(), "to": span.index[-1].date().isoformat()}


# ---------------------------------------------------------------- runs and the log

def _log_file() -> Path:
    return _folder() / "log.json"


def read_log() -> list[dict[str, Any]]:
    try:
        return json.loads(_log_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _variation(entry: dict[str, Any]) -> str:
    return json.dumps({"settings": entry["settings"], "universe": entry["universe"]}, sort_keys=True)


def run(period: str = "development", settings: Settings = Settings(), list_key: Optional[str] = None,
        prices: Optional[dict[str, pd.DataFrame]] = None) -> dict[str, Any]:
    """Run the backtest on one period, log it, and save the report."""
    if period not in PERIODS:
        raise ValueError(f"Unknown period: {period}")
    title, symbols = universe(list_key)
    if prices is None:
        prices = load_prices(symbols + [BENCHMARK])
    nifty = prices.get(BENCHMARK, pd.DataFrame())
    if nifty.empty:
        raise ConnectionError("Could not download Nifty 50 prices for the comparison")
    start = pd.Timestamp(PERIODS[period][0])
    end = pd.Timestamp(PERIODS[period][1]) if PERIODS[period][1] else nifty.index.max()

    rows, missing = [], []
    for symbol in symbols:
        hist = prices.get(symbol)
        if hist is None or hist.empty:
            missing.append(symbol)
            continue
        rows += stock_trades(symbol, hist, nifty, start, end, settings)
    trades = pd.DataFrame(rows)
    by_year = []
    if not trades.empty:
        trades["year"] = pd.to_datetime(trades["entry"]).dt.year
        for year, group in trades.groupby("year"):
            by_year.append({"year": int(year), **summarise(group)})
    late_start = [s for s, h in prices.items() if s != BENCHMARK and h.index.min() > start + pd.Timedelta(days=30)]

    log = read_log()
    entry = {"at": datetime.now().isoformat(timespec="seconds"), "period": period,
             "settings": asdict(settings), "universe": title}
    earlier_holdout = sum(1 for e in log if e["period"] == "holdout")
    log.append(entry)
    _log_file().write_text(json.dumps(log, indent=2), encoding="utf-8")
    variations = len({_variation(e) for e in log})

    report = {
        **entry,
        "from": start.date().isoformat(), "to": end.date().isoformat(),
        "stocks_tested": len(symbols) - len(missing), "stocks_missing": missing,
        "stocks_listed_later": sorted(late_start),
        "summary": summarise(trades), "by_year": by_year,
        "buy_and_hold": buy_and_hold(nifty, start, end),
        "variations_tried": variations,
        "holdout_uses_before": earlier_holdout if period == "holdout" else None,
        "trades": trades.drop(columns=["year"], errors="ignore").to_dict("records"),
    }
    (_folder() / f"latest_{period}.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    logger.info(f"Backtest ({period}): {report['summary'].get('trades', 0)} trades")
    return report


def latest(period: str) -> Optional[dict[str, Any]]:
    try:
        return json.loads((_folder() / f"latest_{period}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def pct(value: Optional[float], sign: bool = True) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "n/a"
    return f"{value * 100:+.2f}%" if sign else f"{value * 100:.0f}%"


def headline(report: dict[str, Any]) -> str:
    """A few words for the report's heading; verdict() is the sentence under it."""
    s = report["summary"]
    if not s.get("trades"):
        return "No trades in this period"
    if s.get("average_excess") is None:
        return "No Nifty 50 prices to compare with"
    t = s.get("t_stat")
    side = "Ahead of the Nifty 50" if s["average_excess"] > 0 else "Behind the Nifty 50"
    return f"{side}, but it may be luck" if t is None or abs(t) < 2 else side


def verdict(report: dict[str, Any]) -> str:
    """One plain sentence on what the numbers say, good or bad."""
    s = report["summary"]
    if not s.get("trades"):
        return "The rule made no trades in this period."
    if s.get("average_excess") is None:
        return "No Nifty 50 prices to compare with."
    t = s.get("t_stat")
    direction = "beat" if s["average_excess"] > 0 else "trailed"
    strength = ("but the gap is small next to how much months vary, so it may be luck"
                if t is None or abs(t) < 2 else "and the gap is large next to how much months vary")
    gap = pct(abs(s["average_excess"])).lstrip("+")
    return f"After costs, the average trade {direction} the Nifty 50 over the same days by {gap}, {strength}."


def report_text(report: dict[str, Any]) -> str:
    """The report as plain text, for the command line."""
    s, hold = report["summary"], report["buy_and_hold"]
    lines = [
        f"Backtest of the Classic Breakout rule, {report['period']} period {report['from']} to {report['to']}",
        f"Stocks: {report['universe']} ({report['stocks_tested']} with prices); "
        f"hold {report['settings']['hold']} sessions; cost {report['settings']['cost'] * 100:.2f}% per side",
        "",
        verdict(report),
    ]
    if s.get("trades"):
        lines += [
            f"Trades {s['trades']} in {s['stocks']} stocks; won {pct(s['won'], sign=False)}",
            f"Average trade after costs {pct(s['average_net'])} (median {pct(s['median_net'])}); "
            f"Nifty 50 same days {pct(s['average_nifty'])}",
            f"Average gap to Nifty 50 {pct(s['average_excess'])}; beat it {pct(s['beat_nifty'], sign=False)} of the time"
            + (f"; by month t = {s['t_stat']:.2f} over {s['months']} months "
               f"({pct(s['months_beat_nifty'], sign=False)} of months ahead)" if s.get("t_stat") is not None else ""),
        ]
    if hold:
        lines.append(f"Nifty 50 buy-and-hold {hold['from']} to {hold['to']}: {pct(hold['total'])} "
                     f"({pct(hold['per_year'])} a year)")
    if report["by_year"]:
        lines += ["", "Year  Trades  Average  vs Nifty"]
        lines += [f"{y['year']}  {y['trades']:>6}  {pct(y.get('average_net')):>7}  {pct(y.get('average_excess')):>8}"
                  for y in report["by_year"]]
    lines += ["", *caveats(report)]
    return "\n".join(lines)


def caveats(report: dict[str, Any]) -> list[str]:
    notes = [
        f"Variations tried so far: {report['variations_tried']}. The more you try, the more likely the best one is luck.",
        "Stocks are today's index members, so companies that fell out or were delisted are missing; "
        "this flatters the results.",
        "No F-Score filter: Yahoo has too few years of statements, and no publication dates.",
    ]
    if report["stocks_listed_later"]:
        notes.append(f"{len(report['stocks_listed_later'])} stocks have prices only from partway through.")
    if report.get("holdout_uses_before"):
        notes.insert(0, f"The kept-aside period had already been used {report['holdout_uses_before']} time(s), "
                        "so this is no longer a fair test.")
    return notes
