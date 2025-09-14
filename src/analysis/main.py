import concurrent.futures
import functools
import multiprocessing
import time
from pathlib import Path

import luigi
import pandas as pd
import psutil
from tqdm import tqdm

from src.core.global_constants import (
    BREAKOUT_DATE_COLUMN,
    BREAKOUT_TYPE_COLUMN,
    F1_THRESHOLD,
    PIOTROSKI_F1_SCORE_COLUMN,
    PIOTROSKI_F1_SCORE_DATE_COLUMN,
    PROCESS_DATA_FILE_PATH,
)
from src.core.logging_config import get_main_logger
from src.yfinance_data.equities import EquityTicker
from src.yfinance_data.fundamentals import FundamentalAnalysis

# Use centralized logging configuration
logger = get_main_logger()

# Configuration constants
DEFAULT_TIMEOUT_SECONDS = 30
MAX_TIMEOUT_SECONDS = 300
MIN_WORKERS = 1
MAX_WORKERS = 16

# Calculate optimal number of workers
# Leave one CPU core free for system processes
cpu_count = multiprocessing.cpu_count()
max_workers = min(MAX_WORKERS, max(MIN_WORKERS, cpu_count - 1))

logger.info(f"System configuration: {cpu_count} CPUs, using {max_workers} workers")


# Performance monitoring utilities
def log_memory_usage(stage: str = ""):
    """Log current memory usage."""
    try:
        process = psutil.Process()
        memory_info = process.memory_info()
        memory_mb = memory_info.rss / 1024 / 1024
        logger.info(f"Memory usage{' - ' + stage if stage else ''}: {memory_mb:.1f} MB")
    except Exception as e:
        logger.warning(f"Could not get memory usage: {e}")


def timing_decorator(func):
    """Decorator to log function execution time."""

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        start_time = time.time()
        function_name = func.__name__
        logger.info(f"Starting {function_name}...")
        log_memory_usage(f"before {function_name}")

        try:
            result = func(*args, **kwargs)
            execution_time = time.time() - start_time
            logger.info(f"Completed {function_name} in {execution_time:.2f} seconds")
            log_memory_usage(f"after {function_name}")
            return result
        except Exception as e:
            execution_time = time.time() - start_time
            logger.error(f"Failed {function_name} after {execution_time:.2f} seconds: {e}")
            raise

    return wrapper


def get_equity_info(symbol: str) -> dict:
    """
    Returns comprehensive equity information for the given symbol.

    Args:
        symbol: Stock symbol to analyze

    Returns:
        dict: Dictionary containing equity information or empty dict if error
    """
    try:
        if not symbol or not isinstance(symbol, str):
            logger.warning(f"Invalid symbol provided: {symbol}")
            return {}

        symbol = symbol.strip().upper()
        if not symbol:
            logger.warning("Empty symbol after cleaning")
            return {}

        ticker = EquityTicker(symbol=symbol)
        result = ticker.model_dump()

        # Validate the result
        if not isinstance(result, dict):
            logger.warning(f"Invalid result type for {symbol}: {type(result)}")
            return {}

        # Ensure symbol is included in the result
        if "symbol" not in result:
            result["symbol"] = symbol

        return result

    except Exception as e:
        logger.error(f"Error getting equity info for {symbol}: {e}")
        return {}


