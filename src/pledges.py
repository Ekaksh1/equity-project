"""Promoter pledges, read from the quarterly shareholding filings companies send NSE.

Promoters who pledge their shares against loans can be forced to sell when the price falls,
so a high pledge is a risk flag. It never changes the F-Score or the main pick.

Each filing is an XBRL file. Newer ones give shares pledged; older ones (before about 2023)
give shares "pledged or otherwise encumbered", which is a little broader (``kind``).
"""

import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Optional

HIGH_AT = 0.25  # a pledged share of promoter holdings at or above this is called high
DUE_DAYS = 95  # companies file each quarter; look for a new filing once the newest stored is older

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
        return None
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


def is_due(latest: Optional[date], today: date) -> bool:
    """Whether to look for a newer filing: none stored yet, or the newest is over DUE_DAYS old."""
    return latest is None or today - latest > timedelta(days=DUE_DAYS)
