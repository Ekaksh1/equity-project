"""
YFinance Data Module

This module provides data models and analysis tools for equity market data
retrieved from Yahoo Finance.

Modules:
    equities: Pydantic models for equity ticker data
    fundamentals: Financial analysis and Piotroski F-Score calculations
"""

__version__ = "1.0.0"
__author__ = "Equity Analysis Team"

from .equities import EquityTicker
from .fundamentals import FundamentalAnalysis

__all__ = ["EquityTicker", "FundamentalAnalysis"]
