import json
import os
import time
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Optional, Union

import pandas as pd
from tqdm import tqdm

from src import bank_health, database, distress, high52, history, pledges, settings, store
from src.config import (
    BANK_DETAILS_COLUMN,
    BANK_QUARTER_COLUMN,
    BANK_SCORE_COLUMN,
    BREAKOUT_DATE_COLUMN_TEMPLATE,
    BREAKOUT_TYPE_COLUMN_TEMPLATE,
    DATA_DIR,
    F_SCORE_COLUMN,
    F_SCORE_DETAILS_COLUMN,
    F_SCORE_NOT_APPLICABLE,
    F_SCORE_SIGNAL_COLUMN_TEMPLATE,
    F_SCORE_STATUS_COLUMN,
    INFO_MAX_AGE_HOURS,
    LEGACY_SCORE_COLUMN,
    PIOTROSKI_F1_SCORE_DATE_COLUMN,
    PLEDGE_COLUMN,
    PLEDGE_KIND_COLUMN,
    PLEDGE_QUARTER_COLUMN,
    WEIGHTED_SCORE_COLUMN,
    Z_SCORE_COLUMN,
    get_current_csv_file,
    get_logger,
    set_uploaded_file_path,
)
from src.currency import inr_rate, listing_currency
from src.models import (
    SIGNALS,
    EquityTicker,
    FundamentalAnalysis,
    YahooRateLimited,
    f_score_applies,
    last_final_moment,
    prefetch_prices,
    with_standard_scores,
)
from src.utils import (
    normalize_stock_symbol,
    safe_file_operation,
    safe_read_csv,
    validate_csv_structure,
    validate_stock_symbol,
)

logger = get_logger(__name__)

EXCHANGE_TZ = "Asia/Kolkata"

# Called as hook(description, items_done, items_total, current_symbol).
ProgressHook = Callable[[str, int, int, str], None]
_progress_hook: ContextVar[Optional[ProgressHook]] = ContextVar("progress_hook", default=None)
# Called as hook(step_number, status, value): "running" with None, "done" with the step's count,
# or "failed" with the reason.
StepHook = Callable[[int, str, Any], None]
_step_hook: ContextVar[Optional[StepHook]] = ContextVar("step_hook", default=None)


class RunInProgressError(RuntimeError):
    """Another analysis, in the dashboard or on the command line, is still running."""


@contextmanager
def report_steps(hook: StepHook) -> Iterator[None]:
    """Send each step's start, end or failure to ``hook`` for pipeline calls made inside the block."""
    token = _step_hook.set(hook)
    try:
        yield
    finally:
        _step_hook.reset(token)


def _run_reported(step_num: int, work: Callable[[], int]) -> int:
    hook = _step_hook.get()
    if hook:
        hook(step_num, "running", None)
    try:
        count = work()
    except Exception as e:
        if hook:
            hook(step_num, "failed", str(e) or type(e).__name__)
        raise
    if hook:
        hook(step_num, "done", count)
    return count


@contextmanager
def report_progress(hook: ProgressHook) -> Iterator[None]:
    """Send progress to ``hook`` for pipeline calls made inside the block."""
    token = _progress_hook.set(hook)
    try:
        yield
    finally:
        _progress_hook.reset(token)


def _track(items: Iterable, desc: str, label: Callable[[Any], str] = str) -> Iterator[Any]:
    items = list(items)
    hook = _progress_hook.get()
    for done, item in enumerate(tqdm(items, desc=desc)):
        if hook:
            hook(desc, done, len(items), label(item))
        yield item


def _lock_path() -> Path:
    return Path(DATA_DIR) / ".run.lock"


def run_lock_held() -> bool:
    """Whether a run (this process's or another's, such as the daily run) holds the run lock now."""
    path = _lock_path()
    if not path.exists():
        return False
    try:
        with open(path, "a+b") as handle:
            handle.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(handle, fcntl.LOCK_UN)
    except OSError:
        return True
    return False


