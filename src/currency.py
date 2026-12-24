"""Listing currencies, their signs, and rates to rupees for the market-cap cutoff."""

from typing import Any, Optional

import pandas as pd
import yfinance as yf

from src.config import get_logger
from src.models import YahooRateLimited, call_yahoo

logger = get_logger(__name__)

SIGNS = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥"}
_RATES: dict[str, Optional[float]] = {}  # rupees per unit, fetched once per process


def listing_currency(symbol: str, currency: Any = None) -> str:
    """The currency a stock trades in: Yahoo's when saved, else from the symbol (.NS/.BO INR, else USD)."""
    if isinstance(currency, str) and currency.strip():
        return currency.strip().upper()
    return "INR" if str(symbol).upper().endswith((".NS", ".BO")) else "USD"


def currency_sign(symbol: str, currency: Any = None) -> str:
    code = listing_currency(symbol, currency)
    return SIGNS.get(code, f"{code} ")


def _fetch_rate(code: str) -> Optional[float]:
    history = call_yahoo(lambda: yf.Ticker(f"{code}INR=X").history(period="5d"), f"the {code} to INR rate")
    closes = pd.to_numeric(history["Close"], errors="coerce").dropna() if history is not None and not history.empty else []
    return float(closes.iloc[-1]) if len(closes) else None


def inr_rate(currency: str) -> Optional[float]:
    """Rupees per unit of ``currency``, or None when Yahoo has no rate."""
    code = currency.strip().upper()
    if code == "INR":
        return 1.0
    if code not in _RATES:
        try:
            _RATES[code] = _fetch_rate(code)
        except YahooRateLimited:
            raise
        except Exception as e:
            logger.warning(f"No {code} to INR rate: {e}")
            _RATES[code] = None
    return _RATES[code]
