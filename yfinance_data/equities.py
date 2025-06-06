from typing import Optional

import pandas as pd
import yfinance as yf
from pydantic import BaseModel, Field


class EquityTicker(BaseModel):
    symbol: str = Field(..., description="The stock symbol for the ticker")
    name: Optional[str] = Field(
        None, description="The name of the company associated with the ticker"
    )
    industry: Optional[str] = Field(
        None, description="The industry of the company associated with the ticker"
    )
    sector: Optional[str] = Field(
        None, description="The sector of the company associated with the ticker"
    )
    market_capitalization: Optional[float] = Field(
        0,
        description="The market capitalization of the company associated with the ticker",
    )

    def __init__(self, symbol: str):
        super().__init__(symbol=symbol)
        self.get_info()

    @property
    def full_symbol(self) -> str:
        if self.symbol.endswith(".NS"):
            return self.symbol
        return f"{self.symbol}.NS"

    def get_info(self) -> None:
        """Fetches the market capitalization for the ticker."""
        try:
            ticker = yf.Ticker(self.full_symbol)
            ticker_info = ticker.info
            self.name = (
                ticker_info.get("longName", self.name) if not self.name else self.name
            )
            self.industry = (
                ticker_info.get("industry", self.industry)
                if not self.industry
                else self.industry
            )
            self.sector = (
                ticker_info.get("sector", self.sector)
                if not self.sector
                else self.sector
            )
            self.market_capitalization = (
                ticker_info.get("marketCap", self.market_capitalization)
                if not self.market_capitalization
                else self.market_capitalization
            )
        except Exception:
            print(f"Error fetching data for {self.symbol}. Please check the symbol.")

    def get_balance_sheet(self) -> pd.DataFrame:
        """Fetches the balance sheet data for the ticker."""
        ticker = yf.Ticker(self.full_symbol)
        return ticker.balance_sheet

    def get_income_statement(self) -> pd.DataFrame:
        """Fetches the income statement data for the ticker."""
        ticker = yf.Ticker(self.full_symbol)
        if not self.name:
            ticker_info = ticker.info
            self.name = ticker_info.get("longName", "Unknown Company")
        else:
            ticker_info = {"longName": self.name}
        return ticker.financials

    def get_cash_flow(self) -> pd.DataFrame:
        """Fetches the cash flow statement data for the ticker."""
        ticker = yf.Ticker(self.full_symbol)
        return ticker.cashflow
