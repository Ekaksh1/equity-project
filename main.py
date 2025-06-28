import multiprocessing
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import pandas as pd
from tqdm import tqdm

from global_constants import (
    F1_THRESHOLD,
    PIOTROSKI_F1_SCORE_COLUMN,
    PROCESS_DATA_FILE_PATH,
)
from yfinance_data.equities import EquityTicker
from yfinance_data.fundamentals import FundamentalAnalysis


def mcap_filter(csv_file_path: str, threshold: float = 50e9):
    """
    Filters equity symbols from a CSV file based on a minimum market capitalization threshold and saves the filtered results to an Excel file.
    Args:
        csv_file_path (str): The file path to the input CSV file containing equity symbols and related data.
        threshold (float, optional): The minimum market capitalization required for a symbol to be included in the output. Defaults to 50e9.
    Raises:
        FileNotFoundError: If the specified CSV file does not exist.
    Process:
        - Reads the CSV file and cleans column names.
        - Iterates through each row, creating an EquityTicker object for each symbol.
        - Filters out symbols with market capitalization below the threshold.
        - Saves the filtered symbols to an Excel file specified by PROCESS_DATA_FILE_PATH.
    Notes:
        - Prints a message if no symbols meet the threshold criteria.
        - Assumes the existence of the EquityTicker class and PROCESS_DATA_FILE_PATH constant.
    """

    if not Path(csv_file_path).exists():
        raise FileNotFoundError(f"The file {csv_file_path} does not exist.")

    # Read the input CSV file
    df = pd.read_csv(csv_file_path)
    columns = df.columns.tolist()
    columns = [col.replace("\n", "").strip() for col in columns]
    df.columns = columns

    # load output df
    output_df = pd.DataFrame()
    if Path(PROCESS_DATA_FILE_PATH).exists():
        output_df = pd.read_excel(PROCESS_DATA_FILE_PATH)

    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = {}
        filtered_symbols = []

        # Submit tasks to the executor
        for _, row in tqdm(df.iterrows(), desc="Processing symbols", total=len(df)):
            symbol = row["SYMBOL"]

            # Skip if the symbol is already in the output DataFrame
            if symbol in output_df["symbol"].values:
                continue

            futures[
                executor.submit(EquityTicker(symbol=symbol).market_capitalization)
            ] = symbol

        # Process the results as they complete
        for future in tqdm(as_completed(futures), total=len(futures)):
            result = future.result()
            symbol = futures[future]
            # Filter out symbols with market capitalization below the threshold
            if result >= threshold:
                ticker = EquityTicker(symbol=symbol)
                filtered_symbols.append(ticker.model_dump(mode="json"))

    # save the filtered symbols to an Excel file
    if not filtered_symbols:
        print("No symbols found with market capitalization greater than 50 billion.")
        return
    filtered_df = pd.DataFrame(filtered_symbols)
    filtered_df.to_excel(PROCESS_DATA_FILE_PATH, index=False)


def f1_calculator():
    df = pd.read_excel(PROCESS_DATA_FILE_PATH)
    df[PIOTROSKI_F1_SCORE_COLUMN] = 0.0

    # Ensure the 'symbol' column exists
    if "symbol" not in df.columns:
        raise ValueError("The DataFrame must contain a 'symbol' column.")

    # Create a ThreadPoolExecutor with a maximum of 10 threads
    with ThreadPoolExecutor(max_workers=multiprocessing.cpu_count() - 1) as executor:
        futures = {}
        # Submit tasks to the executor for each symbol
        for symbol in tqdm(
            df["symbol"].tolist(), desc="Processing symbols", total=len(df)
        ):
            futures[symbol] = executor.submit(
                FundamentalAnalysis(EquityTicker(symbol=symbol)).piotroski_f1_score
            )

        # Process the results as they complete
        for symbol, future in tqdm(
            futures.items(), desc="Calculating F1 Scores", total=len(futures)
        ):
            try:
                f1_score = future.result()
                df.loc[df["symbol"] == symbol, PIOTROSKI_F1_SCORE_COLUMN] = f1_score
            except Exception as e:
                print(f"Error processing {symbol}: {e}")

    # Backup the existing file if it exists
    if Path(PROCESS_DATA_FILE_PATH).exists():
        # Create a backup with a timestamp
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = PROCESS_DATA_FILE_PATH.with_suffix(f".backup {timestamp}.xlsx")
        Path(PROCESS_DATA_FILE_PATH).rename(backup_path)
        print(f"Existing file backed up as {backup_path}")

    df.to_excel(PROCESS_DATA_FILE_PATH, index=False)


