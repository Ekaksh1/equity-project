"""
Fundamental Analysis Module

This module provides financial analysis tools including Piotroski F-Score calculations
for equity evaluation based on fundamental metrics.
"""

import logging
from datetime import datetime
from typing import Any, Optional

import yfinance as yf
from pydantic import BaseModel

logger = logging.getLogger(__name__)


class FundamentalAnalysis(BaseModel):
    """
    Fundamental analysis calculator with focus on Piotroski F-Score.

    The Piotroski F-Score is a number between 0-9 that reflects nine criteria used
    to determine the strength of a firm's financial position. It's used to identify
    the best value stocks (nine being the best).

    Our implementation uses weighted scoring:
    - Profitability (50% weight): ROA, Operating Cash Flow, Change in ROA, Accruals
    - Leverage (30% weight): Debt ratio, Current ratio, Shares outstanding
    - Efficiency (20% weight): Gross margin, Asset turnover
    """

    symbol: str
    financial_data: dict[str, Any] = {}
    f_score: Optional[float] = None
    score_breakdown: dict[str, float] = {}

    def __init__(self, symbol: str, **data):
        """
        Initialize fundamental analysis for a given symbol.

        Args:
            symbol: Stock ticker symbol
            **data: Optional pre-computed data
        """
        super().__init__(symbol=symbol, **data)
        if not self.financial_data:
            self.financial_data = self._fetch_financial_data(symbol)
        if self.f_score is None:
            self._calculate_f_score()

    def _fetch_financial_data(self, symbol: str) -> dict[str, Any]:
        """
        Fetch financial data from Yahoo Finance.

        Args:
            symbol: Stock ticker symbol

        Returns:
            Dictionary containing financial data
        """
        try:
            yahoo_symbol = symbol if ".NS" in symbol else f"{symbol}.NS"
            ticker = yf.Ticker(yahoo_symbol)

            # Get financial statements
            financials = ticker.financials
            balance_sheet = ticker.balance_sheet
            cash_flow = ticker.cashflow

            return {
                "financials": financials,
                "balance_sheet": balance_sheet,
                "cash_flow": cash_flow,
                "info": ticker.info,
            }

        except Exception as e:
            logger.error(f"Error fetching financial data for {symbol}: {e}")
            return {}

    def _calculate_f_score(self) -> None:
        """Calculate the weighted Piotroski F-Score."""
        try:
            if not self.financial_data:
                self.f_score = 0.0
                return

            profitability_score = self._calculate_profitability_score()
            leverage_score = self._calculate_leverage_score()
            efficiency_score = self._calculate_efficiency_score()

            # Weighted scoring: Profitability 50%, Leverage 30%, Efficiency 20%
            weighted_score = (
                profitability_score * 0.5 + leverage_score * 0.3 + efficiency_score * 0.2
            )

            # Scale to 0-100
            self.f_score = min(100.0, max(0.0, weighted_score * 100 / 9))

            self.score_breakdown = {
                "profitability": profitability_score,
                "leverage": leverage_score,
                "efficiency": efficiency_score,
                "weighted_total": self.f_score,
            }

        except Exception as e:
            logger.error(f"Error calculating F-score for {self.symbol}: {e}")
            self.f_score = 0.0

    def _calculate_profitability_score(self) -> float:
        """
        Calculate profitability component of F-Score.

        Criteria:
        1. Return on Assets (ROA) > 0
        2. Operating Cash Flow > 0
        3. Change in ROA (current vs previous year) > 0
        4. Accruals quality (Operating CF > Net Income)

        Returns:
            Score from 0-4
        """
        score = 0.0

        try:
            financials = self.financial_data.get("financials")
            cash_flow = self.financial_data.get("cash_flow")
            balance_sheet = self.financial_data.get("balance_sheet")

            if financials is None or cash_flow is None or balance_sheet is None:
                return score

            # Get most recent data (first column is usually most recent)
            if len(financials.columns) >= 1:
                recent_financials = financials.iloc[:, 0]
                net_income = recent_financials.get("Net Income", 0)

                # ROA calculation: Net Income / Total Assets
                if len(balance_sheet.columns) >= 1:
                    recent_balance = balance_sheet.iloc[:, 0]
                    total_assets = recent_balance.get("Total Assets")

                    if total_assets and total_assets > 0 and net_income:
                        roa = net_income / total_assets
                        if roa > 0:
                            score += 1

                        # Change in ROA (if we have previous year data)
                        if len(financials.columns) >= 2 and len(balance_sheet.columns) >= 2:
                            prev_financials = financials.iloc[:, 1]
                            prev_balance = balance_sheet.iloc[:, 1]
                            prev_net_income = prev_financials.get("Net Income", 0)
                            prev_total_assets = prev_balance.get("Total Assets")

                            if prev_total_assets and prev_total_assets > 0 and prev_net_income:
                                prev_roa = prev_net_income / prev_total_assets
                                if roa > prev_roa:
                                    score += 1

                # Operating Cash Flow > 0
                if len(cash_flow.columns) >= 1:
                    recent_cf = cash_flow.iloc[:, 0]
                    operating_cf = recent_cf.get("Operating Cash Flow", 0)

                    if operating_cf and operating_cf > 0:
                        score += 1

                        # Accruals quality: Operating CF > Net Income
                        if net_income and operating_cf > net_income:
                            score += 1

        except Exception as e:
            logger.error(f"Error calculating profitability score: {e}")

        return score

    def _calculate_leverage_score(self) -> float:
        """
        Calculate leverage component of F-Score.

        Criteria:
        1. Decrease in long-term debt ratio
        2. Increase in current ratio
        3. No new equity issued (shares outstanding decreased or same)

        Returns:
            Score from 0-3
        """
        score = 0.0

        try:
            balance_sheet = self.financial_data.get("balance_sheet")

            if balance_sheet is None or len(balance_sheet.columns) < 2:
                return score

            recent_balance = balance_sheet.iloc[:, 0]
            prev_balance = balance_sheet.iloc[:, 1]

            # Long-term debt ratio
            recent_lt_debt = recent_balance.get("Long Term Debt", 0) or 0
            prev_lt_debt = prev_balance.get("Long Term Debt", 0) or 0
            recent_assets = recent_balance.get("Total Assets", 1)
            prev_assets = prev_balance.get("Total Assets", 1)

            if recent_assets and prev_assets:
                recent_debt_ratio = recent_lt_debt / recent_assets
                prev_debt_ratio = prev_lt_debt / prev_assets

                if recent_debt_ratio < prev_debt_ratio:
                    score += 1

            # Current ratio improvement
            recent_current_assets = recent_balance.get("Current Assets", 0) or 0
            recent_current_liab = recent_balance.get("Current Liabilities", 1) or 1
            prev_current_assets = prev_balance.get("Current Assets", 0) or 0
            prev_current_liab = prev_balance.get("Current Liabilities", 1) or 1

            recent_current_ratio = recent_current_assets / recent_current_liab
            prev_current_ratio = prev_current_assets / prev_current_liab

            if recent_current_ratio > prev_current_ratio:
                score += 1

            # Share count (no new equity issued)
            recent_shares = recent_balance.get("Ordinary Shares Number", 0)
            prev_shares = prev_balance.get("Ordinary Shares Number", 0)

            if recent_shares and prev_shares and recent_shares <= prev_shares:
                score += 1

        except Exception as e:
            logger.error(f"Error calculating leverage score: {e}")

        return score

    def _calculate_efficiency_score(self) -> float:
        """
        Calculate efficiency component of F-Score.

        Criteria:
        1. Increase in gross margin
        2. Increase in asset turnover ratio

        Returns:
            Score from 0-2
        """
        score = 0.0

        try:
            financials = self.financial_data.get("financials")
            balance_sheet = self.financial_data.get("balance_sheet")

            if (
                financials is None
                or balance_sheet is None
                or len(financials.columns) < 2
                or len(balance_sheet.columns) < 2
            ):
                return score

            recent_financials = financials.iloc[:, 0]
            prev_financials = financials.iloc[:, 1]
            recent_balance = balance_sheet.iloc[:, 0]
            prev_balance = balance_sheet.iloc[:, 1]

            # Gross margin improvement
            recent_revenue = recent_financials.get("Total Revenue", 0) or 0
            recent_cogs = recent_financials.get("Cost Of Revenue", 0) or 0
            prev_revenue = prev_financials.get("Total Revenue", 0) or 0
            prev_cogs = prev_financials.get("Cost Of Revenue", 0) or 0

            if recent_revenue > 0 and prev_revenue > 0:
                recent_gross_margin = (recent_revenue - recent_cogs) / recent_revenue
                prev_gross_margin = (prev_revenue - prev_cogs) / prev_revenue

                if recent_gross_margin > prev_gross_margin:
                    score += 1

            # Asset turnover improvement
            recent_assets = recent_balance.get("Total Assets", 1) or 1
            prev_assets = prev_balance.get("Total Assets", 1) or 1

            recent_turnover = recent_revenue / recent_assets
            prev_turnover = prev_revenue / prev_assets

            if recent_turnover > prev_turnover:
                score += 1

        except Exception as e:
            logger.error(f"Error calculating efficiency score: {e}")

        return score

    def get_analysis_summary(self) -> dict[str, Any]:
        """
        Get a summary of the fundamental analysis.

        Returns:
            Dictionary containing analysis summary
        """
        return {
            "symbol": self.symbol,
            "f_score": self.f_score,
            "score_breakdown": self.score_breakdown,
            "analysis_date": datetime.now().isoformat(),
            "interpretation": self._interpret_score(),
        }

    def _interpret_score(self) -> str:
        """
        Provide interpretation of the F-Score.

        Returns:
            String interpretation of the score
        """
        if self.f_score is None:
            return "Unable to calculate score - insufficient data"
        elif self.f_score >= 70:
            return "Strong financial position - High quality stock"
        elif self.f_score >= 50:
            return "Good financial position - Above average quality"
        elif self.f_score >= 30:
            return "Average financial position - Moderate quality"
        else:
            return "Weak financial position - Below average quality"