@timing_decorator
def gather_equity_info(csv_file_path: str):
    """Gather equity information from symbols in CSV file."""
    if not Path(csv_file_path).exists():
        raise FileNotFoundError(f"The file {csv_file_path} does not exist.")

    logger.info(f"Reading CSV file: {csv_file_path}")
    try:
        # Read the input CSV file with better error handling
        df = pd.read_csv(csv_file_path)
        if df.empty:
            raise ValueError("CSV file is empty")

        # Clean column names - remove newlines and whitespace
        columns = [col.replace("\n", "").replace("\r", "").strip() for col in df.columns.tolist()]
        df.columns = columns

        # Validate required columns
        if "SYMBOL" not in df.columns:
            raise ValueError(
                f"Required column 'SYMBOL' not found. Available columns: {df.columns.tolist()}"
            )

        # Remove any null symbols
        df = df.dropna(subset=["SYMBOL"])
        total_symbols = len(df)
        logger.info(f"Found {total_symbols} symbols to process")

    except Exception as e:
        logger.error(f"Error reading CSV file: {e}")
        raise

    # Load existing output data
    output_df = pd.DataFrame()
    try:
        if Path(PROCESS_DATA_FILE_PATH).exists():
            output_df = pd.read_excel(PROCESS_DATA_FILE_PATH)
            logger.info(f"Loaded existing data with {len(output_df)} records")
    except Exception as e:
        logger.warning(f"Error loading existing data: {e}. Starting fresh.")

    existing_symbols = set(output_df["symbol"].tolist() if "symbol" in output_df.columns else [])

    # Filter out already processed symbols
    new_symbols = [
        row["SYMBOL"] for _, row in df.iterrows() if row["SYMBOL"] not in existing_symbols
    ]
    logger.info(
        f"Processing {len(new_symbols)} new symbols (skipping {len(existing_symbols)} existing)"
    )

    if not new_symbols:
        logger.info("No new symbols to process")
        return

    # Use ProcessPoolExecutor for CPU-bound tasks
    all_results = []
    failed_symbols = []

    with concurrent.futures.ProcessPoolExecutor(max_workers=max_workers) as executor:
        # Submit tasks with timeout
        future_to_symbol = {
            executor.submit(get_equity_info, symbol): symbol for symbol in new_symbols
        }

        # Process results as they complete
        with tqdm(total=len(future_to_symbol), desc="Gathering equity info") as pbar:
            for future in concurrent.futures.as_completed(
                future_to_symbol, timeout=300
            ):  # 5 minute total timeout
                symbol = future_to_symbol[future]
                try:
                    result = future.result(timeout=30)  # 30 second timeout per symbol
                    if result and isinstance(result, dict):
                        all_results.append(result)
                    else:
                        logger.warning(f"No data returned for {symbol}")
                        failed_symbols.append(symbol)
                except concurrent.futures.TimeoutError:
                    logger.error(f"Timeout processing {symbol}")
                    failed_symbols.append(symbol)
                except Exception as e:
                    logger.error(f"Error processing {symbol}: {e}")
                    failed_symbols.append(symbol)
                finally:
                    pbar.update(1)
                    pbar.set_postfix({"Success": len(all_results), "Failed": len(failed_symbols)})

    # Save results
    if all_results:
        try:
            new_df = pd.DataFrame(all_results)
            output_df = pd.concat([output_df, new_df], ignore_index=True)

            # Ensure data directory exists
            Path(PROCESS_DATA_FILE_PATH).parent.mkdir(parents=True, exist_ok=True)
            output_df.to_excel(PROCESS_DATA_FILE_PATH, index=False)

            logger.info(
                f"Successfully saved {len(all_results)} new records to {PROCESS_DATA_FILE_PATH}"
            )
        except Exception as e:
            logger.error(f"Error saving results: {e}")
            raise

    if failed_symbols:
        logger.warning(
            f"Failed to process {len(failed_symbols)} symbols: {failed_symbols[:10]}{'...' if len(failed_symbols) > 10 else ''}"
        )


