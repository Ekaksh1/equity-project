from datetime import datetime
import time
from functools import lru_cache
from typing import Any, Optional

import pandas as pd
import yfinance as yf

from src.config import FILE_DIR, get_logger
from src.utils import api_rate_limiter, validate_stock_symbol

logger = get_logger(__name__)

OHLCV_CACHE_TTL_SECONDS: int = 86400
# Yahoo has used both names for the revenue row, so accept either.
REVENUE_ROWS: tuple[str, ...] = ("Total Revenue", "Operating Revenue")


def _to_number(val: Any, default: float = 0.0) -> float:
    if val is None or pd.isna(val):
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


class EquityTicker:
    def __init__(
        self,
        symbol: str,
        name: Optional[str] = None,
        sector: Optional[str] = None,
        industry: Optional[str] = None,
        market_capitalization: Optional[int] = None,
        current_price: Optional[float] = None,
        volume: Optional[int] = None,
        pe_ratio: Optional[float] = None,
        dividend_yield: Optional[float] = None,
        beta: Optional[float] = None,
        updated_at: Optional[datetime] = None,
        fetch: bool = True,
    ):
        if not symbol:
            raise ValueError("Symbol cannot be empty")
        symbol = symbol.strip().upper()
        if not validate_stock_symbol(symbol):
            raise ValueError(f"Invalid or unsafe stock symbol: {symbol}")
        self.symbol = symbol
        self.name = name
        self.sector = sector
        self.industry = industry
        self.market_capitalization = market_capitalization
        self.current_price = current_price
        self.volume = volume
        self.pe_ratio = pe_ratio
        self.dividend_yield = dividend_yield
        self.beta = beta
        self.updated_at = updated_at or datetime.now()
        self.fetch_error: Optional[str] = None
        if fetch and self.name is None and self.sector is None and self.industry is None:
            self._fetch_data()

    def _fetch_data(self) -> None:
        try:
            api_rate_limiter.wait_if_needed()
            ticker = yf.Ticker(self.symbol)
            info = getattr(ticker, "get_info", None) or getattr(ticker, "info", None)
            info = info() if callable(info) else info
            if not info:
                self.fetch_error = "Yahoo returned no data"
                logger.warning(f"No data found for symbol: {self.symbol}")
                return
            self.name = info.get("longName") or info.get("shortName")
            self.sector = info.get("sector")
            self.industry = info.get("industry")
            self.market_capitalization = info.get("marketCap")
            self.current_price = info.get("currentPrice") or info.get("previousClose")
            self.volume = info.get("volume")
            self.pe_ratio = info.get("trailingPE")
            self.dividend_yield = info.get("dividendYield")
            self.beta = info.get("beta")
            self.updated_at = datetime.now()
            if self.name is None and self.market_capitalization is None and self.current_price is None:
                self.fetch_error = "Yahoo returned no company data (check the symbol)"
                logger.warning(f"No company data for symbol: {self.symbol}")
        except (KeyError, ValueError) as e:
            self.fetch_error = str(e) or type(e).__name__
            logger.warning(f"Incomplete data for {self.symbol}: {e}")
        except Exception as e:
            self.fetch_error = str(e) or type(e).__name__
            logger.error(f"Error fetching data for {self.symbol}: {e}")

    def get_historical_data(self, years_ago: int = 1) -> pd.DataFrame:
        # Pickle keeps the DatetimeIndex and dtypes and needs no extra dependency
        # (parquet would require pyarrow/fastparquet, which aren't installed).
        cache_dir = FILE_DIR / "ohlcv_cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        cache_file = cache_dir / f"{self.symbol}_{years_ago}y.pkl"
        try:
            if cache_file.exists() and (time.time() - cache_file.stat().st_mtime) < OHLCV_CACHE_TTL_SECONDS:
                return pd.read_pickle(cache_file)
        except Exception as e:
            logger.warning(f"Ignoring unreadable OHLCV cache for {self.symbol}: {e}")
        try:
            api_rate_limiter.wait_if_needed()
            ticker = yf.Ticker(self.symbol)
            hist = ticker.history(period=f"{years_ago}y")
            if hist is None:
                hist = pd.DataFrame()
            if not hist.empty:
                try:
                    hist.to_pickle(cache_file)
                except Exception as e:
                    logger.warning(f"Could not write OHLCV cache for {self.symbol}: {e}")
            return hist
        except Exception as e:
            logger.error(f"Error fetching historical data for {self.symbol}: {e}")
            return pd.DataFrame()

    def is_valid(self) -> bool:
        return bool(self.symbol and validate_stock_symbol(self.symbol))

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "name": self.name,
            "sector": self.sector,
            "industry": self.industry,
            "market_capitalization": self.market_capitalization,
            "current_price": self.current_price,
            "volume": self.volume,
            "pe_ratio": self.pe_ratio,
            "dividend_yield": self.dividend_yield,
            "beta": self.beta,
            "updated_at": self.updated_at,
        }


