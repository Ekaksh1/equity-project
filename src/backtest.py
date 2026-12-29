"""An honest backtest of price signals on past prices: the breakout, moving close to the
52-week high, that same move on high volume, and a monthly basket of the calmest stocks
(``src.lowvol``, which follows its own monthly rules), and a monthly basket of stocks whose
promoters pledged 25% or more (``src.pledge_test``, once its filings are downloaded).

Rules that keep it honest:
- The app and the backtest share their rules (``pipeline.breakout_flags``, ``high52.near_flags``);
  each day sees only that day and earlier. Thin stocks are skipped by their volume at the time.
- A signal at a day's close is bought at the next day's open and sold at the close
  ``hold`` sessions later, with a cost on each side. A stock already held is not bought again.
- Every trade is set against the Nifty 50 and the average stock on the same list over the same
  days. The average stock is the fairer test: it shares the missing-companies flattery below.
- A signal holds up only if it beats the average stock after costs with t of 2 or more.
- 2016-2022 is for development. 2023 onwards is kept aside; each use of it is counted and
  shown, because a second look is no longer a fair test.
- Every run is logged, so the report says how many variations were tried.

What it cannot do: the main pick and any F-Score filter are left out, because Yahoo's statements
allow only about 18 months of past scores, with no publication dates. And the stocks are today's index members, so companies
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

from src import high52, settings, stock_lists
from src.config import DATA_DIR, FILE_DIR, get_current_csv_file, get_logger
from src.models import PRICE_BATCH_SIZE, call_yahoo
from src.pipeline import breakout_flags
from src.track import BENCHMARK, _nifty_return
from src.utils import yahoo_symbol

logger = get_logger(__name__)

PERIODS = {
    "development": ("2016-01-01", "2022-12-31"),
    "holdout": ("2023-01-01", None),  # to the latest final day
}
PRICES_FROM = "2014-12-01"  # a 52-week high needs a year of history before the first signal
DEFAULT_LIST = "nifty500"
SIGNALS = {
    "breakout": "Breakout",
    "near_high": "Near 52-week high",
    "near_high_volume": "Near 52-week high, on high volume",
}
PASS_T = 2.0


@dataclass(frozen=True)
class Settings:
    hold: int = 20  # sessions from the entry open to the exit close
    cost: float = 0.001  # per side, as a fraction of the price (0.10%)
    lower_window: int = field(default_factory=lambda: settings.current().fast_window)
    upper_window: int = field(default_factory=lambda: settings.current().slow_window)
    volume_floor: float = field(default_factory=lambda: settings.current().volume_floor)  # rupees a day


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
        names = {yahoo_symbol(s): s for s in batch}
        data = call_yahoo(lambda: yf.download(
            list(names), start=PRICES_FROM, group_by="ticker", auto_adjust=True, threads=True, progress=False,  # noqa: B023 - called at once, inside this loop pass
        ), f"past prices for {len(batch)} symbols")
        if data is None or data.empty:
            continue
        for name, symbol in names.items():
            if isinstance(data.columns, pd.MultiIndex):
                if name not in data.columns.get_level_values(0):
                    continue
                frame = data[name]
            else:
                frame = data
            frame = _plain_dates(frame)
            if not frame.empty and {"Open", "Close", "Volume"} <= set(frame.columns):
                prices[symbol] = frame
    return prices


def load_prices(symbols: list[str]) -> dict[str, pd.DataFrame]:
    """Daily prices since PRICES_FROM, saved for a day so reruns do not download again."""
    key = hashlib.sha1(",".join([PRICES_FROM, *sorted(symbols)]).encode()).hexdigest()[:12]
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
    """The stocks to test: a named Nifty list, else the chosen list, else the Nifty 500."""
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

def liquid_flags(hist: pd.DataFrame, floor: float) -> pd.Series:
    """For every day, whether the last 20 sessions' average traded value reaches the floor."""
    if floor <= 0:
        return pd.Series(True, index=hist.index)
    return (hist["Close"] * hist["Volume"]).rolling(20, min_periods=1).mean() >= floor


