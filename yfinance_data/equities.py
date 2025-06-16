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

    @staticmethod
    def get_latest_year() -> int:
        ticker = EquityTicker(symbol="RELIANCE.NS")
        balance_sheet = ticker.get_balance_sheet()

        # get the first column for latest year
        latest_year = balance_sheet.columns[0] if not balance_sheet.empty else None
        if latest_year is None:
            raise ValueError("No balance sheet data available for symbol:")

        # convert timestamp to year
        if isinstance(latest_year, str):
            latest_year = pd.to_datetime(latest_year).year
        elif isinstance(latest_year, pd.Timestamp):
            latest_year = latest_year.year
        else:
            raise ValueError("Unexpected type for latest_year:", type(latest_year))

        return latest_year

    def get_historical_data(self, years_ago: int = 1) -> pd.DataFrame:
        """Fetches historical data for the ticker."""
        ticker = yf.Ticker(self.full_symbol)
        end_date = pd.Timestamp.now()
        start_date = end_date - pd.DateOffset(years=years_ago)
        historical_data = ticker.history(start=start_date, end=end_date)
        return historical_data
