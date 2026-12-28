import time
from datetime import datetime, timedelta
from datetime import time as day_time
from pathlib import Path
from typing import Any, Callable, Iterable, Optional, TypeVar

import pandas as pd
import yfinance as yf
from yfinance.exceptions import YFRateLimitError

from src.config import (
    F_SCORE_COLUMN,
    F_SCORE_MIN_KNOWN_SIGNALS,
    F_SCORE_SIGNAL_COLUMN_TEMPLATE,
    FILE_DIR,
    LEGACY_SCORE_COLUMN,
    STATEMENTS_MAX_AGE_DAYS,
    WEIGHTED_SCORE_COLUMN,
    get_logger,
)
from src.utils import api_rate_limiter, validate_stock_symbol, yahoo_symbol

logger = get_logger(__name__)

# yfinance retries dropped connections itself once this is set; it is 0 by default.
yf.config.network.retries = 2
# After Yahoo says "too many requests", wait this many seconds before each new try.
RATE_LIMIT_WAITS: tuple[int, ...] = (10, 30, 90)
PRICE_BATCH_SIZE = 100
T = TypeVar("T")


class YahooRateLimited(RuntimeError):
    """Yahoo kept refusing requests. Stops the run instead of failing every stock."""


def call_yahoo(fetch: Callable[[], T], what: str) -> T:
    """Call Yahoo, spacing requests out and waiting longer each time it limits us."""
    for attempt in range(len(RATE_LIMIT_WAITS) + 1):
        api_rate_limiter.wait_if_needed()
        try:
            return fetch()
        except YFRateLimitError:
            if attempt == len(RATE_LIMIT_WAITS):
                break
            wait = RATE_LIMIT_WAITS[attempt]
            logger.warning(f"Yahoo is limiting requests ({what}); trying again in {wait} s")
            time.sleep(wait)
    raise YahooRateLimited(
        "Yahoo Finance is refusing requests because too many were sent. Wait an hour or so, then run again."
    )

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


def price_cache_file(symbol: str, years_ago: int = 1) -> Path:
    cache_dir = FILE_DIR / "ohlcv_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir / f"{symbol}_{years_ago}y.pkl"


def _timezone_for(symbol: str) -> Optional[str]:
    return next((tz for suffix, tz in SUFFIX_TIMEZONES.items() if symbol.endswith(suffix)), None)


def price_cache_is_current(symbol: str, saved_at: float) -> bool:
    """Reuse saved prices for up to a day, but not past the next final daily bar."""
    if time.time() - saved_at >= OHLCV_CACHE_TTL_SECONDS:
        return False
    tz = _timezone_for(symbol)
    return tz is None or saved_at >= last_final_moment(tz).timestamp()


def prefetch_prices(symbols: Iterable[str], years_ago: int = 1) -> int:
    """Download prices for many stocks in a few requests and save them for get_historical_data.

    Stocks with current saved prices are skipped. Returns how many were saved. Stocks the
    batch misses are fetched one at a time later, as before.
    """
    wanted = []
    for symbol in dict.fromkeys(symbols):
        cache_file = price_cache_file(symbol, years_ago)
        if not (cache_file.exists() and price_cache_is_current(symbol, cache_file.stat().st_mtime)):
            wanted.append(symbol)
    saved = 0
    for start in range(0, len(wanted), PRICE_BATCH_SIZE):
        batch = wanted[start:start + PRICE_BATCH_SIZE]
        names = {yahoo_symbol(s): s for s in batch}
        try:
            data = call_yahoo(lambda: yf.download(
                list(names), period=f"{years_ago}y", group_by="ticker", auto_adjust=True,  # noqa: B023 - called at once, inside this loop pass
                threads=True, progress=False,
            ), f"prices for {len(batch)} stocks")
        except YahooRateLimited:
            raise
        except Exception as e:
            logger.warning(f"Batch price download failed, fetching one at a time instead: {e}")
            continue
        if data is None or data.empty:
            continue
        for name, symbol in names.items():
            if isinstance(data.columns, pd.MultiIndex):
                if name not in data.columns.get_level_values(0):
                    continue
                hist = data[name]
            else:
                hist = data
            hist = hist.dropna(how="all")
            if hist.empty or "Close" not in hist:
                continue
            tz = _timezone_for(symbol)
            if tz and hist.index.tz is None:
                hist = hist.tz_localize(tz)  # batch downloads come without a time zone
            try:
                hist.to_pickle(price_cache_file(symbol, years_ago))
                saved += 1
            except Exception as e:
                logger.warning(f"Could not save prices for {symbol}: {e}")
    if wanted:
        logger.info(f"Downloaded prices for {saved} of {len(wanted)} stocks in batches")
    return saved