def signal_flags(signal: str, hist: pd.DataFrame, settings: Settings) -> pd.Series:
    """For every day, whether the signal fires at that day's close."""
    if signal == "breakout":
        return breakout_flags(hist, settings.lower_window, settings.upper_window)
    near = high52.near_flags(hist)
    # Only the day it moves close, and only if the day before could be judged.
    flags = near & ~near.shift(1, fill_value=False) & high52.year_known(hist).shift(1, fill_value=False)
    if signal == "near_high_volume":
        flags &= hist["Volume"] > hist["Volume"].rolling(20).mean()
    return flags


class AverageStock:
    """What the average stock on the list did between two days, thin ones left out."""

    def __init__(self, prices: dict[str, pd.DataFrame], volume_floor: float):
        opens = pd.DataFrame({s: h["Open"] for s, h in prices.items()}).sort_index()
        self._opens = opens.where(opens > 0)
        self._closes = pd.DataFrame({s: h["Close"] for s, h in prices.items()}).sort_index().ffill(limit=5)
        liquid = pd.DataFrame({s: liquid_flags(h, volume_floor).astype(float) for s, h in prices.items()}).sort_index()
        self._liquid = liquid.ffill(limit=5).shift(1) == 1  # as known the evening before buying
        self._saved: dict[tuple[pd.Timestamp, pd.Timestamp], Optional[float]] = {}

    def between(self, entry_day: pd.Timestamp, exit_day: pd.Timestamp) -> Optional[float]:
        """From the entry day's open to the exit day's close, before costs."""
        key = (entry_day, exit_day)
        if key not in self._saved:
            returns = (self._closes.loc[exit_day] / self._opens.loc[entry_day] - 1)[self._liquid.loc[entry_day]].dropna()
            self._saved[key] = float(returns.mean()) if len(returns) else None
        return self._saved[key]


def stock_trades(symbol: str, hist: pd.DataFrame, nifty: pd.DataFrame, start: pd.Timestamp,
                 end: pd.Timestamp, settings: Settings, signal: str = "breakout",
                 average: Optional[AverageStock] = None) -> list[dict[str, Any]]:
    """Every trade the signal makes in one stock whose entry and exit both fall in the period."""
    flags = (signal_flags(signal, hist, settings) & liquid_flags(hist, settings.volume_floor)).to_numpy()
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
        average_return = average.between(days[entry_i], days[exit_i]) if average else None
        trades.append({
            "symbol": symbol, "signal": days[t].date().isoformat(), "entry": days[entry_i].date().isoformat(),
            "exit": days[exit_i].date().isoformat(), "entry_price": entry, "exit_price": exit_,
            "gross": exit_ / entry - 1, "net": net, "nifty": nifty_return,
            "excess": None if nifty_return is None else net - nifty_return,
            "average_stock": average_return,
            "edge": None if average_return is None else net - average_return,
        })
        free_from = exit_i  # a signal on the exit day can buy the next morning
    return trades


def month_t(months: pd.Series, overlap: int) -> Optional[float]:
    """How many standard errors the average month is from zero.

    Trades held into later months make neighbouring months alike, which a plain t-value ignores.
    So the error also counts how months move with the ``overlap`` months after them
    (Newey-West), and is never smaller than the plain one.
    """
    n = len(months)
    if n <= 2 or months.std(ddof=1) <= 0:
        return None
    gaps = (months - months.mean()).to_numpy()
    plain = variance = float(gaps @ gaps) / (n - 1)
    for lag in range(1, min(overlap, n - 1) + 1):
        variance += 2 * (1 - lag / (overlap + 1)) * float(gaps[lag:] @ gaps[:-lag]) / (n - 1)
    return float(months.mean() / math.sqrt(max(plain, variance) / n))


def _by_month(trades: pd.DataFrame, column: str) -> pd.Series:
    # Trades in the same weeks move together, so testing them one by one overstates the
    # evidence. Average each entry month first and test the months instead.
    known = trades.dropna(subset=[column])
    return known.groupby(pd.to_datetime(known["entry"]).dt.to_period("M"))[column].mean().astype(float)