@contextmanager
def _exclusive_run() -> Iterator[None]:
    """Allow one run at a time across processes. The system frees the lock if a run crashes."""
    path = _lock_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+b") as handle:
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            raise RunInProgressError("Another analysis is already running. Try again when it finishes.") from e
        try:
            yield
        finally:
            if os.name == "nt":
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


INFO_COLUMNS = [
    "name", "sector", "industry", "market_capitalization", "current_price", "previous_close",
    "volume", "pe_ratio", "dividend_yield", "beta", "price_to_book", "currency", "financial_currency", "updated_at",
]


def _is_stale(updated_at, max_age_hours: float) -> bool:
    """Older than ``max_age_hours``, or saved before NSE's last close.

    Age alone is not enough: daily runs start 24 hours apart, so yesterday's figures are
    often a few seconds too young.
    """
    ts = pd.to_datetime(updated_at, errors="coerce")
    if pd.isna(ts):
        return True
    saved = ts.to_pydatetime().timestamp()  # a time without a zone is this PC's local time
    return time.time() - saved > max_age_hours * 3600 or saved < last_final_moment(EXCHANGE_TZ).timestamp()


def gather_equity_info(
    csv_file_path: Optional[Union[str, Path]] = None,
    max_age_hours: float = INFO_MAX_AGE_HOURS,
    failures: Optional[dict[str, str]] = None,
) -> int:
    """Fetch company info for new symbols and refresh rows that are out of date (see ``_is_stale``).

    Refreshing only overwrites the info columns, so F-Scores and breakout results
    already in the workbook are kept. Returns the number of symbols fetched.

    Symbols that could not be fetched are not saved, so the next run retries them.
    Pass a dict as ``failures`` to receive them as ``{symbol: reason}``.
    """
    failures = {} if failures is None else failures
    csv_path = Path(csv_file_path) if csv_file_path else get_current_csv_file()
    if not csv_path or not csv_path.exists():
        raise FileNotFoundError("No CSV file provided or found")
    validation = validate_csv_structure(csv_path, required_columns=["SYMBOL"], min_rows=1)
    if not validation["is_valid"]:
        raise ValueError(f"CSV validation failed: {', '.join(validation['errors'])}")

    df = safe_read_csv(csv_path)
    df.columns = [str(c).strip().upper() for c in df.columns]
    raw_symbols = df["SYMBOL"].dropna().astype(str).tolist()
    normalized_symbols = list(dict.fromkeys(s for s in (normalize_stock_symbol(raw) for raw in raw_symbols) if s))

    existing_df = pd.DataFrame()
    try:
        existing_df = store.read_stocks()
    except Exception as e:
        logger.warning(f"Could not read the saved results, starting fresh: {e}")
    if "symbol" in existing_df.columns:
        existing_df["symbol"] = existing_df["symbol"].astype(str).map(normalize_stock_symbol)
        existing_df = existing_df.drop_duplicates(subset="symbol", keep="last")
        last_updated = dict(zip(existing_df["symbol"], existing_df.get("updated_at", pd.Series(dtype=object))))
        # Older versions saved failed downloads as blank rows; treat those as never updated.
        blank = existing_df.reindex(columns=["name", "market_capitalization", "current_price"]).isna().all(axis=1)
        last_updated.update(dict.fromkeys(existing_df.loc[blank, "symbol"]))
    else:
        existing_df = pd.DataFrame()
        last_updated = {}

    # The results follow the list: stocks no longer on it leave the workbook. Past
    # results stay in the run history.
    dropped = 0
    if not existing_df.empty:
        on_list = existing_df["symbol"].isin(normalized_symbols)
        dropped = int((~on_list).sum())
        existing_df = existing_df[on_list]
        if dropped:
            logger.info(f"Removed {dropped} stocks that are not on the list")

    to_fetch = [
        s for s in normalized_symbols
        if s not in last_updated or _is_stale(last_updated[s], max_age_hours)
    ]
    results = []
    for symbol in _track(to_fetch, "Fetching company info"):
        if not validate_stock_symbol(symbol):
            failures[symbol] = "Invalid symbol"
            continue
        try:
            ticker = EquityTicker(symbol=symbol)
        except YahooRateLimited:
            raise
        except Exception as e:
            logger.error(f"Error fetching data for {symbol}: {e}")
            failures[symbol] = str(e) or type(e).__name__
            continue
        if ticker.fetch_error:
            failures[symbol] = ticker.fetch_error
            continue
        data = ticker.to_dict()
        data["symbol"] = symbol
        results.append(data)

    if failures:
        logger.warning(f"Could not fetch {len(failures)} symbols (will retry next run): {failures}")
    if not results:
        if dropped:
            store.write_stocks(existing_df)
        return 0

    fetched = pd.DataFrame(results).set_index("symbol")
    if existing_df.empty:
        combined = fetched.reset_index()
    else:
        combined = existing_df.set_index("symbol")
        for col in INFO_COLUMNS:
            if col not in combined.columns:
                combined[col] = None
            combined[col] = combined[col].astype(object)
        refreshed = fetched.index.intersection(combined.index)
        combined.loc[refreshed, INFO_COLUMNS] = fetched.loc[refreshed, INFO_COLUMNS].astype(object)
        new_rows = fetched.loc[fetched.index.difference(combined.index)]
        combined = pd.concat([combined, new_rows]).reset_index()
        combined = combined.rename(columns={"index": "symbol"})
        logger.info(f"Refreshed {len(refreshed)} symbols, added {len(new_rows)} new")
    store.write_stocks(combined)
    return len(results)


