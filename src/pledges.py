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
CHECK_AGAIN_DAYS = 30  # a stock with no usable filing is asked about again after this

NSE = "https://www.nseindia.in"  # NSE moved here from nseindia.com in 2026
_PAGE = NSE + "/companies-listing/corporate-filings-shareholding-pattern"
_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Referer": _PAGE,
}

_PROMOTER_CONTEXTS = ("ShareholdingOfPromoterAndPromoterGroup_ContextI", "ShareholdingOfPromoterAndPromoterGroupI")
_PLEDGED_TAGS = (("NumberOfSharesEncumberedUnderPledged", "pledged"), ("PledgedOrEncumberedNumberOfShares", "encumbered"))


@dataclass(frozen=True)
class Filing:
    quarter: date
    promoter_shares: float
    pledged_shares: float
    kind: str  # "pledged", or "encumbered" for older filings that count other encumbrances too


def _fact(xml: str, tag: str) -> Optional[float]:
    """The promoter group's value for one tag, or None when the filing has none."""
    for context in _PROMOTER_CONTEXTS:
        match = re.search(rf'<in-bse-shp:{tag}\b[^>]*contextRef="{context}"[^>]*>\s*([^<\s]*)\s*<', xml)
        if match:
            try:
                return float(match.group(1))
            except ValueError:
                return None
    return None


def read_filing(xml: str, quarter: date) -> Optional[Filing]:
    """The promoter holding and pledge in one filing, or None when it has no promoter figures."""
    promoter = _fact(xml, "NumberOfShares")
    if promoter is None:
        # A real filing with no promoter group at all (HDFC Bank, ITC, L&T...) has no promoters to
        # pledge. One that names the group but gives no figure cannot be read.
        names_group = any(context in xml for context in _PROMOTER_CONTEXTS)
        return Filing(quarter, 0.0, 0.0, "pledged") if "<in-bse-shp:NumberOfShares" in xml and not names_group else None
    for tag, kind in _PLEDGED_TAGS:
        pledged = _fact(xml, tag)
        if pledged is not None:
            return Filing(quarter, promoter, pledged, kind)
    return Filing(quarter, promoter, 0.0, "pledged")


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
        return self._get(url).decode("utf-8", "replace")


def _pause() -> None:
    time.sleep(0.5)  # be gentle with NSE


def _quarter(row: dict) -> Optional[date]:
    try:
        return datetime.strptime(str(row.get("date", "")), "%d-%b-%Y").date()
    except ValueError:
        return None


def refresh(symbols: list[str], today: date, session: Any = None,
            db_path: Optional[Union[str, Path]] = None) -> dict[str, Any]:
    """Read the newest filing of each NSE stock that is due one, and store it.

    Returns counts: ``read`` filings stored, ``skipped`` stocks not due or not on NSE,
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
    checked = database.pledge_checks(db_path)
    refusals = 0
    for symbol in symbols:
        recently_checked = symbol in checked and today - checked[symbol] <= timedelta(days=CHECK_AGAIN_DAYS)
        if not symbol.endswith(".NS") or not is_due(latest.get(symbol), today) or recently_checked:
            result["skipped"] += 1
            continue
        try:
            if session is None:
                session = NseSession()
            rows = [(q, r) for r in session.filings(symbol[:-3]) if (q := _quarter(r))
                    and str(r.get("xbrl", "")).endswith(".xml")]
            refusals = 0
            if not rows:
                database.mark_pledge_checked(symbol, today, db_path=db_path)
            else:
                quarter, newest = max(rows, key=lambda item: item[0])
                if not is_current(quarter, today):
                    result["skipped"] += 1
                    database.mark_pledge_checked(symbol, today, db_path=db_path)
                    logger.info(f"Pledges: {symbol}'s newest NSE filing is from {quarter:%b %Y}, so it is left out")
                elif quarter not in database.stored_quarters(symbol, db_path):
                    _pause()
                    filing = read_filing(session.text(newest["xbrl"]), quarter)
                    if filing is None:
                        result["failed"][symbol] = "no promoter figures in the filing"
                        database.mark_pledge_checked(symbol, today, db_path=db_path)
                        logger.warning(f"Pledges: no promoter figures in {symbol}'s {quarter:%b %Y} filing")
                    else:
                        database.save_pledge(symbol, filing, db_path=db_path)
                        result["read"] += 1
        except NseRefused as e:
            refusals += 1
            result["failed"][symbol] = str(e)
            logger.warning(f"Pledges: NSE refused {symbol}: {e}")
            if refusals >= MAX_REFUSALS:
                result["stopped"] = True
                logger.warning(f"Pledges: NSE refused {refusals} stocks in a row, so the rest wait for the next run")
                break
        except Exception as e:
            result["failed"][symbol] = str(e) or type(e).__name__
            logger.warning(f"Pledges: could not read {symbol}: {e}")
        _pause()
    return result
