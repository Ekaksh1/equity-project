"""Bank health: a 0-5 score for banks, from the quarterly results they file with NSE.

Banks have no F-Score, so this looks at what matters for a lender: bad loans, provisions, profit
and capital. It is a health check, not a buy signal: the cutoffs are judgement and are not tested
against returns. Other lenders do not give these figures in their filings, so they get no score.
See docs/superpowers/specs/2026-12-26-bank-health-design.md for which filed figures are unsafe.
"""

import json
import re
import urllib.parse
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Optional, Union

from src.config import get_logger
from src.pledges import (
    CHECK_AGAIN_DAYS,
    MAX_REFUSALS,
    NSE,
    WAIT_DAYS,
    NseRefused,
    NseSession,
    _pause,
    is_current,
    is_due,
)

logger = get_logger(__name__)

MAX_NET_BAD = 0.005  # bad loans after provisions, as a share of loans
MIN_COVERED = 0.70  # share of bad loans already provided for
MIN_PROFIT_ON_ASSETS = 0.01  # a year
MIN_CET1 = 0.12  # core capital ratio
MAX_SCORE = 5
MIN_KNOWN = 4  # with fewer known checks than this there is no score


@dataclass(frozen=True)
class BankResults:
    """One quarter's figures, all fractions; None when the filing does not clearly give one."""

    quarter: date
    gross_bad: Optional[float]  # bad loans as a share of loans
    net_bad: Optional[float]  # the same after provisions
    covered: Optional[float]  # share of bad loans provided for
    cet1: Optional[float]
    profit_on_assets: Optional[float]  # a year; only for quarters filed with a balance sheet


@dataclass(frozen=True)
class Health:
    quarter: date
    score: Optional[int]
    checks: list[tuple[str, str, str]]  # name, "pass"/"fail"/"unknown", figures


def is_bank(industry: Any) -> bool:
    return isinstance(industry, str) and industry.startswith("Banks")


# ----- reading a filing -----

def _number(xml: str, tag: str, context: str, low: float, high: float) -> Optional[float]:
    """A figure, or None when it is missing or outside a believable range (1.11% filed as 1.11, say)."""
    match = re.search(rf'<in-capmkt:{tag}\b[^>]*contextRef="{context}"[^>]*>\s*([^<\s]+)\s*<', xml)
    try:
        value = float(match.group(1)) if match else None
    except ValueError:
        return None
    return value if value is not None and low <= value <= high else None


def _period(xml: str, context: str) -> Optional[tuple[date, date]]:
    block = re.search(rf'<xbrli:context id="{context}".*?</xbrli:context>', xml, re.DOTALL)
    if not block:
        return None
    dates = [re.search(rf"<xbrli:{edge}>\s*([\d-]+)", block.group(0)) for edge in ("startDate", "endDate")]
    try:
        start, end = (date.fromisoformat(found.group(1)) for found in dates if found)
        return start, end
    except ValueError:
        return None


def _profit_on_assets(xml: str, quarter: date) -> Optional[float]:
    """Profit since 1 April scaled to a year, over total assets at the end of the quarter."""
    amount = 1e18
    assets = _number(xml, "Assets", "OneI", 1, amount)
    year_start = date(quarter.year if quarter.month > 3 else quarter.year - 1, 4, 1)
    months = (quarter.month - 4) % 12 + 1
    for context in ("FourD", "OneD"):  # some banks give the six months under the quarter's name
        if assets and _period(xml, context) == (year_start, quarter):
            profit = _number(xml, "ProfitLossForThePeriod", context, -amount, amount)
            if profit is not None:
                share = profit * 12 / months / assets
                return share if abs(share) <= 0.1 else None
    return None