def calculate_f1_scores(mcap_threshold: Optional[float] = None) -> int:
    """Score every stock above the market-cap cutoff and record why any were not scored.

    Returns the number of stocks scored. If a stock's statements cannot be downloaded,
    its last score is kept and the status column says the update failed.
    """
    if mcap_threshold is None:
        mcap_threshold = settings.current().mcap_cutoff
    if not store.has_results():
        raise FileNotFoundError("No results yet. Run gather_equity_info (Company info) first.")
    df = with_standard_scores(store.read_stocks())
    df["market_capitalization"] = pd.to_numeric(df.get("market_capitalization", pd.Series(dtype=float)), errors="coerce")

    signal_cols = {name: F_SCORE_SIGNAL_COLUMN_TEMPLATE.format(signal=name) for name in SIGNALS}
    score_cols = [F_SCORE_COLUMN, WEIGHTED_SCORE_COLUMN, PIOTROSKI_F1_SCORE_DATE_COLUMN, *signal_cols.values(),
                  F_SCORE_DETAILS_COLUMN, Z_SCORE_COLUMN]
    for col in [*score_cols, F_SCORE_STATUS_COLUMN]:
        df[col] = df[col].astype(object) if col in df.columns else pd.Series(None, index=df.index, dtype=object)

    def set_result(idx, status: str, analysis: Optional[FundamentalAnalysis] = None) -> None:
        df.loc[idx, score_cols] = None
        df.loc[idx, F_SCORE_STATUS_COLUMN] = status
        if analysis is None:
            return
        for name, result in analysis.signals.items():
            df.loc[idx, signal_cols[name]] = {True: "pass", False: "fail", None: "unknown"}[result]
        df.loc[idx, F_SCORE_DETAILS_COLUMN] = json.dumps(analysis.details)
        df.loc[idx, Z_SCORE_COLUMN] = distress.z_score(analysis.financial_data)
        if analysis.f_score is not None:
            df.loc[idx, F_SCORE_COLUMN] = analysis.standard_score
            df.loc[idx, WEIGHTED_SCORE_COLUMN] = analysis.f_score
            df.loc[idx, PIOTROSKI_F1_SCORE_DATE_COLUMN] = pd.Timestamp.now()

    scored = 0
    for idx, row in _track(df.iterrows(), "Scoring", lambda item: str(item[1]["symbol"])):
        symbol, mcap = row["symbol"], row["market_capitalization"]
        code = listing_currency(symbol, row.get("currency"))
        rate = inr_rate(code) if pd.notna(mcap) else None
        if not validate_stock_symbol(symbol):
            set_result(idx, "Not scored: invalid symbol")
        elif pd.isna(mcap):
            set_result(idx, "Not scored: market cap unknown")
        elif rate is None:
            set_result(idx, f"Not scored: no {code} to INR rate for the market-cap cutoff")
        elif mcap * rate <= mcap_threshold:
            set_result(idx, "Not scored: market cap below cutoff")
        elif not f_score_applies(row.get("sector"), row.get("industry")):
            set_result(idx, F_SCORE_NOT_APPLICABLE)
        else:
            try:
                analysis = FundamentalAnalysis(symbol=symbol)
            except YahooRateLimited:
                raise
            except Exception as e:
                logger.error(f"Error calculating F1 for {symbol}: {e}")
                if pd.notna(row[F_SCORE_COLUMN]):
                    df.loc[idx, F_SCORE_STATUS_COLUMN] = f"Update failed, showing the last score: {e}"
                else:
                    set_result(idx, f"Could not score: {e}")
                continue
            set_result(idx, analysis.status, analysis)
            scored += analysis.f_score is not None

    if scored == 0:
        logger.warning(f"No stocks were scored. Reasons: {df[F_SCORE_STATUS_COLUMN].value_counts().to_dict()}")
    store.write_stocks(df)
    return scored


