"""Promoter pledges, read from the quarterly shareholding filings companies send NSE.

Promoters who pledge their shares against loans can be forced to sell when the price falls,
so a high pledge is a risk flag. It never changes the F-Score or the main pick.

Each filing is an XBRL file. Newer ones give shares pledged; older ones (before about 2023)
give shares "pledged or otherwise encumbered", which is a little broader (``kind``).
"""

import http.cookiejar
import json
import re
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Optional, Union

from src.config import get_logger

logger = get_logger(__name__)

HIGH_AT = 0.25  # a pledged share of promoter holdings at or above this is called high
DUE_DAYS = 95  # companies file each quarter; look for a new filing once the newest stored is older
MAX_REFUSALS = 3  # NSE refusing this many stocks in a row stops the step
STALE_DAYS = 365  # a newest filing older than this is out of date, not today's pledge
WAIT_DAYS = 7  # a stock whose next filing is not out yet is asked about again after this
CHECK_AGAIN_DAYS = 30  # one with no usable filing, or an up-to-date one that may be corrected, after this
CORRECTION_CHECKS = 25  # up-to-date stocks asked per run, so looking for corrections stays short

NSE = "https://www.nseindia.in"  # NSE moved here from nseindia.com in 2026
_PAGE = NSE + "/companies-listing/corporate-filings-shareholding-pattern"
_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Referer": _PAGE,
}

_PROMOTER_CONTEXTS = ("ShareholdingOfPromoterAndPromoterGroup_ContextI", "ShareholdingOfPromoterAndPromoterGroupI")
# (tag with the pledged shares, kind, the yes/no question the same layout asks about them)
_LAYOUTS = (
    ("NumberOfSharesEncumberedUnderPledged", "pledged", "WhetherAnySharesHeldByPromotersAreEncumberedUnderPledged"),
    ("PledgedOrEncumberedNumberOfShares", "encumbered", "WhetherAnySharesHeldByPromotersArePledgeOrOtherwiseEncumbered"),
)


@dataclass(frozen=True)
class Filing:
    quarter: date
    promoter_shares: float
    pledged_shares: float
    kind: str  # "pledged", or "encumbered" for older filings that count other encumbrances too


def _value(xml: str, tag: str, contexts: tuple[str, ...]) -> Optional[float]:
    """The number a tag has in the first of these contexts that has it; None when missing or not a number."""
    for context in contexts:
        match = re.search(rf'<in-bse-shp:{tag}\b[^>]*contextRef="{context}"[^>]*>\s*([^<\s]*)\s*<', xml)
        if match:
            try:
                return float(match.group(1))
            except ValueError:
                return None
    return None


def _declared(xml: str, question: str) -> Optional[bool]:
    """The filing's answer to "are any promoter shares pledged?", or None when it gives none."""
    for tag in (question + "ForPromoterAndPromoterGroup", question):
        match = re.search(rf"<in-bse-shp:{tag}\b[^>]*>\s*(true|false)\s*<", xml, re.IGNORECASE)
        if match:
            return match.group(1).lower() == "true"
    return None


def _has_no_promoters(xml: str) -> bool:
    """Whether the other holders add up to every share (HDFC Bank, ITC, L&T...), leaving none for promoters."""
    def holding(name: str) -> Optional[float]:
        return _value(xml, "NumberOfShares", (name + "_ContextI", name + "I"))

    if any(context in xml for context in _PROMOTER_CONTEXTS):
        return False  # it names the group but gives no figure
    total, public = holding("ShareholdingPattern"), holding("PublicShareholding")
    others = holding("SharesHeldByNonPromoterNonPublicShareholders") or 0.0
    return bool(total and public) and public + others == total