def summarise(trades: pd.DataFrame, hold: int = 20) -> dict[str, Any]:
    if trades.empty:
        return {"trades": 0}
    excess = trades["excess"].dropna()
    overlap = math.ceil(hold / 21)
    months = _by_month(trades, "excess")
    edge, edge_months = pd.Series(dtype=float), pd.Series(dtype=float)
    if "edge" in trades.columns:
        edge, edge_months = trades["edge"].dropna().astype(float), _by_month(trades, "edge")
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
        "t_stat": month_t(months, overlap),
        "average_stock": float(trades["average_stock"].dropna().mean()) if len(edge) else None,
        "average_edge": float(edge.mean()) if len(edge) else None,
        "median_edge": float(edge.median()) if len(edge) else None,
        "t_edge": month_t(edge_months, overlap),
        "months_beat_average": float((edge_months > 0).mean()) if len(edge_months) else None,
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


def _variations(entry: dict[str, Any]) -> set[str]:
    """One per signal tried. Runs from before signals were compared tried the breakout only."""
    return {json.dumps({"signal": s, "settings": entry["settings"], "universe": entry["universe"]}, sort_keys=True)
            for s in entry.get("signals_tried", ["breakout"])}


def _test_signal(key: str, prices: dict[str, pd.DataFrame], nifty: pd.DataFrame, average: AverageStock,
                 start: pd.Timestamp, end: pd.Timestamp, settings: Settings) -> dict[str, Any]:
    rows = []
    for symbol, hist in prices.items():
        rows += stock_trades(symbol, hist, nifty, start, end, settings, key, average)
    trades = pd.DataFrame(rows)
    by_year = []
    if not trades.empty:
        for year, group in trades.groupby(pd.to_datetime(trades["entry"]).dt.year):
            by_year.append({"year": int(year), **summarise(group, settings.hold)})
    return {"key": key, "title": SIGNALS[key], "summary": summarise(trades, settings.hold),
            "by_year": by_year, "trades": rows}