def breakout_scanner(  # pylint: disable=too-many-locals
    lower_rolling_window: int, upper_rolling_window: int, breakout_type: str
):
    """
    Step4: Scan stocks for Pullback in Uptrend + Breakout Confirmation.
    """
    df = pd.read_excel(PROCESS_DATA_FILE_PATH)
    df = df[df[PIOTROSKI_F1_SCORE_COLUMN] > F1_THRESHOLD]

    breakout_stocks = []
    pbar = tqdm(total=len(df))
    for symbol in df["symbol"].tolist():
        pbar.set_description(
            desc=f"Scanning {symbol} for {breakout_type.title()} Breakout"
        )
        try:  # pylint: disable=too-many-try-statements
            ticker = EquityTicker(symbol)
            hist = ticker.get_historical_data(years_ago=1)

            lower_sma_col = f"SMA{lower_rolling_window}"
            upper_sma_col = f"SMA{upper_rolling_window}"

            # Calculate moving averages and volume
            hist["EMA20"] = hist["Close"].ewm(span=20).mean()
            hist[lower_sma_col] = (
                hist["Close"].rolling(window=lower_rolling_window).mean()
            )
            hist[upper_sma_col] = (
                hist["Close"].rolling(window=upper_rolling_window).mean()
            )
            hist["VolumeSMA20"] = hist["Volume"].rolling(window=20).mean()

            # Confirm long-term Downtrend
            if hist[lower_sma_col].iloc[-1] <= hist[upper_sma_col].iloc[-1]:
                pbar.update(1)
                continue

            # Pullback condition: 2+ closes below EMA20 in last 4 candles
            recent_close = hist["Close"].iloc[-5:-1]
            recent_ema20 = hist["EMA20"].iloc[-5:-1]
            pullback = (recent_close < recent_ema20).sum() >= 2
            if not pullback:
                pbar.update(1)
                continue

            # Breakout confirmation: last close > recent high & volume spike
            last_close = hist["Close"].iloc[-1]
            recent_high = hist["Close"].iloc[-10:-1].max()
            last_volume = hist["Volume"].iloc[-1]
            avg_volume = hist["VolumeSMA20"].iloc[-1]

            breakout = last_close > recent_high and last_volume > avg_volume
            if breakout:
                breakout_stocks.append(symbol)

            pbar.update(1)
        except Exception as e:
            print(f"Error with {symbol}: {e}")

    pbar.close()
    df[f"{breakout_type} Breakout"] = df["symbol"].isin(breakout_stocks)
    df.to_excel(PROCESS_DATA_FILE_PATH, index=False)


def swings_scanner(window=5, lookback=5):
    """
    Reads stock symbols from an Excel file and returns the last 3 swing high levels for each.
    """

    def process_symbol(symbol):
        try:  # pylint: disable=too-many-try-statements
            ticker = EquityTicker(symbol)
            hist = ticker.get_historical_data(years_ago=1)
            swing_highs = []
            swing_lows = []

            for i in range(window, len(hist) - window):
                high = hist["High"].iloc[i]
                low = hist["Low"].iloc[i]
                date = hist["Date"].iloc[i] if "Date" in hist.columns else hist.index[i]
                date_str = str(date)

                if (
                    high > hist["High"].iloc[i - window : i].max()
                    and high > hist["High"].iloc[i + 1 : i + window + 1].max()
                ):
                    swing_highs.append((symbol, date_str, "swing_high", high))

                if (
                    low < hist["Low"].iloc[i - window : i].min()
                    and low < hist["Low"].iloc[i + 1 : i + window + 1].min()
                ):
                    swing_lows.append((symbol, date_str, "swing_low", low))

            results.extend(swing_highs[-lookback:])
            results.extend(swing_lows[-lookback:])

        except Exception as e:
            print(f"Error with {symbol}: {e}")

    try:
        results = []
        df = pd.read_excel(PROCESS_DATA_FILE_PATH)
        symbols = df["symbol"].tolist()
    except Exception as e:
        print(f"Error reading Excel file: {e}")

    with ThreadPoolExecutor(max_workers=10) as executor:
        try:
            list(
                tqdm(
                    executor.map(process_symbol, symbols),
                    desc="Processing symbols",
                    total=len(symbols),
                )
            )
        except Exception as e:
            print(f"Error processing symbol: {e}")
    df = pd.DataFrame(results, columns=["symbol", "Date", "swing_type", "Swing_points"])

    df.to_excel(PROCESS_DATA_FILE_PATH, index=False, sheet_name="Swings")


if __name__ == "__main__":
    pass