def read_filing(xml: str, quarter: date) -> Optional[BankResults]:
    """The figures in one standalone results filing, or None when it has none for this quarter."""
    period = _period(xml, "OneD")
    if period is None or period[1] != quarter:
        return None
    gross = _number(xml, "PercentageOfGrossNpa", "OneD", 0, 0.5)
    # Only believed beside a believable gross figure, which it can never exceed.
    net = None if gross is None else _number(xml, "PercentageOfNpa", "OneD", 0, gross)
    gross_amount = _number(xml, "GrossNonPerformingAssets", "OneD", 1, 1e18)
    net_amount = _number(xml, "NonPerformingAssets", "OneD", 0, gross_amount or 0)
    covered = None if gross_amount is None or net_amount is None else 1 - net_amount / gross_amount
    cet1 = _number(xml, "CET1Ratio", "OneD", 0.01, 0.8)
    if gross is None and net is None and covered is None and cet1 is None:
        return None
    return BankResults(quarter, gross, net, covered, cet1, _profit_on_assets(xml, quarter))


# ----- the score -----

def _year_before(quarter: date) -> date:
    return quarter.replace(year=quarter.year - 1)  # quarters end in March, June, September and December


def _pct(value: float) -> str:
    return f"{value:.2%}"


def _at(value: Optional[float], passes: bool, text: str) -> tuple[str, str]:
    return ("unknown", "") if value is None else ("pass" if passes else "fail", text)


def assess(quarters: list[BankResults], today: date) -> Optional[Health]:
    """The five checks on a bank's stored quarters; None without results from the past year."""
    by_quarter = {r.quarter: r for r in quarters}
    now = by_quarter[max(by_quarter)] if by_quarter else None
    if now is None or not is_current(now.quarter, today):
        return None
    before = by_quarter.get(_year_before(now.quarter))
    slack = 1e-9
    checks: list[tuple[str, str, str]] = []

    was = before.gross_bad if before else None
    if now.gross_bad is None or was is None:
        checks.append(("Falling bad loans", "unknown", "" if now.gross_bad is None else f"{_pct(now.gross_bad)} of loans; no figure a year ago"))
    else:
        checks.append(("Falling bad loans", "pass" if now.gross_bad < was else "fail",
                       f"{_pct(now.gross_bad)} of loans, was {_pct(was)} a year ago"))

    net, covered, cet1 = now.net_bad, now.covered, now.cet1
    checks.append(("Low bad loans after provisions", *_at(net, (net or 0) <= MAX_NET_BAD + slack, f"{_pct(net or 0)} of loans")))
    checks.append(("Bad loans provided for", *_at(covered, (covered or 0) >= MIN_COVERED - slack, f"{_pct(covered or 0)} of bad loans")))

    # June and December results have no balance sheet, so use the latest quarter that does.
    known = [r for r in quarters if r.profit_on_assets is not None and is_current(r.quarter, today)]
    sheet = max(known, key=lambda r: r.quarter, default=None)
    profit = sheet.profit_on_assets if sheet else None
    when = f" ({sheet.quarter:%b %Y})" if sheet and sheet.quarter != now.quarter else ""
    checks.append(("Profit on assets", *_at(profit, (profit or 0) >= MIN_PROFIT_ON_ASSETS - slack, f"{_pct(profit or 0)} a year{when}")))
    checks.append(("Core capital", *_at(cet1, (cet1 or 0) >= MIN_CET1 - slack, _pct(cet1 or 0))))

    results = [result for _, result, _ in checks]
    enough = len(results) - results.count("unknown") >= MIN_KNOWN
    return Health(now.quarter, results.count("pass") if enough else None, checks)


# ----- asking NSE -----

class ResultsSession(NseSession):
    """The same NSE session, asking for quarterly results instead of shareholdings."""

    @staticmethod
    def filings_url(nse_symbol: str) -> str:
        return NSE + "/api/integrated-filing-results?" + urllib.parse.urlencode(
            {"index": "equities", "symbol": nse_symbol, "period_ended": "all", "type": "Integrated Filing- Financials"})

    def filings(self, nse_symbol: str) -> list[dict]:
        try:
            data = json.loads(self._get(self.filings_url(nse_symbol)))
        except ValueError:
            raise NseRefused("NSE did not answer with data") from None
        rows = data.get("data") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            raise NseRefused("NSE did not answer with a list of filings")
        return rows

    def text(self, url: str) -> str:
        body = self._get(url).decode("utf-8", "replace")
        if "in-capmkt" not in body:
            raise NseRefused("NSE did not answer with a filing")
        return body


