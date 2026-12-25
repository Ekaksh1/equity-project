"""The Altman Z''-Score: a second opinion on how thin a company's financial cushion is.

This is Altman's version for non-manufacturers and emerging markets. Below WEAK_BELOW a
company looks like those that went on to fail. It is a caution to check the debt, not a
forecast: Yahoo has too few years of statements to backtest it.
"""

import re
from typing import Any, Optional

import pandas as pd

WEAK_BELOW = 1.1
# Lenders have no working capital in this sense; power and property companies carry heavy,
# steady debt by design, so a low score says little about them.
SKIPPED_SECTORS = ("Financial Services", "Utilities", "Real Estate")
# Yahoo gives Indian property and infrastructure trusts no sector, only a name.
_TRUST = re.compile(r"\bREIT\b|\bInvIT\b|\b(?:Real Estate|Infrastructure) Trust\b", re.IGNORECASE)
SHEET_ROWS = ("Current Assets", "Current Liabilities", "Retained Earnings", "Total Assets",
              "Total Liabilities Net Minority Interest", "Stockholders Equity")


def applies(sector: Any, name: Any) -> bool:
    """False for financial, power and property companies and for property trusts."""
    return sector not in SKIPPED_SECTORS and not (isinstance(name, str) and _TRUST.search(name))


def z_score(statements: dict[str, Any]) -> Optional[float]:
    """The score from the latest year, or None when any figure for that same year is missing."""
    income, sheet = statements.get("financials"), statements.get("balance_sheet")
    if income is None or income.empty or sheet is None or sheet.empty:
        return None
    year = income.columns[0]
    if year not in sheet.columns or "EBIT" not in income.index or not set(SHEET_ROWS) <= set(sheet.index):
        return None
    values = [income.loc["EBIT", year], *(sheet.loc[row, year] for row in SHEET_ROWS)]
    if any(pd.isna(v) for v in values):
        return None
    ebit, current, dues, retained, assets, liabilities, equity = map(float, values)
    if assets <= 0 or liabilities <= 0:
        return None
    return (6.56 * (current - dues) + 3.26 * retained + 6.72 * ebit) / assets + 1.05 * equity / liabilities
