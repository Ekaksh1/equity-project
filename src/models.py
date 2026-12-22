import time
from datetime import datetime, timedelta
from datetime import time as day_time
from functools import lru_cache
from typing import Any, Optional

import pandas as pd
import yfinance as yf

from src.config import F_SCORE_MIN_KNOWN_SIGNALS, FILE_DIR, get_logger
from src.utils import api_rate_limiter, validate_stock_symbol, yahoo_symbol

logger = get_logger(__name__)

OHLCV_CACHE_TTL_SECONDS: int = 86400
# A day's price bar is final once the exchange has closed and Yahoo has caught up.
# Before that, the last bar holds part of a day, so its volume and close mislead.
DAY_FINAL_AFTER: dict[str, day_time] = {
    "Asia/Kolkata": day_time(16, 0),  # NSE and BSE close at 15:30
    "America/New_York": day_time(16, 30),  # NYSE and Nasdaq close at 16:00
}
DEFAULT_DAY_FINAL_AFTER = day_time(17, 0)
SUFFIX_TIMEZONES: dict[str, str] = {".NS": "Asia/Kolkata", ".BO": "Asia/Kolkata", ".US": "America/New_York"}
# Yahoo has used both names for the revenue row, so accept either.
REVENUE_ROWS: tuple[str, ...] = ("Total Revenue", "Operating Revenue")
# A missing "Long Term Debt" row does not mean debt-free: Yahoo omits it even for
# large borrowers, so fall back to the row that combines debt and leases.
LONG_TERM_DEBT_ROWS: tuple[str, ...] = ("Long Term Debt", "Long Term Debt And Capital Lease Obligation")

# The nine Piotroski signals: name -> (group, weight). Weights add up to 100.
SIGNALS: dict[str, tuple[str, float]] = {
    "Positive ROA": ("profitability", 12.5),
    "Rising ROA": ("profitability", 12.5),
    "Positive cash flow": ("profitability", 12.5),
    "Cash flow above profit": ("profitability", 12.5),
    "Lower debt ratio": ("leverage", 10.0),
    "Higher current ratio": ("leverage", 10.0),
    "No new shares": ("leverage", 10.0),
    "Higher gross margin": ("efficiency", 10.0),
    "Higher asset turnover": ("efficiency", 10.0),
}

# Lenders and insurers have no current ratio or gross margin, and debt is their raw
# material. Other financial companies (exchanges, asset managers) report normally.
NON_APPLICABLE_INDUSTRIES: tuple[str, ...] = ("Banks", "Insurance", "Credit Services", "Mortgage Finance")


def _now(tz: str) -> pd.Timestamp:
    return pd.Timestamp.now(tz=tz)


def _final_after(tz: str) -> day_time:
    return DAY_FINAL_AFTER.get(tz, DEFAULT_DAY_FINAL_AFTER)


def last_final_moment(tz: str) -> pd.Timestamp:
    """The latest time a trading day's bar became final, in the exchange's time zone."""
    now = _now(tz)
    final = _final_after(tz)
    cutoff = now.normalize() + timedelta(hours=final.hour, minutes=final.minute)
    return cutoff if now >= cutoff else cutoff - timedelta(days=1)


def completed_bars(hist: pd.DataFrame) -> pd.DataFrame:
    """Drop today's bar if the exchange's day is not final yet."""
    if hist.empty or not isinstance(hist.index, pd.DatetimeIndex) or hist.index.tz is None:
        return hist
    tz = str(hist.index.tz)
    now = _now(tz)
    if hist.index[-1].date() == now.date() and now.time() < _final_after(tz):
        return hist.iloc[:-1]
    return hist


def _billions(value: Optional[float]) -> Optional[float]:
    return None if value is None else value / 1e9


