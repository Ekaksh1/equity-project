"""
Equity Data Models

Pydantic models for handling equity ticker information from Yahoo Finance.
"""

import logging
from datetime import datetime
from typing import Any, Optional

import yfinance as yf
from pydantic import BaseModel, Field, validator

logger = logging.getLogger(__name__)


class EquityTicker(BaseModel):
    """
    Pydantic model for equity ticker data from Yahoo Finance.

    Attributes:
        symbol: Stock ticker symbol
        name: Company name
        sector: Business sector
        industry: Industry classification
        market_capitalization: Market cap in currency units
        current_price: Current stock price
        volume: Trading volume
        pe_ratio: Price-to-earnings ratio
        dividend_yield: Dividend yield percentage
        beta: Stock beta (volatility measure)
        updated_at: Last update timestamp
    """

    symbol: str = Field(..., description="Stock ticker symbol")
    name: Optional[str] = Field(None, description="Company name")
    sector: Optional[str] = Field(None, description="Business sector")
    industry: Optional[str] = Field(None, description="Industry classification")
    market_capitalization: Optional[float] = Field(None, description="Market cap")
    current_price: Optional[float] = Field(None, description="Current stock price")
    volume: Optional[int] = Field(None, description="Trading volume")
    pe_ratio: Optional[float] = Field(None, description="Price-to-earnings ratio")
    dividend_yield: Optional[float] = Field(None, description="Dividend yield %")
    beta: Optional[float] = Field(None, description="Stock beta")
    updated_at: datetime = Field(default_factory=datetime.now)

    @validator("symbol")
    def symbol_must_be_valid(cls, v):
        if not v or not v.strip():
            raise ValueError("Symbol cannot be empty")
        return v.strip().upper()

    def __init__(self, symbol: str, **data):
        """
        Initialize EquityTicker with symbol and fetch data from Yahoo Finance.

        Args:
            symbol: Stock ticker symbol
            **data: Optional pre-filled data
        """
        # If data is not provided, fetch from yfinance
        if not data:
            data = self._fetch_ticker_data(symbol)

        data["symbol"] = symbol
        super().__init__(**data)

    def _fetch_ticker_data(self, symbol: str) -> dict[str, Any]:
        """
        Fetch ticker data from Yahoo Finance.

        Args:
            symbol: Stock ticker symbol

        Returns:
            Dictionary containing ticker data
        """
        try:
            # Add .NS suffix for Indian stocks if not present
            yahoo_symbol = symbol if ".NS" in symbol else f"{symbol}.NS"

            ticker = yf.Ticker(yahoo_symbol)
            info = ticker.info

            if not info or "symbol" not in info:
                logger.warning(f"No data found for symbol: {symbol}")
                return {}

            return {
                "name": info.get("longName") or info.get("shortName"),
                "sector": info.get("sector"),
                "industry": info.get("industry"),
                "market_capitalization": info.get("marketCap"),
                "current_price": info.get("currentPrice") or info.get("previousClose"),
                "volume": info.get("volume"),
                "pe_ratio": info.get("trailingPE"),
                "dividend_yield": info.get("dividendYield"),
                "beta": info.get("beta"),
            }

        except Exception as e:
            logger.error(f"Error fetching data for {symbol}: {e}")
            return {}

    class Config:
        """Pydantic configuration"""

        json_encoders = {datetime: lambda v: v.isoformat()}
        schema_extra = {
            "example": {
                "symbol": "RELIANCE",
                "name": "Reliance Industries Limited",
                "sector": "Energy",
                "industry": "Oil & Gas Integrated",
                "market_capitalization": 1500000000000,
                "current_price": 2500.50,
                "volume": 1000000,
                "pe_ratio": 25.5,
                "dividend_yield": 0.35,
                "beta": 1.2,
            }
        }
