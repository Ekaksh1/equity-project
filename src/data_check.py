"""Check that Yahoo still sends data in the shape the app reads.

Yahoo changes its data without notice; once it renamed the revenue row and scores quietly
got worse. This downloads one IT company, one manufacturer and one bank, and checks every
field and statement row the app uses. The scheduled run does it once a week; the Pipeline
page and ``run.py --mode check-data`` run it on demand.
"""

import json
from datetime import datetime, timedelta
from typing import Any, Optional

import pandas as pd
import yfinance as yf

from src.config import FILE_DIR, get_logger
from src.models import LONG_TERM_DEBT_ROWS, REVENUE_ROWS, call_yahoo
from src.utils import yahoo_symbol

logger = get_logger(__name__)

CHECK_STOCKS = {"TCS.NS": "IT company", "MARUTI.NS": "manufacturer", "HDFCBANK.NS": "bank"}
BANKS = {"HDFCBANK.NS"}  # banks get no F-Score, so their statements are not checked
INFO_FIELDS = ("longName", "sector", "industry", "marketCap", "trailingPE")
PRICE_FIELDS = ("currentPrice", "previousClose")  # either will do
PRICE_COLUMNS = ("Open", "High", "Low", "Close", "Volume")
# Rows the F-Score and the Altman Z-Score read; a tuple means any one of those names.
STATEMENT_ROWS: dict[str, tuple] = {
    "financials": ("Net Income", "Cost Of Revenue", REVENUE_ROWS, "EBIT"),
    "balance_sheet": ("Total Assets", "Current Assets", "Current Liabilities", "Ordinary Shares Number",
                      LONG_TERM_DEBT_ROWS, "Retained Earnings", "Total Liabilities Net Minority Interest",
                      "Stockholders Equity"),
    "cashflow": ("Operating Cash Flow",),
}
CHECK_EVERY = timedelta(days=7)


def _result_file():
    return FILE_DIR / "data_check.json"


def _missing_rows(frame: pd.DataFrame, rows: tuple) -> list[str]:
    present = set(map(str, frame.index))
    missing = []
    for row in rows:
        names = row if isinstance(row, tuple) else (row,)
        if not present.intersection(names):
            missing.append(" or ".join(names))
    return missing


def check_stock(symbol: str) -> list[str]:
    """Problems with one stock's data; an empty list means all is as expected."""
    ticker = yf.Ticker(yahoo_symbol(symbol))
    problems = []
    info = call_yahoo(ticker.get_info, f"company info for {symbol}") or {}
    missing = [f for f in INFO_FIELDS if info.get(f) in (None, "")]
    if not any(info.get(f) for f in PRICE_FIELDS):
        missing.append(" or ".join(PRICE_FIELDS))
    if missing:
        problems.append(f"company info has no {', '.join(missing)}")
    hist = call_yahoo(lambda: ticker.history(period="1mo"), f"prices for {symbol}")
    if hist is None or hist.empty:
        problems.append("no recent prices")
    else:
        gone = [c for c in PRICE_COLUMNS if c not in hist.columns]
        if gone:
            problems.append(f"prices have no {', '.join(gone)} column")
    if symbol in BANKS:
        return problems
    for statement, rows in STATEMENT_ROWS.items():
        frame = call_yahoo(lambda: getattr(ticker, statement), f"{statement} for {symbol}")  # noqa: B023 - called at once, inside this loop pass
        if frame is None or frame.empty:
            problems.append(f"no {statement.replace('_', ' ')}")
            continue
        if frame.shape[1] < 2:
            problems.append(f"{statement.replace('_', ' ')} has only {frame.shape[1]} year, the F-Score needs two")
        gone = _missing_rows(frame, rows)
        if gone:
            problems.append(f"{statement.replace('_', ' ')} has no {', '.join(gone)} row")
    return problems


def run_check() -> dict[str, Any]:
    """Check every stock in CHECK_STOCKS and save the result."""
    result: dict[str, Any] = {"checked_at": datetime.now().isoformat(timespec="seconds"), "problems": {}}
    for symbol, kind in CHECK_STOCKS.items():
        try:
            problems = check_stock(symbol)
        except Exception as e:
            problems = [f"could not download: {e}"]
        if problems:
            result["problems"][f"{symbol} ({kind})"] = problems
            logger.warning(f"Yahoo data check: {symbol}: {'; '.join(problems)}")
    if not result["problems"]:
        logger.info("Yahoo data check: everything the app reads is still there")
    try:
        FILE_DIR.mkdir(parents=True, exist_ok=True)
        _result_file().write_text(json.dumps(result, indent=2), encoding="utf-8")
    except OSError as e:
        logger.warning(f"Could not save the Yahoo data check: {e}")
    return result


def last_result() -> Optional[dict[str, Any]]:
    try:
        return json.loads(_result_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def check_if_due() -> Optional[dict[str, Any]]:
    """Run the check if the last one is a week old or missing."""
    last = last_result()
    if last:
        try:
            if datetime.now() - datetime.fromisoformat(last["checked_at"]) < CHECK_EVERY:
                return None
        except (KeyError, ValueError):
            pass
    return run_check()


def summary(result: Optional[dict[str, Any]]) -> str:
    if not result:
        return "Not checked yet."
    when = datetime.fromisoformat(result["checked_at"]).strftime("%d %b %Y, %H:%M")
    if not result["problems"]:
        return f"Checked {when}: everything the app reads is still there."
    return f"Checked {when}: Yahoo's data has changed for {len(result['problems'])} of {len(CHECK_STOCKS)} test stocks."