def _published(row: dict) -> datetime:
    """When the filing came out; a revision has its own date and no broadcast date."""
    for key in ("revised_Date", "broadcast_Date", "creation_Date"):
        try:
            return datetime.strptime(str(row.get(key)), "%d-%b-%Y %H:%M:%S")
        except ValueError:
            continue
    return datetime.min


def _newest_by_quarter(rows: list[dict]) -> dict[date, dict]:
    """Each quarter's latest standalone filing, revisions included."""
    found: dict[date, dict] = {}
    for row in rows:
        if row.get("consolidated") != "Standalone" or not str(row.get("xbrl", "")).endswith(".xml"):
            continue
        try:
            quarter = datetime.strptime(str(row.get("qe_Date")), "%d-%b-%Y").date()
        except ValueError:
            continue
        if quarter not in found or _published(row) > _published(found[quarter]):
            found[quarter] = row
    return found


def _needed(quarters: list[date]) -> list[date]:
    """The newest quarter, the one a year earlier, and the latest with a balance sheet; those NSE lists."""
    newest = max(quarters)
    with_sheet = max((q for q in quarters if q.month in (3, 9)), default=newest)
    wanted = {newest, _year_before(newest), with_sheet}
    return sorted(wanted & set(quarters), reverse=True)


def _to_ask(symbols: list[str], today: date, stored: dict[str, list[BankResults]], asked: dict[str, date]) -> list[str]:
    chosen = []
    for symbol in symbols:
        newest = stored[symbol][0].quarter if stored.get(symbol) else None
        wait = WAIT_DAYS if is_due(newest, today) else CHECK_AGAIN_DAYS
        if symbol.endswith(".NS") and (symbol not in asked or today - asked[symbol] >= timedelta(days=wait)):
            chosen.append(symbol)
    return chosen


def refresh(symbols: list[str], today: date, session: Any = None,
            db_path: Optional[Union[str, Path]] = None) -> dict[str, Any]:
    """Read the filings each bank's score needs that are new or corrected, and store their figures.

    Returns ``read`` filings stored, ``failed`` {symbol: reason}, and ``stopped`` when NSE refused
    MAX_REFUSALS banks in a row. A refused bank is asked about again on the next run.
    """
    from src import database

    result: dict[str, Any] = {"read": 0, "failed": {}, "stopped": False}
    stored = database.bank_results(db_path)
    read_at = database.bank_read_times(db_path)
    refusals = 0
    for symbol in _to_ask(symbols, today, stored, database.bank_checks(db_path)):
        try:
            if session is None:
                session = ResultsSession()
            listed = _newest_by_quarter(session.filings(symbol[:-3]))
            if not listed:
                raise NseRefused("NSE listed no results")
            for quarter in _needed(list(listed)):
                known_since = read_at.get((symbol, quarter))
                if known_since and _published(listed[quarter]) <= known_since:
                    continue
                _pause()
                figures = read_filing(session.text(listed[quarter]["xbrl"]), quarter)
                if figures is None:
                    result["failed"][symbol] = f"no clear figures in the {quarter:%b %Y} results"
                    logger.warning(f"Bank health: no clear figures in {symbol}'s {quarter:%b %Y} results")
                else:
                    database.save_bank_results(symbol, figures, db_path=db_path)
                    result["read"] += 1
            refusals = 0
            database.mark_bank_checked(symbol, today, db_path=db_path)
        except NseRefused as e:
            refusals += 1
            result["failed"][symbol] = str(e)
            logger.warning(f"Bank health: NSE refused {symbol}: {e}")
            if refusals >= MAX_REFUSALS:
                result["stopped"] = True
                logger.warning(f"Bank health: NSE refused {refusals} banks in a row, so the rest wait for the next run")
                break
        except Exception as e:
            result["failed"][symbol] = str(e) or type(e).__name__
            logger.warning(f"Bank health: could not read {symbol}: {e}")
        _pause()
    return result