def _prefetch(symbols: list[str]) -> None:
    hook = _progress_hook.get()
    if hook and symbols:
        hook("Downloading prices", 0, len(symbols), "all stocks")
    prefetch_prices(symbols)


def breakout_flags(hist: pd.DataFrame, lower_window: int = 20, upper_window: int = 50) -> pd.Series:
    """For every day, whether the Classic Breakout rule fires at that day's close.

    Each day uses only that day and earlier, so the scan (latest day) and the backtest
    (every day) share one definition. The rule:
    - the 20-day average is above the 50-day average (an uptrend),
    - the close was below the 20-day EMA on at least 2 of the 4 days before (a dip),
    - the close beats every close of the 9 days before, on volume above its 20-day average.
    """
    close, volume = hist["Close"], hist["Volume"]
    ema = close.ewm(span=20).mean()
    fast = close.rolling(window=lower_window).mean()
    slow = close.rolling(window=upper_window).mean()
    volume_avg = volume.rolling(window=20).mean()
    dips = (close < ema).astype(float).shift(1).rolling(4).sum()
    recent_high = close.shift(1).rolling(9).max()
    flags = (fast > slow) & (dips >= 2) & (close > recent_high) & (volume > volume_avg)
    # At least max(upper_window, 20) + 10 days of history, as the scan has always required.
    warm = pd.Series(range(len(hist)), index=hist.index) >= max(upper_window, 20) + 9
    return (flags & warm).fillna(False).astype(bool)


TRADED_VALUE_COLUMN = "avg_traded_value"  # rupees a day, over the last 20 sessions
THIN_COLUMN = "thin"  # traded value known and below the volume floor
HIGH52_COLUMN = "high_52w"  # highest price of the last year, in the trading currency
BELOW_HIGH_COLUMN = "below_52w_high"  # how far the last close is under it, 0.04 = 4%


def traded_value(hist: Optional[pd.DataFrame], days: int = 20) -> Optional[float]:
    """Average of close × volume over the last ``days`` sessions (fewer if that is all there is)."""
    if hist is None or hist.empty or not {"Close", "Volume"} <= set(hist.columns):
        return None
    recent = (pd.to_numeric(hist["Close"], errors="coerce") * pd.to_numeric(hist["Volume"], errors="coerce")).tail(days)
    value = recent.mean()
    return None if pd.isna(value) else float(value)