def _billions(value: Optional[float]) -> Optional[float]:
    return None if value is None else value / 1e9


def with_standard_scores(df: pd.DataFrame) -> pd.DataFrame:
    """Bring a results table up to date: the old score column becomes the weighted score, and
    a stock scored before the 0-9 score existed gets its number of passed checks."""
    if LEGACY_SCORE_COLUMN in df.columns and WEIGHTED_SCORE_COLUMN not in df.columns:
        df = df.rename(columns={LEGACY_SCORE_COLUMN: WEIGHTED_SCORE_COLUMN})
    if F_SCORE_COLUMN not in df.columns:
        df[F_SCORE_COLUMN] = float("nan")
    df[F_SCORE_COLUMN] = pd.to_numeric(df[F_SCORE_COLUMN], errors="coerce")
    columns = [F_SCORE_SIGNAL_COLUMN_TEMPLATE.format(signal=name) for name in SIGNALS]
    if WEIGHTED_SCORE_COLUMN in df.columns and all(col in df.columns for col in columns):
        checks = df[columns].astype(str).apply(lambda col: col.str.strip().str.lower())
        known = checks.isin(["pass", "fail"]).any(axis=1)
        missing = df[F_SCORE_COLUMN].isna() & pd.to_numeric(df[WEIGHTED_SCORE_COLUMN], errors="coerce").notna() & known
        df.loc[missing, F_SCORE_COLUMN] = checks[missing].eq("pass").sum(axis=1)
    return df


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
        previous_close: Optional[float] = None,
        volume: Optional[int] = None,
        pe_ratio: Optional[float] = None,
        dividend_yield: Optional[float] = None,
        beta: Optional[float] = None,
        price_to_book: Optional[float] = None,
        currency: Optional[str] = None,
        financial_currency: Optional[str] = None,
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
        self.previous_close = previous_close
        self.volume = volume
        self.pe_ratio = pe_ratio
        self.dividend_yield = dividend_yield
        self.beta = beta
        self.price_to_book = price_to_book
        self.currency = currency  # the trading currency; prices and market cap are in it
        self.financial_currency = financial_currency  # the statements' currency
        self.updated_at = updated_at or datetime.now()
        self.fetch_error: Optional[str] = None
        if fetch and self.name is None and self.sector is None and self.industry is None:
            self._fetch_data()

    def _fetch_data(self) -> None:
        try:
            ticker = yf.Ticker(yahoo_symbol(self.symbol))
            info = call_yahoo(ticker.get_info, f"company info for {self.symbol}")
            if not info:
                self.fetch_error = "Yahoo returned no data"
                logger.warning(f"No data found for symbol: {self.symbol}")
                return
            self.name = info.get("longName") or info.get("shortName")
            self.sector = info.get("sector")
            self.industry = info.get("industry")
            self.market_capitalization = info.get("marketCap")
            self.current_price = info.get("currentPrice") or info.get("previousClose")
            # Only with a live price: otherwise the price above is the previous close itself.
            self.previous_close = info.get("previousClose") if info.get("currentPrice") else None
            self.volume = info.get("volume")
            self.pe_ratio = info.get("trailingPE")
            self.dividend_yield = info.get("dividendYield")
            self.beta = info.get("beta")
            # Yahoo gives price-to-book in the trading currency even when the statements are in another.
            self.price_to_book = info.get("priceToBook")
            self.currency = info.get("currency")
            self.financial_currency = info.get("financialCurrency")
            self.updated_at = datetime.now()
            if self.name is None and self.market_capitalization is None and self.current_price is None:
                self.fetch_error = "Yahoo returned no company data (check the symbol)"
                logger.warning(f"No company data for symbol: {self.symbol}")
        except YahooRateLimited:
            raise
        except (KeyError, ValueError) as e:
            self.fetch_error = str(e) or type(e).__name__
            logger.warning(f"Incomplete data for {self.symbol}: {e}")
        except Exception as e:
            self.fetch_error = str(e) or type(e).__name__
            logger.error(f"Error fetching data for {self.symbol}: {e}")

    def get_historical_data(self, years_ago: int = 1) -> pd.DataFrame:
        # Pickle keeps the DatetimeIndex and dtypes and needs no extra dependency
        # (parquet would require pyarrow/fastparquet, which aren't installed).
        cache_file = price_cache_file(self.symbol, years_ago)
        try:
            if cache_file.exists() and self._cache_is_current(cache_file.stat().st_mtime):
                return completed_bars(pd.read_pickle(cache_file))
        except Exception as e:
            logger.warning(f"Ignoring unreadable OHLCV cache for {self.symbol}: {e}")
        try:
            ticker = yf.Ticker(yahoo_symbol(self.symbol))
            hist = call_yahoo(lambda: ticker.history(period=f"{years_ago}y"), f"prices for {self.symbol}")
            if hist is None:
                hist = pd.DataFrame()
            if not hist.empty:
                try:
                    hist.to_pickle(cache_file)
                except Exception as e:
                    logger.warning(f"Could not write OHLCV cache for {self.symbol}: {e}")
            return completed_bars(hist)
        except YahooRateLimited:
            raise
        except Exception as e:
            logger.error(f"Error fetching historical data for {self.symbol}: {e}")
            return pd.DataFrame()

    def _cache_is_current(self, saved_at: float) -> bool:
        return price_cache_is_current(self.symbol, saved_at)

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
            "previous_close": self.previous_close,
            "volume": self.volume,
            "pe_ratio": self.pe_ratio,
            "dividend_yield": self.dividend_yield,
            "beta": self.beta,
            "price_to_book": self.price_to_book,
            "currency": self.currency,
            "financial_currency": self.financial_currency,
            "updated_at": self.updated_at,
        }