def read_filing(xml: str, quarter: date) -> Optional[Filing]:
    """The promoter holding and pledge in one filing, or None when it does not clearly give them.

    Nothing pledged is only believed when the filing says so: a missing figure is not a zero.
    """
    promoter = _value(xml, "NumberOfShares", _PROMOTER_CONTEXTS)
    if promoter is None:
        return Filing(quarter, 0.0, 0.0, "pledged") if _has_no_promoters(xml) else None
    for tag, kind, _ in _LAYOUTS:
        pledged = _value(xml, tag, _PROMOTER_CONTEXTS)
        if pledged is not None:
            return Filing(quarter, promoter, pledged, kind)
    if promoter <= 0:
        return Filing(quarter, promoter, 0.0, "pledged")
    for _, kind, question in _LAYOUTS:
        if _declared(xml, question) is False:
            return Filing(quarter, promoter, 0.0, kind)
    return None


def share(filing: Filing) -> Optional[float]:
    """Pledged shares as a fraction of promoter shares; None when there are no promoter shares."""
    if filing.promoter_shares <= 0:
        return None
    return filing.pledged_shares / filing.promoter_shares


def is_current(quarter: date, today: date) -> bool:
    """Whether a filing is recent enough to stand for the pledge today."""
    return today - quarter <= timedelta(days=STALE_DAYS)


def is_due(latest: Optional[date], today: date) -> bool:
    """Whether to look for a newer filing: none stored yet, or the newest is over DUE_DAYS old."""
    return latest is None or today - latest > timedelta(days=DUE_DAYS)


class NseRefused(Exception):
    """NSE did not answer with data: an error, a timeout, or a page instead of JSON."""


class NseSession:
    """Talks to NSE with the cookies it sets when its shareholding page is opened."""

    def __init__(self) -> None:
        self._opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self._get(_PAGE)

    @staticmethod
    def filings_url(nse_symbol: str) -> str:
        return NSE + "/api/corporate-share-holdings-master?" + urllib.parse.urlencode(
            {"index": "equities", "symbol": nse_symbol})

    def _get(self, url: str) -> bytes:
        try:
            with self._opener.open(urllib.request.Request(url, headers=_HEADERS), timeout=60) as response:
                return response.read()
        except Exception as e:
            raise NseRefused(f"{type(e).__name__}: {e}") from e

    def filings(self, nse_symbol: str) -> list[dict]:
        """Every shareholding filing NSE lists for the stock, newest first."""
        body = self._get(self.filings_url(nse_symbol))
        try:
            data = json.loads(body)
        except ValueError:
            raise NseRefused("NSE did not answer with data") from None
        if not isinstance(data, list):
            raise NseRefused("NSE did not answer with a list of filings")
        return data

    def text(self, url: str) -> str:
        """One filing's XBRL."""
        body = self._get(url).decode("utf-8", "replace")
        if "in-bse-shp" not in body:
            raise NseRefused("NSE did not answer with a filing")
        return body


def _pause() -> None:
    time.sleep(0.5)  # be gentle with NSE


def _quarter(row: dict) -> Optional[date]:
    try:
        return datetime.strptime(str(row.get("date", "")), "%d-%b-%Y").date()
    except ValueError:
        return None


def _corrected_since(row: dict, read_at: Optional[datetime]) -> bool:
    """Whether NSE published this filing again after it was read (it replaces the file, keeping the quarter)."""
    try:
        return read_at is not None and datetime.strptime(str(row.get("broadcastDate", "")), "%d-%b-%Y %H:%M:%S") > read_at
    except ValueError:
        return False


def _to_ask(symbols: list[str], today: date, latest: dict[str, date], asked: dict[str, date]) -> list[str]:
    """The stocks to ask NSE about: those due a filing, then a few up-to-date ones that may have a correction."""
    due, current = [], []
    for symbol in symbols:
        if not symbol.endswith(".NS"):
            continue
        quarter = latest.get(symbol)
        usable = quarter is not None and is_current(quarter, today)
        waiting = usable and is_due(quarter, today)
        if symbol in asked and today - asked[symbol] <= timedelta(days=WAIT_DAYS if waiting else CHECK_AGAIN_DAYS):
            continue
        (current if usable and not waiting else due).append(symbol)
    current.sort(key=lambda symbol: asked.get(symbol, date.min))
    return due + current[:CORRECTION_CHECKS]