def scan_breakouts(lower_window: Optional[int] = None, upper_window: Optional[int] = None,
                   breakout_type: str = "Classic Breakout") -> int:
    scan = settings.current()
    lower_window = scan.fast_window if lower_window is None else lower_window
    upper_window = scan.slow_window if upper_window is None else upper_window
    cutoff, floor = scan.f_score_cutoff, scan.volume_floor
    if not store.has_results():
        raise FileNotFoundError("No results yet. Run gather_equity_info (Company info) first.")
    df = store.read_stocks()
    if not {F_SCORE_COLUMN, WEIGHTED_SCORE_COLUMN, LEGACY_SCORE_COLUMN} & set(df.columns):
        raise ValueError("F1 scores not calculated. Run calculate_f1_scores first.")
    df = with_standard_scores(df)
    # Banks, insurers and lenders have no F-Score to filter on, so scan them on price alone.
    unfiltered = df.get(F_SCORE_STATUS_COLUMN, pd.Series(index=df.index, dtype=object)) == F_SCORE_NOT_APPLICABLE
    eligible = df[(df[F_SCORE_COLUMN] >= cutoff) | unfiltered]
    if eligible.empty:
        logger.warning(f"No stocks with an F-Score of {cutoff} or more")

    breakout_col = BREAKOUT_TYPE_COLUMN_TEMPLATE.format(breakout_type=breakout_type)
    breakout_date_col = BREAKOUT_DATE_COLUMN_TEMPLATE.format(breakout_type=breakout_type)
    breakouts: dict[str, pd.Timestamp] = {}  # symbol -> date of the bar that broke out
    values: dict[str, float] = {}  # symbol -> average traded value in rupees
    highs: dict[str, high52.High52] = {}  # symbol -> its 52-week high, for every stock
    candidates = set(eligible["symbol"].dropna().astype(str))
    currencies = dict(zip(df["symbol"].astype(str), df.get("currency", pd.Series(index=df.index, dtype=object))))
    # Every stock's prices, for its traded value; the swing scan reuses them.
    symbols = [s for s in df["symbol"].dropna().astype(str) if validate_stock_symbol(s)]
    _prefetch(symbols)

    for symbol in _track(symbols, "Scanning for breakouts"):
        try:
            ticker = EquityTicker(symbol=symbol, fetch=False)
            hist = ticker.get_historical_data(years_ago=1)
            measured = high52.measure(hist)
            if measured is not None:
                highs[symbol] = measured
            value = traded_value(hist)
            if value is not None:
                rate = inr_rate(listing_currency(symbol, currencies.get(symbol)))
                if rate:
                    values[symbol] = value * rate
            if symbol not in candidates or (floor and values.get(symbol, floor) < floor):
                continue
            if hist is None or hist.empty or len(hist) < max(upper_window, 20) + 10:
                continue
            if breakout_flags(hist, lower_window, upper_window).iloc[-1]:
                breakouts[symbol] = pd.Timestamp(hist.index[-1]).tz_localize(None).normalize()
        except YahooRateLimited:
            raise
        except Exception as e:
            logger.error(f"Error analyzing {symbol}: {e}")

    df[TRADED_VALUE_COLUMN] = pd.to_numeric(df["symbol"].map(values), errors="coerce").astype(float)
    df[THIN_COLUMN] = (df[TRADED_VALUE_COLUMN] < floor).fillna(False).astype(bool) if floor else False
    thin = int(df[THIN_COLUMN].sum())
    if thin:
        logger.info(f"{thin} stocks trade below the volume floor of {floor / 1e7:g} crore a day")
    df[HIGH52_COLUMN] = pd.to_numeric(df["symbol"].map({s: h.high for s, h in highs.items()}), errors="coerce")
    df[BELOW_HIGH_COLUMN] = pd.to_numeric(df["symbol"].map({s: h.below for s, h in highs.items()}), errors="coerce")
    df[breakout_col] = df["symbol"].isin(list(breakouts))
    df[breakout_date_col] = pd.to_datetime(df["symbol"].map(breakouts))
    store.write_stocks(df)
    return len(breakouts)