class FundamentalAnalysis:
    def __init__(self, symbol: str, financial_data: Optional[dict[str, Any]] = None):
        if not symbol:
            raise ValueError("Symbol cannot be empty")
        self.symbol = symbol
        self.financial_data = financial_data
        self.score_breakdown: dict[str, float] = {}
        self.f_score: Optional[float] = None
        if self.financial_data is None:
            self.financial_data = self._fetch_financial_data(symbol)
        self._calculate_f_score()

    @staticmethod
    @lru_cache(maxsize=32)
    def _fetch_financial_data(symbol: str) -> dict[str, Any]:
        try:
            api_rate_limiter.wait_if_needed()
            ticker = yf.Ticker(symbol)
            financials = ticker.financials
            balance_sheet = ticker.balance_sheet
            cash_flow = ticker.cashflow
            if financials.empty or balance_sheet.empty or cash_flow.empty:
                raise ValueError(f"Incomplete financial data for {symbol}")
            return {
                "financials": financials,
                "balance_sheet": balance_sheet,
                "cash_flow": cash_flow,
            }
        except Exception as e:
            logger.error(f"Error fetching financial data for {symbol}: {e}")
            raise

    def _calculate_f_score(self) -> None:
        try:
            if not self.financial_data:
                self.f_score = 0.0
                return
            profitability = self._calc_profitability()
            leverage = self._calc_leverage()
            efficiency = self._calc_efficiency()
            # Max raw scores: profitability=4 (50%), leverage=3 (30%), efficiency=2 (20%)
            weighted = (profitability / 4.0) * 50.0 + (leverage / 3.0) * 30.0 + (efficiency / 2.0) * 20.0
            self.f_score = round(min(100.0, max(0.0, weighted)), 2)
            self.score_breakdown = {
                "profitability": profitability,
                "leverage": leverage,
                "efficiency": efficiency,
                "weighted_total": self.f_score,
            }
        except Exception as e:
            logger.error(f"Error calculating F-score for {self.symbol}: {e}")
            self.f_score = 0.0

    @staticmethod
    def _match_period_column(df: pd.DataFrame, ref_col: Any, position: int) -> Any:
        if df is None or df.empty or df.columns.size == 0:
            return None
        if ref_col in df.columns:
            return ref_col
        try:
            ref_dt = pd.to_datetime(ref_col)
            best_col = None
            best_diff = None
            for col in df.columns:
                try:
                    col_dt = pd.to_datetime(col)
                except Exception:
                    continue
                if col_dt.year == ref_dt.year:
                    diff = abs((col_dt - ref_dt).days)
                    if best_diff is None or diff < best_diff:
                        best_diff = diff
                        best_col = col
            if best_col is not None:
                return best_col
        except Exception:
            pass
        if 0 <= position < df.columns.size:
            return df.columns[position]
        return None

    @staticmethod
    def _find_row(df: pd.DataFrame, names: tuple[str, ...], columns: list[Any]) -> Optional[str]:
        """Return the first row name with a value in every given column, so years stay comparable."""
        for name in names:
            if name in df.index and df.loc[name, columns].notna().all():
                return name
        return None

    def _calc_profitability(self) -> float:
        score = 0.0
        try:
            financials = self.financial_data.get("financials")
            cash_flow = self.financial_data.get("cash_flow")
            balance_sheet = self.financial_data.get("balance_sheet")
            if financials is None or cash_flow is None or balance_sheet is None:
                return score
            if financials.empty or balance_sheet.empty:
                return score

            fin_recent = financials.columns[0]
            bs_recent = self._match_period_column(balance_sheet, fin_recent, 0)
            net_income = _to_number(financials[fin_recent].get("Net Income"))

            if bs_recent is not None:
                total_assets = _to_number(balance_sheet[bs_recent].get("Total Assets"))
                if total_assets > 0:
                    roa = net_income / total_assets
                    if roa > 0:
                        score += 1
                    if financials.columns.size >= 2 and balance_sheet.columns.size >= 2:
                        fin_prev = financials.columns[1]
                        bs_prev = self._match_period_column(balance_sheet, fin_prev, 1)
                        if bs_prev is not None and bs_prev != bs_recent:
                            prev_net_income = _to_number(financials[fin_prev].get("Net Income"))
                            prev_total_assets = _to_number(balance_sheet[bs_prev].get("Total Assets"))
                            if prev_total_assets > 0 and roa > (prev_net_income / prev_total_assets):
                                score += 1

            if not cash_flow.empty:
                cf_recent = self._match_period_column(cash_flow, fin_recent, 0)
                if cf_recent is not None:
                    operating_cf = _to_number(cash_flow[cf_recent].get("Operating Cash Flow"))
                    if operating_cf > 0:
                        score += 1
                        if operating_cf > net_income:
                            score += 1
        except Exception as e:
            logger.error(f"Error calculating profitability score for {self.symbol}: {e}")
        return score

    def _calc_leverage(self) -> float:
        score = 0.0
        try:
            balance_sheet = self.financial_data.get("balance_sheet")
            if balance_sheet is None or balance_sheet.empty or balance_sheet.columns.size < 2:
                return score
            recent_balance = balance_sheet[balance_sheet.columns[0]]
            prev_balance = balance_sheet[balance_sheet.columns[1]]

            recent_lt_debt = _to_number(recent_balance.get("Long Term Debt"))
            prev_lt_debt = _to_number(prev_balance.get("Long Term Debt"))
            recent_assets = _to_number(recent_balance.get("Total Assets"))
            prev_assets = _to_number(prev_balance.get("Total Assets"))
            if recent_assets > 0 and prev_assets > 0:
                if (recent_lt_debt / recent_assets) < (prev_lt_debt / prev_assets):
                    score += 1

            recent_ca = _to_number(recent_balance.get("Current Assets"))
            recent_cl = _to_number(recent_balance.get("Current Liabilities"))
            prev_ca = _to_number(prev_balance.get("Current Assets"))
            prev_cl = _to_number(prev_balance.get("Current Liabilities"))
            recent_cr = (recent_ca / recent_cl) if recent_cl > 0 else 0.0
            prev_cr = (prev_ca / prev_cl) if prev_cl > 0 else 0.0
            if recent_cr > prev_cr:
                score += 1

            recent_shares = recent_balance.get("Ordinary Shares Number")
            prev_shares = prev_balance.get("Ordinary Shares Number")
            if recent_shares is not None and prev_shares is not None and not pd.isna(recent_shares) and not pd.isna(prev_shares):
                if float(recent_shares) <= float(prev_shares):
                    score += 1
        except Exception as e:
            logger.error(f"Error calculating leverage score for {self.symbol}: {e}")
        return score

    def _calc_efficiency(self) -> float:
        score = 0.0
        try:
            financials = self.financial_data.get("financials")
            balance_sheet = self.financial_data.get("balance_sheet")
            if (
                financials is None
                or balance_sheet is None
                or financials.empty
                or balance_sheet.empty
                or financials.columns.size < 2
                or balance_sheet.columns.size < 2
            ):
                return score
            fin_recent = financials.columns[0]
            fin_prev = financials.columns[1]
            bs_recent = self._match_period_column(balance_sheet, fin_recent, 0)
            bs_prev = self._match_period_column(balance_sheet, fin_prev, 1)
            if bs_recent is None or bs_prev is None or bs_recent == bs_prev:
                return score

            revenue_row = self._find_row(financials, REVENUE_ROWS, [fin_recent, fin_prev])
            if revenue_row is None:
                logger.warning(f"No revenue row for {self.symbol}; efficiency cannot be scored")
                return score
            recent_revenue = _to_number(financials[fin_recent].get(revenue_row))
            recent_cogs = _to_number(financials[fin_recent].get("Cost Of Revenue"))
            prev_revenue = _to_number(financials[fin_prev].get(revenue_row))
            prev_cogs = _to_number(financials[fin_prev].get("Cost Of Revenue"))
            if recent_revenue > 0 and prev_revenue > 0:
                if ((recent_revenue - recent_cogs) / recent_revenue) > ((prev_revenue - prev_cogs) / prev_revenue):
                    score += 1

            recent_assets = _to_number(balance_sheet[bs_recent].get("Total Assets"))
            prev_assets = _to_number(balance_sheet[bs_prev].get("Total Assets"))
            recent_turnover = (recent_revenue / recent_assets) if recent_assets > 0 else 0.0
            prev_turnover = (prev_revenue / prev_assets) if prev_assets > 0 else 0.0
            if recent_turnover > prev_turnover:
                score += 1
        except Exception as e:
            logger.error(f"Error calculating efficiency score for {self.symbol}: {e}")
        return score

    def get_analysis_summary(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "f_score": self.f_score,
            "score_breakdown": self.score_breakdown,
            "analysis_date": datetime.now().isoformat(),
            "interpretation": self._interpret_score(),
        }

    def _interpret_score(self) -> str:
        if self.f_score is None:
            return "Unable to calculate score"
        if self.f_score >= 70:
            return "Strong financial position"
        if self.f_score >= 50:
            return "Good financial position"
        if self.f_score >= 30:
            return "Average financial position"
        return "Weak financial position"

    def get_traditional_f_score(self) -> int:
        try:
            return int(self._calc_profitability() + self._calc_leverage() + self._calc_efficiency())
        except Exception:
            return 0
