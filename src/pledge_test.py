"""Backtest of the promoter pledge warning (TODO P5.6e).

Each month's last session, the basket is every stock whose newest filing public by that day
shows promoters pledging HIGH_AT (25%) or more of their shares. It is held for the next month
under the low price swings basket's rules (``src.lowvol``) and set against the average stock.

A filing counts from its submission date, when it was first sent to NSE. A filing corrected
later keeps that date but NSE serves only the corrected figures, so those few quarters may use
figures before anyone saw them; the report counts them. Filings older than a year at the
month's end are ignored, and filings NSE cannot read clearly are skipped, never counted as 0.

The past filings take hours to read, so ``download`` saves them in the backtest folder, after
each stock, and the backtest only uses what is already there. Run it with
``python -m src.pledge_test``; add ``--update`` later to read new quarters of stocks already saved.
"""

import json
import math
import sys
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, Optional

import pandas as pd

from src import backtest, lowvol, pledges
from src.config import get_logger

logger = get_logger(__name__)

KEY = "pledged"
TITLE = "Promoters pledged 25% or more"
CORRECTED_AFTER_DAYS = 30  # a broadcast this long after the submission is a later correction
RETRY_WAITS = (5, 20, 60)  # seconds to wait before each new try after a dropped connection
_DROPPED = ("URLError", "ConnectionResetError", "RemoteDisconnected", "TimeoutError", "timed out",
            "IncompleteRead", "ConnectionAbortedError")


def _dropped(error: Exception) -> bool:
    """Whether the connection broke on the way (worth another try), not NSE answering badly."""
    return any(sign in str(error) for sign in _DROPPED)


def _patiently(call: Callable[[], Any], wait: Callable[[float], None]) -> Any:
    """Make an NSE call, trying again after each wait in RETRY_WAITS when the connection drops."""
    for seconds in RETRY_WAITS:
        try:
            return call()
        except pledges.NseRefused as e:
            if not _dropped(e):
                raise
            logger.info(f"Pledge history: connection dropped ({e}); trying again in {seconds} s")
            wait(seconds)
    return call()


def history_file() -> Path:
    return backtest._folder() / "pledge_history.json"


def _day(row: dict, field: str, fmt: str) -> Optional[date]:
    try:
        return datetime.strptime(str(row.get(field) or "").strip(), fmt).date()
    except ValueError:
        return None


def public_date(row: dict) -> Optional[date]:
    """When a filing first went public: its submission date, else its broadcast date.

    A correction replaces the file and gets a later broadcast date but keeps the submission
    date, so the figures read may be the corrected ones (``corrected``).
    """
    return _day(row, "submissionDate", "%d-%b-%Y") or _day(row, "broadcastDate", "%d-%b-%Y %H:%M:%S")


def corrected(row: dict) -> bool:
    """Whether the filing was replaced well after it was first sent."""
    sent, shown = _day(row, "submissionDate", "%d-%b-%Y"), _day(row, "broadcastDate", "%d-%b-%Y %H:%M:%S")
    return bool(sent and shown and (shown - sent).days > CORRECTED_AFTER_DAYS)


def read_history(path: Optional[Path] = None) -> dict[str, list[dict]]:
    path = path or history_file()
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("symbols", {})
    except (ValueError, AttributeError):
        return {}