def scan_swings(window: Optional[int] = None) -> int:
    window = settings.current().swing_window if window is None else window
    if not store.has_results():
        raise FileNotFoundError("No results yet. Run gather_equity_info (Company info) first.")
    df = store.read_stocks()
    symbols = df["symbol"].dropna().astype(str).tolist()
    if not symbols:
        return 0

    results = []
    _prefetch([s for s in symbols if validate_stock_symbol(s)])
    for symbol in _track(symbols, "Finding swing levels"):
        if not validate_stock_symbol(symbol):
            continue
        try:
            ticker = EquityTicker(symbol=symbol, fetch=False)
            hist = ticker.get_historical_data(years_ago=1)
            if hist is None or hist.empty or len(hist) < window * 2 + 1:
                continue
            last_price = hist["Close"].iloc[-1]
            high = hist["High"]
            low = hist["Low"]
            left_high_max = high.rolling(window=window, min_periods=window).max().shift(1)
            right_high_max = high.iloc[::-1].rolling(window=window, min_periods=window).max().shift(1).iloc[::-1]
            left_low_min = low.rolling(window=window, min_periods=window).min().shift(1)
            right_low_min = low.iloc[::-1].rolling(window=window, min_periods=window).min().shift(1).iloc[::-1]
            high_mask = (high > left_high_max) & (high > right_high_max) & (high > last_price)
            low_mask = (low < left_low_min) & (low < right_low_min) & (low < last_price)
            dates = hist["Date"] if "Date" in hist.columns else pd.Series(hist.index, index=hist.index)
            for i in hist.index[window:len(hist) - window]:
                if high_mask.loc[i]:
                    results.append((symbol, str(dates.loc[i]), "swing_high", float(high.loc[i])))
                if low_mask.loc[i]:
                    results.append((symbol, str(dates.loc[i]), "swing_low", float(low.loc[i])))
        except YahooRateLimited:
            raise
        except Exception as e:
            logger.error(f"Error processing {symbol}: {e}")

    # Written even when empty, so levels from an earlier scan never linger.
    results.sort(key=lambda x: (x[0], pd.to_datetime(x[1])))
    store.write_swings(pd.DataFrame(results, columns=store.SWING_COLUMNS))
    return len(results)


def scan_pledges() -> int:
    """Read new promoter pledge filings from NSE, then write each stock's latest into the results.

    Never fails the run: if NSE cannot be reached, the stored quarters are still written.
    Returns the number of filings read.
    """
    if not store.has_results():
        raise FileNotFoundError("No results yet. Run gather_equity_info (Company info) first.")
    df = store.read_stocks()
    symbols = df["symbol"].dropna().astype(str).tolist()
    read = 0
    try:
        result = pledges.refresh(symbols, date.today())
        read = result["read"]
        logger.info(f"Pledges: {read} filings read, {len(result['failed'])} failed"
                    + (", stopped early" if result["stopped"] else ""))
    except Exception as e:
        logger.error(f"Pledges: could not check NSE: {e}")
    try:
        latest = database.latest_pledges().set_index("symbol")
        today = date.today()

        def current(quarter: Any) -> bool:
            try:
                return pledges.is_current(date.fromisoformat(str(quarter)), today)
            except ValueError:
                return False

        latest = latest[latest["quarter"].map(current).astype(bool)]
        shares = (latest["pledged_shares"] / latest["promoter_shares"]).where(latest["promoter_shares"] > 0)
        df[PLEDGE_COLUMN] = pd.to_numeric(df["symbol"].map(shares), errors="coerce").astype(float)
        df[PLEDGE_QUARTER_COLUMN] = df["symbol"].map(latest["quarter"]).astype(object)
        df[PLEDGE_KIND_COLUMN] = df["symbol"].map(latest["kind"]).astype(object)
        store.write_stocks(df)
    except Exception as e:  # the warning is extra: it must never fail the run
        logger.error(f"Pledges: could not write the pledge figures: {e}")
    return read