def get_f1_score(symbol: str) -> float:
    """
    Returns the Piotroski F-Score for the given symbol.

    Args:
        symbol: Stock symbol to analyze

    Returns:
        float: F1 score (0-9) or 0.0 if error occurred
    """
    try:
        if not symbol or not isinstance(symbol, str):
            logger.warning(f"Invalid symbol for F1 calculation: {symbol}")
            return 0.0

        symbol = symbol.strip().upper()
        if not symbol:
            logger.warning("Empty symbol after cleaning for F1 calculation")
            return 0.0

        ticker = EquityTicker(symbol=symbol)
        if not ticker:
            logger.warning(f"Could not create ticker for {symbol}")
            return 0.0

        analysis = FundamentalAnalysis(ticker)
        if not analysis:
            logger.warning(f"Could not create analysis for {symbol}")
            return 0.0

        f1_score = analysis.piotroski_f1_score()

        # Validate F1 score range (should be 0-9)
        if not isinstance(f1_score, (int, float)) or pd.isna(f1_score):
            logger.warning(f"Invalid F1 score type for {symbol}: {type(f1_score)}")
            return 0.0

        f1_score = float(f1_score)
        if f1_score < 0 or f1_score > 9:
            logger.warning(f"F1 score out of range for {symbol}: {f1_score}")
            return 0.0

        return f1_score

    except Exception as e:
        logger.error(f"Error calculating F1 Score for {symbol}: {e}")
        return 0.0


@timing_decorator
def f1_calculator(mcap_threshold: float = 50e9):
    """Calculate Piotroski F1 scores for symbols above market cap threshold."""
    if not Path(PROCESS_DATA_FILE_PATH).exists():
        raise FileNotFoundError(f"Process data file {PROCESS_DATA_FILE_PATH} does not exist")

    logger.info(f"Loading data from {PROCESS_DATA_FILE_PATH}")
    try:
        df = pd.read_excel(PROCESS_DATA_FILE_PATH)
        if df.empty:
            raise ValueError("Process data file is empty")
    except Exception as e:
        logger.error(f"Error reading process data file: {e}")
        raise

    # Validate required columns
    required_columns = ["symbol", "market_capitalization"]
    missing_columns = [col for col in required_columns if col not in df.columns]
    if missing_columns:
        raise ValueError(
            f"Missing required columns: {missing_columns}. Available: {df.columns.tolist()}"
        )

    # Initialize F1 score columns
    df[PIOTROSKI_F1_SCORE_COLUMN] = 0.0
    df[PIOTROSKI_F1_SCORE_DATE_COLUMN] = None

    # Filter symbols by market cap threshold
    try:
        # Ensure market_capitalization is numeric
        df["market_capitalization"] = pd.to_numeric(df["market_capitalization"], errors="coerce")
        eligible_df = df[df["market_capitalization"] > mcap_threshold].copy()

        if eligible_df.empty:
            logger.warning(f"No symbols found with market cap > {mcap_threshold:,.0f}")
            df.to_excel(PROCESS_DATA_FILE_PATH, index=False)
            return

        eligible_symbols = eligible_df["symbol"].dropna().tolist()
        logger.info(
            f"Calculating F1 scores for {len(eligible_symbols)} symbols with market cap > {mcap_threshold:,.0f}"
        )

    except Exception as e:
        logger.error(f"Error filtering symbols by market cap: {e}")
        raise

    # Calculate F1 scores using ProcessPoolExecutor
    results = {}
    failed_symbols = []

    with concurrent.futures.ProcessPoolExecutor(max_workers=max_workers) as executor:
        # Submit all tasks
        future_to_symbol = {
            executor.submit(get_f1_score, symbol): symbol for symbol in eligible_symbols
        }

        # Process results with timeout and error handling
        with tqdm(total=len(future_to_symbol), desc="Calculating F1 Scores") as pbar:
            for future in concurrent.futures.as_completed(
                future_to_symbol, timeout=600
            ):  # 10 minute total timeout
                symbol = future_to_symbol[future]
                try:
                    f1_score = future.result(timeout=60)  # 60 second timeout per symbol
                    if isinstance(f1_score, (int, float)) and not pd.isna(f1_score):
                        results[symbol] = float(f1_score)
                    else:
                        logger.warning(f"Invalid F1 score for {symbol}: {f1_score}")
                        results[symbol] = 0.0
                        failed_symbols.append(symbol)
                except concurrent.futures.TimeoutError:
                    logger.error(f"Timeout calculating F1 score for {symbol}")
                    results[symbol] = 0.0
                    failed_symbols.append(symbol)
                except Exception as e:
                    logger.error(f"Error calculating F1 score for {symbol}: {e}")
                    results[symbol] = 0.0
                    failed_symbols.append(symbol)
                finally:
                    pbar.update(1)
                    pbar.set_postfix(
                        {
                            "Calculated": len([v for v in results.values() if v > 0]),
                            "Failed": len(failed_symbols),
                        }
                    )

    # Update DataFrame with results
    current_timestamp = pd.Timestamp.now()
    successful_updates = 0

    for symbol, score in results.items():
        try:
            mask = df["symbol"] == symbol
            if mask.any():
                df.loc[mask, PIOTROSKI_F1_SCORE_COLUMN] = score
                df.loc[mask, PIOTROSKI_F1_SCORE_DATE_COLUMN] = current_timestamp
                if score > 0:
                    successful_updates += 1
        except Exception as e:
            logger.error(f"Error updating F1 score for {symbol}: {e}")

    # Save results
    try:
        df.to_excel(PROCESS_DATA_FILE_PATH, index=False)
        logger.info(f"Successfully updated F1 scores for {successful_updates} symbols")

        if failed_symbols:
            logger.warning(f"Failed to calculate F1 scores for {len(failed_symbols)} symbols")

        # Log some statistics
        valid_scores = df[df[PIOTROSKI_F1_SCORE_COLUMN] > 0][PIOTROSKI_F1_SCORE_COLUMN]
        if not valid_scores.empty:
            logger.info(
                f"F1 Score Statistics - Mean: {valid_scores.mean():.2f}, Max: {valid_scores.max():.2f}, Min: {valid_scores.min():.2f}"
            )

    except Exception as e:
        logger.error(f"Error saving F1 score results: {e}")
        raise