def run(period: str = "development", settings: Optional[Settings] = None, list_key: Optional[str] = None,
        prices: Optional[dict[str, pd.DataFrame]] = None) -> dict[str, Any]:
    """Test every signal on one period, log it, and save the report."""
    settings = settings or Settings()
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

    stocks = {s: prices[s] for s in symbols if s in prices and not prices[s].empty}
    missing = [s for s in symbols if s not in stocks]
    if not stocks:
        raise ConnectionError("Could not download prices for any stock on the list")
    average = AverageStock(stocks, settings.volume_floor)
    from src import lowvol, pledge_test  # they build on this module

    tested = [_test_signal(key, stocks, nifty, average, start, end, settings) for key in SIGNALS]
    tested.append(lowvol.test(stocks, nifty, start, end, settings, average))
    history = pledge_test.read_history()
    if history:  # only once its filings are downloaded (python -m src.pledge_test)
        tested.append(pledge_test.test(stocks, nifty, start, end, settings, average, history))
    late_start = [s for s, h in stocks.items() if h.index.min() > start + pd.Timedelta(days=30)]

    log = read_log()
    entry = {"at": datetime.now().isoformat(timespec="seconds"), "period": period,
             "settings": asdict(settings), "universe": title, "signals_tried": [s["key"] for s in tested]}
    earlier_holdout = sum(1 for e in log if e["period"] == "holdout")
    log.append(entry)
    _log_file().write_text(json.dumps(log, indent=2), encoding="utf-8")
    variations = len(set().union(*(_variations(e) for e in log)))

    report = {
        **entry,
        "from": start.date().isoformat(), "to": end.date().isoformat(),
        "stocks_tested": len(symbols) - len(missing), "stocks_missing": missing,
        "stocks_listed_later": sorted(late_start),
        "signals": tested,
        "buy_and_hold": buy_and_hold(nifty, start, end),
        "variations_tried": variations,
        "holdout_uses_before": earlier_holdout if period == "holdout" else None,
    }
    (_folder() / f"latest_{period}.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    logger.info(f"Backtest ({period}): " + ", ".join(f"{s['title']} {s['summary']['trades']} trades" for s in tested))
    return report


def latest(period: str) -> Optional[dict[str, Any]]:
    """The last report for a period. One from before signals were compared counts as none."""
    try:
        report = json.loads((_folder() / f"latest_{period}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return report if "signals" in report else None


def pct(value: Optional[float], sign: bool = True) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "n/a"
    return f"{value * 100:+.2f}%" if sign else f"{value * 100:.0f}%"


def holds_up(summary: dict[str, Any]) -> bool:
    """The pass mark on 2016-2022: ahead of the average stock after costs, by more than luck."""
    edge, t = summary.get("average_edge"), summary.get("t_edge")
    return edge is not None and t is not None and edge > 0 and t >= PASS_T


def verdict(summary: dict[str, Any]) -> str:
    """A few words on one signal against the average stock."""
    if not summary.get("trades"):
        return "No trades"
    if summary.get("average_edge") is None:
        return "Nothing to compare with"
    side = "Ahead" if summary["average_edge"] > 0 else "Behind"
    t = summary.get("t_edge")
    if t is not None and t * summary["average_edge"] < 0:
        return "No clear gap"  # ahead by trade but behind by month, or the other way round
    return side if t is not None and abs(t) >= PASS_T else f"{side}, but may be luck"


def headline(report: dict[str, Any]) -> str:
    """What the whole report says, in a few words."""
    if report["period"] == "holdout":  # the final check only asks whether a signal is still ahead
        passed = [s["title"] for s in report["signals"] if (s["summary"].get("average_edge") or 0) > 0]
        did, none = "stayed ahead of", "No signal stayed ahead of"
    else:
        passed = [s["title"] for s in report["signals"] if holds_up(s["summary"])]
        did, none = "beat", "No signal clearly beat"
    return f"{' and '.join(passed)} {did} the average stock" if passed else f"{none} the average stock"


def report_text(report: dict[str, Any]) -> str:
    """The report as plain text, for the command line."""
    hold = report["buy_and_hold"]
    lines = [
        f"Backtest of {len(report['signals'])} signals, {report['period']} period {report['from']} to {report['to']}",
        f"Stocks: {report['universe']} ({report['stocks_tested']} with prices); "
        f"hold {report['settings']['hold']} sessions; cost {report['settings']['cost'] * 100:.2f}% per side",
        "",
        headline(report),
    ]
    for signal in report["signals"]:
        s = signal["summary"]
        lines += ["", f"{signal['title']}: {verdict(s)}"]
        if not s.get("trades"):
            continue
        lines += [
            f"  Trades {s['trades']} in {s['stocks']} stocks; won {pct(s['won'], sign=False)}; "
            f"average after costs {pct(s['average_net'])} (median {pct(s['median_net'])})",
            f"  Against the average stock {pct(s['average_edge'])}, t = {t_text(s['t_edge'])}, "
            f"ahead in {pct(s['months_beat_average'], sign=False)} of months",
            f"  Against the Nifty 50 {pct(s['average_excess'])}, t = {t_text(s['t_stat'])}, "
            f"ahead in {pct(s['months_beat_nifty'], sign=False)} of months",
            "  By year, against the average stock: "
            + ", ".join(f"{y['year']} {pct(y.get('average_edge'))} ({y['trades']})" for y in signal["by_year"]),
        ]
        if "basket_swing" in s:
            lines.append(f"  Swings a year {pct(s['basket_swing'], sign=False)} (average stock "
                         f"{pct(s.get('average_swing'), sign=False)}); worst fall {pct(s['basket_worst_fall'])} "
                         f"(average stock {pct(s.get('average_worst_fall'))})")
    if hold:
        lines += ["", f"Nifty 50 buy-and-hold {hold['from']} to {hold['to']}: {pct(hold['total'])} "
                      f"({pct(hold['per_year'])} a year)"]
    lines += ["", *caveats(report)]
    return "\n".join(lines)


def t_text(value: Optional[float]) -> str:
    return "n/a" if value is None else f"{value:.2f}"


def caveats(report: dict[str, Any]) -> list[str]:
    notes = [
        f"Variations tried so far: {report['variations_tried']}. The more you try, the more likely the best one is luck.",
        "Stocks are today's index members, so companies that fell out or were delisted are missing; "
        "this flatters the gap to the Nifty 50 most, and the gap to the average stock less.",
        "The main pick is not tested here: Yahoo's statements allow only about 18 months of past F-Scores, "
        "with no publication dates. The Track record tab follows it live instead.",
    ]
    if report["stocks_listed_later"]:
        notes.append(f"{len(report['stocks_listed_later'])} stocks have prices only from partway through.")
    if report.get("holdout_uses_before"):
        notes.insert(0, f"The kept-aside period had already been used {report['holdout_uses_before']} time(s), "
                        "so this is no longer a fair test.")
    return notes