def scan_bank_health() -> int:
    """Read banks' new quarterly results from NSE, then write each bank's health score into the results.

    Never fails the run: if NSE cannot be reached, the stored quarters are still scored.
    Returns the number of filings read.
    """
    if not store.has_results():
        raise FileNotFoundError("No results yet. Run gather_equity_info (Company info) first.")
    df = store.read_stocks()
    banks = df[df["industry"].map(bank_health.is_bank)] if "industry" in df.columns else df.iloc[0:0]
    read = 0
    try:
        result = bank_health.refresh(banks["symbol"].dropna().astype(str).tolist(), date.today())
        read = result["read"]
        logger.info(f"Bank health: {read} filings read, {len(result['failed'])} failed"
                    + (", stopped early" if result["stopped"] else ""))
    except Exception as e:
        logger.error(f"Bank health: could not check NSE: {e}")
    try:
        stored = database.bank_results()
        health = {s: bank_health.assess(stored.get(s, []), date.today()) for s in banks["symbol"]}
        found = {s: h for s, h in health.items() if h is not None}
        df[BANK_SCORE_COLUMN] = pd.to_numeric(df["symbol"].map({s: h.score for s, h in found.items()}), errors="coerce").astype(float)
        df[BANK_QUARTER_COLUMN] = df["symbol"].map({s: h.quarter.isoformat() for s, h in found.items()}).astype(object)
        df[BANK_DETAILS_COLUMN] = df["symbol"].map({s: json.dumps(h.checks) for s, h in found.items()}).astype(object)
        store.write_stocks(df)
    except Exception as e:  # an extra: it must never fail the run
        logger.error(f"Bank health: could not write the scores: {e}")
    return read


STEP_NAMES = {0: "Company info", 1: "F-Scores", 2: "Breakouts", 3: "Swing levels", 4: "Pledges", 5: "Bank health"}


def run_full_pipeline(csv_file_path: Optional[Union[str, Path]] = None, source: str = "command line") -> dict[str, Any]:
    csv_path = Path(csv_file_path) if csv_file_path else get_current_csv_file()
    with safe_file_operation("full pipeline"), _exclusive_run(), history.recorded_run("Full analysis", source, csv_path) as run:
        if not csv_path or not csv_path.exists():
            raise FileNotFoundError("No CSV file provided or found")
        set_uploaded_file_path(csv_path)
        failures: dict[str, str] = {}
        run["failures"] = failures  # same dict, so a failed run keeps them too
        def company_info() -> int:
            count = gather_equity_info(str(csv_path), failures=failures)
            if failures and not store.has_results():
                symbol, reason = next(iter(failures.items()))
                raise RuntimeError(f"No symbols could be fetched ({len(failures)} failed, e.g. {symbol}: {reason})")
            return count

        step0 = _run_reported(0, company_info)
        step1 = _run_reported(1, calculate_f1_scores)
        step2 = _run_reported(2, scan_breakouts)
        step3 = _run_reported(3, scan_swings)
        step4 = _run_reported(4, scan_pledges)
        step5 = _run_reported(5, scan_bank_health)
        run["summary"] = (f"{step1} stocks scored, {step2} breakouts, {step3} swing levels, {step4} pledges read, "
                          f"{step5} bank results read")
        return {
            "step0_gathered": step0,
            "step0_failed": failures,
            "step1_f1_scores": step1,
            "step2_breakouts": step2,
            "step3_swings": step3,
            "step4_pledges": step4,
            "step5_bank_results": step5,
        }


def run_step(
    step_num: int,
    csv_file_path: Optional[Union[str, Path]] = None,
    failures: Optional[dict[str, str]] = None,
    source: str = "command line",
) -> int:
    if step_num not in STEP_NAMES:
        raise ValueError(f"Invalid step number: {step_num}. Must be 0-5.")
    failures = {} if failures is None else failures
    steps = {
        0: lambda: gather_equity_info(csv_file_path, failures=failures),
        1: calculate_f1_scores,
        2: scan_breakouts,
        3: scan_swings,
        4: scan_pledges,
        5: scan_bank_health,
    }
    csv_path = Path(csv_file_path) if csv_file_path else None
    with _exclusive_run(), history.recorded_run(STEP_NAMES[step_num], source, csv_path) as run:
        run["failures"] = failures
        count = _run_reported(step_num, steps[step_num])
        run["summary"] = f"{count} records"
        return count