@timing_decorator
def breakout_scanner(lower_rolling_window: int, upper_rolling_window: int, breakout_type: str):
    """
    Scan stocks for Pullback in Uptrend + Breakout Confirmation.

    Args:
        lower_rolling_window: Short-term moving average period
        upper_rolling_window: Long-term moving average period
        breakout_type: Type of breakout to scan for
    """
    if not Path(PROCESS_DATA_FILE_PATH).exists():
        raise FileNotFoundError(f"Process data file {PROCESS_DATA_FILE_PATH} does not exist")

    # Validate parameters
    if lower_rolling_window <= 0 or upper_rolling_window <= 0:
        raise ValueError("Rolling windows must be positive integers")
    if lower_rolling_window >= upper_rolling_window:
        raise ValueError("Lower rolling window must be less than upper rolling window")
    if not breakout_type or not isinstance(breakout_type, str):
        raise ValueError("Breakout type must be a non-empty string")

    logger.info(
        f"Starting breakout scanner: {breakout_type} ({lower_rolling_window}/{upper_rolling_window})"
    )

    try:
        df = pd.read_excel(PROCESS_DATA_FILE_PATH)
        if df.empty:
            raise ValueError("Process data file is empty")
    except Exception as e:
        logger.error(f"Error reading process data file: {e}")
        raise

    # Validate required columns
    required_columns = ["symbol", PIOTROSKI_F1_SCORE_COLUMN]
    missing_columns = [col for col in required_columns if col not in df.columns]
    if missing_columns:
        raise ValueError(f"Missing required columns: {missing_columns}")

    # Initialize breakout columns
    breakout_type_column = BREAKOUT_TYPE_COLUMN.format(breakout_type=breakout_type)
    breakout_type_date_column = BREAKOUT_DATE_COLUMN.format(breakout_type=breakout_type)
    df[breakout_type_column] = False
    df[breakout_type_date_column] = None

    # Filter by F1 threshold
    try:
        df[PIOTROSKI_F1_SCORE_COLUMN] = pd.to_numeric(
            df[PIOTROSKI_F1_SCORE_COLUMN], errors="coerce"
        )
        eligible_df = df[df[PIOTROSKI_F1_SCORE_COLUMN] > F1_THRESHOLD].copy()

        if eligible_df.empty:
            logger.warning(f"No symbols found with F1 score > {F1_THRESHOLD}")
            df.to_excel(PROCESS_DATA_FILE_PATH, index=False)
            return

        eligible_symbols = eligible_df["symbol"].dropna().tolist()
        logger.info(f"Scanning {len(eligible_symbols)} symbols with F1 score > {F1_THRESHOLD}")

    except Exception as e:
        logger.error(f"Error filtering symbols by F1 score: {e}")
        raise

    # Scan for breakouts
    breakout_stocks = []
    failed_symbols = []

    def analyze_symbol_for_breakout(symbol):
        """Analyze a single symbol for breakout patterns."""
        try:
            ticker = EquityTicker(symbol)
            hist = ticker.get_historical_data(years_ago=1)

            if hist is None or hist.empty:
                logger.warning(f"No historical data for {symbol}")
                return False, "No data"

            # Check if we have enough data
            required_periods = max(upper_rolling_window, 20) + 10
            if len(hist) < required_periods:
                logger.warning(
                    f"Insufficient data for {symbol} (need {required_periods}, got {len(hist)})"
                )
                return False, "Insufficient data"

            lower_sma_col = f"SMA{lower_rolling_window}"
            upper_sma_col = f"SMA{upper_rolling_window}"

            try:
                # Calculate moving averages and volume
                hist["EMA20"] = hist["Close"].ewm(span=20).mean()
                hist[lower_sma_col] = hist["Close"].rolling(window=lower_rolling_window).mean()
                hist[upper_sma_col] = hist["Close"].rolling(window=upper_rolling_window).mean()
                hist["VolumeSMA20"] = hist["Volume"].rolling(window=20).mean()

                # Remove rows with NaN values from moving averages
                hist = hist.dropna()

                if len(hist) < 10:
                    return False, "Insufficient clean data"

            except Exception as e:
                logger.error(f"Error calculating indicators for {symbol}: {e}")
                return False, f"Calculation error: {e}"

            try:
                # Confirm long-term uptrend (lower SMA > upper SMA)
                if hist[lower_sma_col].iloc[-1] <= hist[upper_sma_col].iloc[-1]:
                    return False, "Not in uptrend"

                # Pullback condition: 2+ closes below EMA20 in last 4 candles
                if len(hist) < 5:
                    return False, "Insufficient data for pullback analysis"

                recent_close = hist["Close"].iloc[-5:-1]
                recent_ema20 = hist["EMA20"].iloc[-5:-1]
                pullback = (recent_close < recent_ema20).sum() >= 2
                if not pullback:
                    return False, "No pullback pattern"

                # Breakout confirmation: last close > recent high & volume spike
                if len(hist) < 10:
                    return False, "Insufficient data for breakout analysis"

                last_close = hist["Close"].iloc[-1]
                recent_high = hist["Close"].iloc[-10:-1].max()
                last_volume = hist["Volume"].iloc[-1]
                avg_volume = hist["VolumeSMA20"].iloc[-1]

                if (
                    pd.isna(last_close)
                    or pd.isna(recent_high)
                    or pd.isna(last_volume)
                    or pd.isna(avg_volume)
                ):
                    return False, "Missing price/volume data"

                price_breakout = last_close > recent_high
                volume_spike = last_volume > avg_volume

                if price_breakout and volume_spike:
                    return True, "Breakout confirmed"
                elif price_breakout:
                    return False, "Price breakout without volume"
                else:
                    return False, "No price breakout"

            except (IndexError, KeyError) as e:
                logger.error(f"Data access error for {symbol}: {e}")
                return False, f"Data access error: {e}"

        except Exception as e:
            logger.error(f"Error analyzing {symbol}: {e}")
            return False, f"Analysis error: {e}"

    # Process symbols with progress tracking
    with tqdm(total=len(eligible_symbols), desc=f"Scanning for {breakout_type}") as pbar:
        for symbol in eligible_symbols:
            pbar.set_description(f"Scanning {symbol} for {breakout_type}")
            try:
                is_breakout = analyze_symbol_for_breakout(symbol)[0]
                if is_breakout:
                    breakout_stocks.append(symbol)
                    pbar.set_postfix(
                        {"Breakouts": len(breakout_stocks), "Failed": len(failed_symbols)}
                    )
            except Exception as e:
                logger.error(f"Unexpected error with {symbol}: {e}")
                failed_symbols.append(symbol)
            finally:
                pbar.update(1)

    # Update DataFrame with results
    current_timestamp = pd.Timestamp.now()
    try:
        df[breakout_type_column] = df["symbol"].isin(breakout_stocks)
        df[breakout_type_date_column] = current_timestamp
        df.to_excel(PROCESS_DATA_FILE_PATH, index=False)

        logger.info(
            f"Breakout scan complete: {len(breakout_stocks)} breakouts found out of {len(eligible_symbols)} symbols"
        )
        if breakout_stocks:
            logger.info(
                f"Breakout symbols: {', '.join(breakout_stocks[:10])}{'...' if len(breakout_stocks) > 10 else ''}"
            )
        if failed_symbols:
            logger.warning(f"Failed to analyze {len(failed_symbols)} symbols")

    except Exception as e:
        logger.error(f"Error saving breakout results: {e}")
        raise


