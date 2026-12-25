"""How close a stock trades to its 52-week high.

In India, nearness to the 52-week high gave a steadier extra return than plain momentum
(SSRN 4587697, 2004-2023), so a stock within ``within`` of its high is marked "near".
"""

from dataclasses import dataclass
from typing import Optional

import pandas as pd

YEAR_SESSIONS = 252  # NSE trading days in a year
MIN_SESSIONS = 200  # with less history, the "52-week" high would mislead
NEAR_WITHIN = 0.10  # within 10% of the high


@dataclass(frozen=True)
class High52:
    high: float  # highest price of the last year (the day's high where known)
    close: float  # latest close
    below: float  # how far the close is under the high, 0.05 = 5%
    near: bool


def measure(hist: Optional[pd.DataFrame], within: float = NEAR_WITHIN) -> Optional[High52]:
    """The 52-week high from daily prices (``Close``, and ``High`` if present), or None."""
    if hist is None or hist.empty or "Close" not in hist.columns:
        return None
    year = hist.iloc[-YEAR_SESSIONS:]
    closes = pd.to_numeric(year["Close"], errors="coerce").dropna()
    if len(closes) < MIN_SESSIONS:
        return None
    tops = pd.to_numeric(year["High"], errors="coerce") if "High" in year.columns else closes
    high = float(pd.concat([tops, closes]).max())
    close = float(closes.iloc[-1])
    if high <= 0:
        return None
    below = max(0.0, 1 - close / high)
    return High52(high=high, close=close, below=below, near=below <= within + 1e-9)


def near_flags(hist: pd.DataFrame, within: float = NEAR_WITHIN) -> pd.Series:
    """For every day, whether ``measure`` would call the stock near its high that day."""
    closes = pd.to_numeric(hist["Close"], errors="coerce")
    tops = pd.to_numeric(hist["High"], errors="coerce") if "High" in hist.columns else closes
    high = pd.concat([tops, closes], axis=1).max(axis=1).rolling(YEAR_SESSIONS, min_periods=1).max()
    return (1 - closes.ffill() / high <= within + 1e-9) & year_known(hist)


def year_known(hist: pd.DataFrame) -> pd.Series:
    """For every day, whether there is enough history for a 52-week high."""
    closes = pd.to_numeric(hist["Close"], errors="coerce")
    return closes.rolling(YEAR_SESSIONS, min_periods=1).count() >= MIN_SESSIONS