def f_score_applies(sector: Any, industry: Any) -> bool:
    """Return False for banks, insurers and lenders, which the F-Score does not suit."""
    if isinstance(industry, str) and industry.strip():
        return not industry.startswith(NON_APPLICABLE_INDUSTRIES)
    return sector != "Financial Services"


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
            ticker = yf.Ticker(yahoo_symbol(self.symbol))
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
            if cache_file.exists() and self._cache_is_current(cache_file.stat().st_mtime):
                return completed_bars(pd.read_pickle(cache_file))
        except Exception as e:
            logger.warning(f"Ignoring unreadable OHLCV cache for {self.symbol}: {e}")
        try:
            api_rate_limiter.wait_if_needed()
            ticker = yf.Ticker(yahoo_symbol(self.symbol))
            hist = ticker.history(period=f"{years_ago}y")
            if hist is None:
                hist = pd.DataFrame()
            if not hist.empty:
                try:
                    hist.to_pickle(cache_file)
                except Exception as e:
                    logger.warning(f"Could not write OHLCV cache for {self.symbol}: {e}")
            return completed_bars(hist)
        except Exception as e:
            logger.error(f"Error fetching historical data for {self.symbol}: {e}")
            return pd.DataFrame()

    def _cache_is_current(self, saved_at: float) -> bool:
        """Reuse saved prices for up to a day, but not past the next final daily bar."""
        if time.time() - saved_at >= OHLCV_CACHE_TTL_SECONDS:
            return False
        tz = next((tz for suffix, tz in SUFFIX_TIMEZONES.items() if self.symbol.endswith(suffix)), None)
        return tz is None or saved_at >= last_final_moment(tz).timestamp()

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
        self.signals: dict[str, Optional[bool]] = dict.fromkeys(SIGNALS)  # None = unknown
        self.details: dict[str, str] = {}  # the figures behind each known signal
        self.status: str = "Could not score: no financial data"
        if self.financial_data is None:
            self.financial_data = self._fetch_financial_data(symbol)
        self._calculate_f_score()

    @staticmethod
    @lru_cache(maxsize=32)
    def _fetch_financial_data(symbol: str) -> dict[str, Any]:
        try:
            api_rate_limiter.wait_if_needed()
            ticker = yf.Ticker(yahoo_symbol(symbol))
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
        """Score the known signals only, so missing data neither helps nor hurts.

        The score is the weight of passed signals as a share of the weight of known
        ones (0-100). It stays None when too few signals are known.
        """
        if not self.financial_data:
            return
        try:
            self.signals = self._calc_signals()
        except Exception as e:
            logger.error(f"Error calculating F-score for {self.symbol}: {e}")
            self.status = f"Could not score: {e}"
            return

        known = [name for name, result in self.signals.items() if result is not None]
        passed = [name for name in known if self.signals[name]]
        self.score_breakdown = dict.fromkeys(("profitability", "leverage", "efficiency"), 0)
        for name in passed:
            self.score_breakdown[SIGNALS[name][0]] += 1
        if len(known) < F_SCORE_MIN_KNOWN_SIGNALS:
            self.status = f"Could not score: only {len(known)} of {len(SIGNALS)} signals known"
            return

        known_weight = sum(SIGNALS[name][1] for name in known)
        self.f_score = round(100 * sum(SIGNALS[name][1] for name in passed) / known_weight, 2)
        self.score_breakdown["weighted_total"] = self.f_score
        unknown = len(SIGNALS) - len(known)
        self.status = f"{len(passed)} of {len(known)} passed" + (f", {unknown} unknown" if unknown else "")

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

    @classmethod
    def _two_years(cls, df: pd.DataFrame, names: tuple[str, ...], columns: list[Any]) -> tuple[Optional[float], ...]:
        """Return this year's and last year's value, or (None, None) unless both are known."""
        if None in columns or columns[0] == columns[1]:
            return None, None
        row = cls._find_row(df, names, columns)
        return (None, None) if row is None else tuple(float(df.loc[row, col]) for col in columns)

    @staticmethod
    def _one_year(df: pd.DataFrame, name: str, column: Any) -> Optional[float]:
        if column is None or name not in df.index or pd.isna(df.loc[name, column]):
            return None
        return float(df.loc[name, column])

    def _calc_signals(self) -> dict[str, Optional[bool]]:
        """Work out each signal as True (pass), False (fail) or None (data missing)."""

        def ratio(top: Optional[float], bottom: Optional[float]) -> Optional[float]:
            return None if top is None or bottom is None or bottom <= 0 else top / bottom

        def above(left: Optional[float], right: Optional[float]) -> Optional[bool]:
            return None if left is None or right is None else left > right

        fin, bs, cf = (self.financial_data.get(k) for k in ("financials", "balance_sheet", "cash_flow"))
        fin, bs, cf = (df if df is not None else pd.DataFrame() for df in (fin, bs, cf))
        if fin.empty:
            return dict.fromkeys(SIGNALS)

        fin_cols = [fin.columns[0], fin.columns[1] if fin.columns.size > 1 else None]
        bs_cols = [None if col is None else self._match_period_column(bs, col, i) for i, col in enumerate(fin_cols)]
        cf_col = self._match_period_column(cf, fin_cols[0], 0)

        net_income = self._one_year(fin, "Net Income", fin_cols[0])
        cash = self._one_year(cf, "Operating Cash Flow", cf_col)
        roa = ratio(net_income, self._one_year(bs, "Total Assets", bs_cols[0]))

        assets, assets_prev = self._two_years(bs, ("Total Assets",), bs_cols)
        income, income_prev = self._two_years(fin, ("Net Income",), fin_cols)
        debt, debt_prev = self._two_years(bs, LONG_TERM_DEBT_ROWS, bs_cols)
        current, current_prev = self._two_years(bs, ("Current Assets",), bs_cols)
        dues, dues_prev = self._two_years(bs, ("Current Liabilities",), bs_cols)
        shares, shares_prev = self._two_years(bs, ("Ordinary Shares Number",), bs_cols)
        cost, cost_prev = self._two_years(fin, ("Cost Of Revenue",), fin_cols)
        revenue, revenue_prev = self._two_years(fin, REVENUE_ROWS, fin_cols)
        if revenue is None:
            logger.warning(f"No revenue row for {self.symbol}; efficiency cannot be scored")

        margin = None if cost is None or revenue is None else ratio(revenue - cost, revenue)
        margin_prev = None if cost_prev is None or revenue_prev is None else ratio(revenue_prev - cost_prev, revenue_prev)
        # Reported zero debt in both years cannot fall further, so it counts as a pass.
        debt_free = debt == 0 and debt_prev == 0

        roa_now, roa_prev = ratio(income, assets), ratio(income_prev, assets_prev)
        debt_now, debt_before = ratio(debt, assets), ratio(debt_prev, assets_prev)
        liquid, liquid_prev = ratio(current, dues), ratio(current_prev, dues_prev)
        turnover, turnover_prev = ratio(revenue, assets), ratio(revenue_prev, assets_prev)

        signals = {
            "Positive ROA": above(roa, 0),
            "Rising ROA": above(roa_now, roa_prev),
            "Positive cash flow": above(cash, 0),
            "Cash flow above profit": above(cash, net_income),
            "Lower debt ratio": True if debt_free else above(debt_before, debt_now),
            "Higher current ratio": above(liquid, liquid_prev),
            "No new shares": None if shares is None else shares <= shares_prev,
            "Higher gross margin": above(margin, margin_prev),
            "Higher asset turnover": above(turnover, turnover_prev),
        }
        figures = {
            "Positive ROA": ("{:.1%}", roa),
            "Rising ROA": ("{:.1%}, was {:.1%}", roa_now, roa_prev),
            "Positive cash flow": ("{:,.1f}B", _billions(cash)),
            "Cash flow above profit": ("{:,.1f}B cash, {:,.1f}B profit", _billions(cash), _billions(net_income)),
            "Lower debt ratio": ("{:.2%} of assets, was {:.2%}", debt_now, debt_before),
            "Higher current ratio": ("{:.2f}, was {:.2f}", liquid, liquid_prev),
            "No new shares": ("{:,.4f}B shares, was {:,.4f}B", _billions(shares), _billions(shares_prev)),
            "Higher gross margin": ("{:.1%}, was {:.1%}", margin, margin_prev),
            "Higher asset turnover": ("{:.2f}, was {:.2f}", turnover, turnover_prev),
        }
        self.details = {
            name: text.format(*values) for name, (text, *values) in figures.items() if None not in values
        }
        return signals

    def get_analysis_summary(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "f_score": self.f_score,
            "status": self.status,
            "signals": self.signals,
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
        """Number of signals passed (0-9). Unknown signals are not counted."""
        return sum(result is True for result in self.signals.values())