@timing_decorator
def swings_scanner(window=5):
    """
    Reads stock symbols from an Excel file and returns the last 3 swing high levels for each.
    """
    # Initialize results list and read data first
    try:
        if not Path(PROCESS_DATA_FILE_PATH).exists():
            logger.error(f"Process data file {PROCESS_DATA_FILE_PATH} does not exist.")
            return

        df = pd.read_excel(PROCESS_DATA_FILE_PATH)
        if "symbol" not in df.columns:
            logger.error("Symbol column not found in the DataFrame.")
            return

        symbols = df["symbol"].dropna().tolist()
        if not symbols:
            logger.warning("No symbols found to process.")
            return

    except Exception as e:
        logger.error(f"Error reading Excel file: {e}")
        return

    # Thread-safe results collection using lock
    results = []
    results_lock = concurrent.futures.threading.Lock()

    def process_symbol(symbol):
        local_results = []
        try:
            ticker = EquityTicker(symbol)
            hist = ticker.get_historical_data(years_ago=1)

            if hist is None or hist.empty:
                logger.warning(f"No historical data found for {symbol}")
                return

            if len(hist) < window * 2 + 1:
                logger.warning(
                    f"Insufficient data for {symbol} (need at least {window * 2 + 1} records)"
                )
                return

            last_price = hist["Close"].iloc[-1]
            swing_highs = []
            swing_lows = []

            for i in range(window, len(hist) - window):
                try:
                    high = hist["High"].iloc[i]
                    low = hist["Low"].iloc[i]
                    date = hist["Date"].iloc[i] if "Date" in hist.columns else hist.index[i]
                    date_str = str(date)

                    # Check for swing high
                    left_max = hist["High"].iloc[i - window : i].max()
                    right_max = hist["High"].iloc[i + 1 : i + window + 1].max()
                    if high > left_max and high > right_max:
                        swing_highs.append((symbol, date_str, "swing_high", high))

                    # Check for swing low
                    left_min = hist["Low"].iloc[i - window : i].min()
                    right_min = hist["Low"].iloc[i + 1 : i + window + 1].min()
                    if low < left_min and low < right_min:
                        swing_lows.append((symbol, date_str, "swing_low", low))

                except (IndexError, KeyError) as e:
                    logger.warning(f"Data access error for {symbol} at index {i}: {e}")
                    continue

            # Filter and sort swing highs (above current price)
            swing_highs = [x for x in swing_highs if x[3] > last_price]
            swing_highs.sort(key=lambda x: pd.to_datetime(x[1]), reverse=True)
            swing_highs = swing_highs[:3]

            # Filter and sort swing lows (below current price)
            swing_lows = [x for x in swing_lows if x[3] < last_price]
            swing_lows.sort(key=lambda x: pd.to_datetime(x[1]), reverse=True)
            swing_lows = swing_lows[:3]

            local_results.extend(swing_highs)
            local_results.extend(swing_lows)

            # Thread-safe addition to results
            with results_lock:
                results.extend(local_results)

        except Exception as e:
            logger.error(f"Error processing {symbol}: {e}")

        return len(local_results)

    # Process symbols using ThreadPoolExecutor (better for I/O-bound tasks)
    with concurrent.futures.ThreadPoolExecutor(
        max_workers=min(max_workers, len(symbols))
    ) as executor:
        try:
            # Submit all tasks and collect futures
            futures = {executor.submit(process_symbol, symbol): symbol for symbol in symbols}

            # Process completed tasks with progress bar
            completed_tasks = 0
            total_swings_found = 0

            with tqdm(total=len(symbols), desc="Scanning for Swings") as pbar:
                for future in concurrent.futures.as_completed(futures):
                    symbol = futures[future]
                    try:
                        swings_count = future.result(timeout=30)  # 30 second timeout per symbol
                        if swings_count:
                            total_swings_found += swings_count
                    except concurrent.futures.TimeoutError:
                        logger.warning(f"Timeout processing {symbol}")
                    except Exception as e:
                        logger.error(f"Error processing {symbol}: {e}")
                    finally:
                        completed_tasks += 1
                        pbar.update(1)
                        pbar.set_postfix(
                            {"Swings Found": total_swings_found, "Completed": completed_tasks}
                        )

        except Exception as e:
            logger.error(f"Error in ThreadPoolExecutor: {e}")
            return

    # Create DataFrame from results
    if not results:
        logger.warning("No swing data found for any symbols.")
        return

    try:
        # Sort results by symbol and date for better organization
        results.sort(key=lambda x: (x[0], pd.to_datetime(x[1])))
        df = pd.DataFrame(results, columns=["symbol", "Date", "Swing Type", "Swing Price"])

        logger.info(
            f"Found {len(results)} total swing points for {len({r[0] for r in results})} symbols"
        )

        # Save to Excel file
        sheet_name = f"Swings_{window}"
        try:
            with pd.ExcelWriter(
                PROCESS_DATA_FILE_PATH, engine="openpyxl", mode="a", if_sheet_exists="replace"
            ) as writer:
                df.to_excel(writer, sheet_name=sheet_name, index=False)
            logger.info(f"Successfully saved swing data to sheet '{sheet_name}'")

        except Exception as e:
            logger.error(f"Error saving to Excel: {e}")
            # Fallback: save as CSV
            backup_file = Path(PROCESS_DATA_FILE_PATH).parent / f"swings_backup_{window}.csv"
            df.to_csv(backup_file, index=False)
            logger.info(f"Saved backup to {backup_file}")

    except Exception as e:
        logger.error(f"Error creating DataFrame or saving results: {e}")


# Luigi task classes are defined in this file (main.py)
# They are imported by run.py for execution


# Note: Direct execution moved to run.py
# This file now serves as a library module for Luigi pipeline components
# Use: python run.py --mode cli  (to run CLI pipeline)
# Pipeline execution is now centralized in pipeline_runner.py

if __name__ == "__main__":
    try:
        logger.info("Starting equity analysis pipeline...")
        log_memory_usage("startup")

        # Run Luigi pipeline with optimized settings
        luigi.run(
            [
                "Step3",  # Run all steps up to Step3
                "--local-scheduler",  # Use local scheduler
                "--workers",
                str(max(1, max_workers // 2)),  # Use half the workers for Luigi coordination
                "--keep-alive",  # Keep Luigi alive for faster subsequent runs
                "--log-level",
                "INFO",
            ]
        )

        logger.info("Equity analysis pipeline completed successfully")
        log_memory_usage("completion")

    except KeyboardInterrupt:
        logger.info("Pipeline interrupted by user")
    except Exception as e:
        logger.error(f"Pipeline failed: {e}")
        log_memory_usage("error")
        raise
    finally:
        # Cleanup any remaining resources
        logger.info("Pipeline execution finished")