def refresh(symbols: list[str], today: date, session: Any = None,
            db_path: Optional[Union[str, Path]] = None) -> dict[str, Any]:
    """Read the newest filing of each NSE stock that is due one or has a corrected one, and store it.

    Returns counts: ``read`` filings stored, ``skipped`` stocks not asked about or with nothing recent,
    ``failed`` {symbol: reason}, and ``stopped`` when NSE refused MAX_REFUSALS in a row.
    """
    from src import database

    result: dict[str, Any] = {"read": 0, "skipped": 0, "failed": {}, "stopped": False}
    latest: dict[str, date] = {}
    for r in database.latest_pledges(db_path).to_dict("records"):
        try:
            latest[r["symbol"]] = date.fromisoformat(r["quarter"])
        except (TypeError, ValueError):
            continue
    read_at = database.pledge_read_times(db_path)
    asked = database.pledge_checks(db_path)
    for symbol, when in read_at.items():
        asked[symbol] = max(when.date(), asked.get(symbol, date.min))

    to_ask = _to_ask(symbols, today, latest, asked)
    result["skipped"] = len(symbols) - len(to_ask)
    # Lists and files come from different NSE servers, so each has its own count of refusals in a row.
    refusals = {"list": 0, "file": 0}
    empty: list[str] = []  # an empty list is only believed once NSE has given someone a real one
    answered = False
    for symbol in to_ask:
        asking = "list"
        try:
            if session is None:
                session = NseSession()
            listed = session.filings(symbol[:-3])
            if not listed and symbol in latest:
                raise NseRefused("NSE listed no filings, though it had some before")
            refusals["list"] = 0
            if not listed:
                empty.append(symbol)
                if not answered and len(empty) >= MAX_REFUSALS:
                    result["stopped"] = True
                    logger.warning(f"Pledges: NSE listed no filings for {len(empty)} stocks in a row, so the rest wait for the next run")
                    break
                _pause()
                continue
            answered = True
            rows = [(q, r) for r in listed if (q := _quarter(r)) and str(r.get("xbrl", "")).endswith(".xml")]
            quarter, newest = max(rows, key=lambda item: item[0]) if rows else (None, {})
            if quarter is None:
                pass
            elif not is_current(quarter, today):
                result["skipped"] += 1
                logger.info(f"Pledges: {symbol}'s newest NSE filing is from {quarter:%b %Y}, so it is left out")
            elif quarter not in database.stored_quarters(symbol, db_path) or (
                    quarter == latest.get(symbol) and _corrected_since(newest, read_at.get(symbol))):
                _pause()
                asking = "file"
                filing = read_filing(session.text(newest["xbrl"]), quarter)
                refusals["file"] = 0
                if filing is None:
                    result["failed"][symbol] = "no clear promoter figures in the filing"
                    logger.warning(f"Pledges: no clear promoter figures in {symbol}'s {quarter:%b %Y} filing")
                else:
                    database.save_pledge(symbol, filing, db_path=db_path)
                    result["read"] += 1
            database.mark_pledge_checked(symbol, today, db_path=db_path)
        except NseRefused as e:
            refusals[asking] += 1
            result["failed"][symbol] = str(e)
            logger.warning(f"Pledges: NSE refused {symbol}: {e}")
            if refusals[asking] >= MAX_REFUSALS:
                result["stopped"] = True
                logger.warning(f"Pledges: NSE refused {refusals[asking]} stocks in a row, so the rest wait for the next run")
                break
        except Exception as e:
            result["failed"][symbol] = str(e) or type(e).__name__
            logger.warning(f"Pledges: could not read {symbol}: {e}")
        _pause()
    if answered or len(empty) < MAX_REFUSALS:
        for symbol in empty:
            database.mark_pledge_checked(symbol, today, db_path=db_path)
    return result