def _save(symbols: dict[str, list[dict]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".part")
    temp.write_text(json.dumps({"symbols": symbols}, indent=1), encoding="utf-8")
    temp.replace(path)


def download(symbols: list[str], session: Any = None, path: Optional[Path] = None, pause: bool = True,
             update: bool = False, wait: Callable[[float], None] = time.sleep) -> dict[str, Any]:
    """Read every past filing of each NSE stock not yet in the history file.

    A dropped connection is tried again after each wait in RETRY_WAITS before it counts.
    With ``update``, stocks already in the file are asked again too, and only quarters not yet
    saved are read, so new filings can be added later without reading everything again.

    Returns counts: ``read`` filings stored, ``failed`` {symbol: reason}, and ``stopped`` when
    NSE refused MAX_REFUSALS stocks in a row. A refused stock is not saved, so it is tried again.
    """
    path = path or history_file()
    history = read_history(path)
    result: dict[str, Any] = {"read": 0, "missing_files": 0, "failed": {}, "stopped": False}
    refusals = 0
    todo = [s for s in symbols if s.endswith(".NS") and (update or s not in history)]
    for number, symbol in enumerate(todo, 1):
        try:
            if session is None:
                session = pledges.NseSession()
            rows = _patiently(lambda s=session, n=symbol[:-3]: s.filings(n), wait)
            records = list(history.get(symbol, []))
            stored = {r.get("quarter") for r in records}
            for row in rows:
                quarter, public = pledges._quarter(row), public_date(row)
                if not (quarter and public and str(row.get("xbrl", "")).endswith(".xml")) or quarter.isoformat() in stored:
                    continue
                if pause:
                    pledges._pause()
                try:
                    xml = _patiently(lambda s=session, u=row["xbrl"]: s.text(u), wait)
                except pledges.NseRefused as e:
                    if "404" not in str(e):
                        raise
                    result["missing_files"] += 1  # NSE no longer serves this old file
                    continue
                filing = pledges.read_filing(xml, quarter)
                if filing is None:
                    continue
                records.append({"quarter": quarter.isoformat(), "public": public.isoformat(),
                                "promoter": filing.promoter_shares, "pledged": filing.pledged_shares,
                                "kind": filing.kind, "corrected": corrected(row)})
            refusals = 0  # only a stock read in full, files included, shows NSE is answering
            result["read"] += len(records) - len(history.get(symbol, []))
            history[symbol] = records
            _save(history, path)
            logger.info(f"Pledge history: {symbol} {len(records)} filings ({number} of {len(todo)})")
        except pledges.NseRefused as e:
            refusals += 1
            result["failed"][symbol] = str(e)
            logger.warning(f"Pledge history: NSE refused {symbol}: {e}")
            if refusals >= pledges.MAX_REFUSALS:
                result["stopped"] = True
                logger.warning("Pledge history: NSE refused 3 stocks in a row; run it again later to carry on")
                break
        except Exception as e:
            result["failed"][symbol] = str(e) or type(e).__name__
            logger.warning(f"Pledge history: {symbol} failed: {result['failed'][symbol]}")
    return result


def _known(records: list[dict]) -> list[tuple[pd.Timestamp, date, Optional[float]]]:
    """(public day, quarter, pledged share) for each readable record, oldest public first."""
    out = []
    for r in records:
        try:
            public, quarter = pd.Timestamp(r["public"]), date.fromisoformat(r["quarter"])
            promoter, pledged = float(r["promoter"]), float(r["pledged"])
        except (KeyError, TypeError, ValueError):
            continue
        share = pledged / promoter if promoter > 0 and math.isfinite(pledged) else None
        out.append((public, quarter, share))
    return sorted(out, key=lambda item: (item[0], item[1]))


def pledged_baskets(prices: dict[str, pd.DataFrame], history: dict[str, list[dict]],
                    volume_floor: float) -> dict[pd.Timestamp, list[str]]:
    """For each month's last session, the stocks whose newest public filing warns."""
    known = {s: _known(history.get(s, [])) for s in prices}
    liquid = {s: backtest.liquid_flags(hist, volume_floor) for s, hist in prices.items()}
    baskets = {}
    for day in lowvol._month_ends(lowvol._calendar(prices)):
        basket = []
        for symbol, records in known.items():
            public = [r for r in records if r[0] <= day]
            if not public or day not in liquid[symbol].index or not bool(liquid[symbol].loc[day]):
                continue
            _, quarter, share = max(public, key=lambda r: (r[1], r[0]))  # newest quarter, latest revision
            if share is not None and share >= pledges.HIGH_AT and pledges.is_current(quarter, day.date()):
                basket.append(symbol)
        if basket:
            baskets[day] = sorted(basket)
    return baskets


def test(prices: dict[str, pd.DataFrame], nifty: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp,
         settings: "backtest.Settings", average: "backtest.AverageStock",
         history: Optional[dict[str, list[dict]]] = None) -> dict[str, Any]:
    """The pledged basket as one more row of the backtest's comparison."""
    history = read_history() if history is None else history
    baskets = pledged_baskets(prices, history, settings.volume_floor)
    rows = lowvol.basket_trades(prices, nifty, start, end, settings, average, baskets=baskets)
    trades = pd.DataFrame(rows)
    hold = 21
    by_year = []
    if not trades.empty:
        for year, group in trades.groupby(pd.to_datetime(trades["entry"]).dt.year):
            by_year.append({"year": int(year), **backtest.summarise(group, hold)})
    sizes = trades.groupby("entry")["symbol"].count() if not trades.empty else pd.Series(dtype=int)
    summary = {**backtest.summarise(trades, hold), **lowvol.basket_stats(trades), "months": int(sizes.size),
               "fewest_stocks": int(sizes.min()) if sizes.size else 0,
               "most_stocks": int(sizes.max()) if sizes.size else 0,
               "stocks_with_history": sum(1 for s in prices if history.get(s)),
               "corrected_filings": sum(1 for s in prices for r in history.get(s, []) if r.get("corrected"))}
    note = (f"{TITLE}: every stock whose newest public NSE filing shows 25% or more pledged, held a month "
            f"at a time. {summary['months']} months, {summary['fewest_stocks']} to {summary['most_stocks']} "
            f"stocks a month, from filings for {summary['stocks_with_history']} stocks. It swung "
            f"{backtest.pct(summary.get('basket_swing'), sign=False)} a year against "
            f"{backtest.pct(summary.get('average_swing'), sign=False)} for the average stock; its worst fall was "
            f"{backtest.pct(summary.get('basket_worst_fall'))} against {backtest.pct(summary.get('average_worst_fall'))}. "
            "Before about 2023 "
            "filings count other encumbered shares too. "
            f"{summary['corrected_filings']} filings were corrected later; NSE serves only the corrected "
            "figures, dated from the first filing.")
    return {"key": KEY, "title": TITLE, "summary": summary, "by_year": by_year, "trades": rows, "note": note}


if __name__ == "__main__":
    title, symbols = backtest.universe()
    started = time.time()
    outcome = download(symbols, update="--update" in sys.argv)  # --update: also add new quarters
    print(f"{title}: {outcome['read']} filings read, {outcome['missing_files']} files gone, "
          f"{len(outcome['failed'])} failed, "
          f"stopped early: {outcome['stopped']}, {time.time() - started:.0f} s")