class FundamentalAnalysis:
    def __init__(self, symbol: str, financial_data: Optional[dict[str, Any]] = None):
        if not symbol:
            raise ValueError("Symbol cannot be empty")
        self.symbol = symbol
        self.financial_data = financial_data
        self.score_breakdown: dict[str, float] = {}
        self.f_score: Optional[float] = None  # weighted, 0-100: kept in the data for comparison
        self.standard_score: Optional[int] = None  # checks passed, 0-9 (Piotroski 2000)
        self.signals: dict[str, Optional[bool]] = dict.fromkeys(SIGNALS)  # None = unknown
        self.details: dict[str, str] = {}  # the figures behind each known signal
        self.status: str = "Could not score: no financial data"
        if self.financial_data is None:
            self.financial_data = self._fetch_financial_data(symbol)
        self._calculate_f_score()

    @staticmethod
    def _fetch_financial_data(symbol: str) -> dict[str, Any]:
        """Annual statements, reused from disk for STATEMENTS_MAX_AGE_DAYS."""
        cache_file = FILE_DIR / "statements_cache" / f"{symbol}.pkl"
        try:
            if cache_file.exists() and time.time() - cache_file.stat().st_mtime < STATEMENTS_MAX_AGE_DAYS * 86400:
                return pd.read_pickle(cache_file)
        except Exception as e:
            logger.warning(f"Ignoring unreadable statements cache for {symbol}: {e}")
        try:
            ticker = yf.Ticker(yahoo_symbol(symbol))
            data = call_yahoo(lambda: {
                "financials": ticker.financials,
                "balance_sheet": ticker.balance_sheet,
                "cash_flow": ticker.cashflow,
                "quarterly_financials": ticker.quarterly_financials,
            }, f"statements for {symbol}")
            if not isinstance(data["quarterly_financials"], pd.DataFrame):
                data["quarterly_financials"] = pd.DataFrame()
            if any(data[k].empty for k in ("financials", "balance_sheet", "cash_flow")):
                raise ValueError(f"Incomplete financial data for {symbol}")
            try:
                cache_file.parent.mkdir(parents=True, exist_ok=True)
                pd.to_pickle(data, cache_file)
            except Exception as e:
                logger.warning(f"Could not save statements for {symbol}: {e}")
            return data
        except YahooRateLimited:
            raise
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
        self.standard_score = len(passed)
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
    def _year_before(df: pd.DataFrame, column: Any) -> Any:
        """The column for the year-end before ``column``, or None when the table has none."""
        if df is None or df.empty or column is None:
            return None
        try:
            end = pd.to_datetime(column)
        except Exception:
            return None
        earlier = []
        for col in df.columns:
            try:
                when = pd.to_datetime(col)
            except Exception:
                continue
            if 300 <= (end - when).days <= 430:
                earlier.append((when, col))
        return max(earlier, key=lambda pair: pair[0])[1] if earlier else None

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
    def _fill_revenue(fin: pd.DataFrame, quarterly: Optional[pd.DataFrame], column: Any) -> pd.DataFrame:
        """Fill a blank yearly revenue with the year's four quarters, when Yahoo has all four.

        Yahoo sometimes leaves the latest year's revenue empty (NESTLEIND.NS for 2026)
        while its quarterly table has the figures. Only quarters ending inside that
        year are added, and only when there are exactly four with values.
        """
        if quarterly is None or quarterly.empty or column is None:
            return fin
        try:
            end = pd.to_datetime(column)
            ends = {col: pd.to_datetime(col) for col in quarterly.columns}
        except Exception:
            return fin
        in_year = [col for col, when in ends.items() if 0 <= (end - when).days < 360]
        for name in REVENUE_ROWS:
            if name not in fin.index or not pd.isna(fin.loc[name, column]):
                continue
            source = next((r for r in (name, *REVENUE_ROWS) if r in quarterly.index), None)
            if source is None or len(in_year) != 4:
                return fin
            values = quarterly.loc[source, in_year]
            if values.isna().any():
                return fin
            fin = fin.copy()
            fin.loc[name, column] = float(values.sum())
            logger.info(f"Yearly revenue for {end:%Y-%m} taken from four quarters ({name})")
            return fin
        return fin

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
        fin = self._fill_revenue(fin, self.financial_data.get("quarterly_financials"), fin_cols[0])
        bs_cols = [None if col is None else self._match_period_column(bs, col, i) for i, col in enumerate(fin_cols)]
        cf_col = self._match_period_column(cf, fin_cols[0], 0)

        net_income = self._one_year(fin, "Net Income", fin_cols[0])
        cash = self._one_year(cf, "Operating Cash Flow", cf_col)

        # Piotroski (2000) divides profit and sales by total assets at the start of the year
        # (the year-end before), and debt by the year's average assets. Assets three year-ends
        # back give last year's ratios; without that year those checks are unknown.
        assets, assets_prev = self._two_years(bs, ("Total Assets",), bs_cols)
        third = self._year_before(bs, bs_cols[1])
        assets_third = self._one_year(bs, "Total Assets", third) if assets_prev is not None else None
        start, start_prev = assets_prev, assets_third
        average = None if assets is None or assets_prev is None else (assets + assets_prev) / 2
        average_prev = None if assets_prev is None or assets_third is None else (assets_prev + assets_third) / 2
        roa = ratio(net_income, self._one_year(bs, "Total Assets", bs_cols[1]) if bs_cols[1] is not None else None)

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

        roa_now, roa_prev = ratio(income, start), ratio(income_prev, start_prev)
        debt_now, debt_before = ratio(debt, average), ratio(debt_prev, average_prev)
        liquid, liquid_prev = ratio(current, dues), ratio(current_prev, dues_prev)
        turnover, turnover_prev = ratio(revenue, start), ratio(revenue_prev, start_prev)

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
