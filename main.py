import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path

import pandas as pd
from tqdm import tqdm

from global_constants import F1_THRESHOLD, PROCESS_DATA_FILE_PATH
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

    # Read the CSV file
    df = pd.read_csv(csv_file_path)
    columns = df.columns.tolist()
    columns = [col.replace("\n", "").strip() for col in columns]
    df.columns = columns

    filtered_symbols = []
    # Iterate through each row in the DataFrame
    # and filter symbols based on market capitalization
    for _, row in tqdm(df.iterrows(), desc="Processing symbols", total=len(df)):
        symbol = row["SYMBOL"]
        ticker = EquityTicker(symbol=symbol)
        # ignore if mcap is less than 50 billion (5000 crores)
        if ticker.market_capitalization < threshold:
            continue
        filtered_symbols.append(ticker.model_dump(mode="json"))

    # save the filtered symbols to an Excel file
    if not filtered_symbols:
        print("No symbols found with market capitalization greater than 50 billion.")
        return
    filtered_df = pd.DataFrame(filtered_symbols)
    filtered_df.to_excel(PROCESS_DATA_FILE_PATH, index=False)


def f1_calculator():
    df = pd.read_excel(PROCESS_DATA_FILE_PATH)
    try:
        latest_year = EquityTicker.get_latest_year()
    except Exception as e:
        raise RuntimeError(
            "Failed to retrieve the latest year for financial data. Ensure that the EquityTicker class is properly configured."
        ) from e

    f1_score_column = f"piotroski_f1_{latest_year}"
    if f1_score_column not in df.columns:
        df[f1_score_column] = 0.0

    with ProcessPoolExecutor(max_workers=multiprocessing.cpu_count()) as executor:
        futures = [
            executor.submit(calculate_f1_score, index, row)
            for index, row in df.iterrows()
        ]
        pbar = tqdm(futures, desc="Calculating F1 Scores", total=len(df))
        for future in pbar:
            index, symbol, f1_score = future.result()
            df.at[index, f1_score_column] = f1_score
            pbar.set_description(f"Calculating F1 Scores for {symbol}")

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
    latest_year = EquityTicker.get_latest_year()
    df = df[df[f"piotroski_f1_{latest_year}"] >= F1_THRESHOLD]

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


def calculate_f1_score(index: int, row: pd.Series):
    try:
        symbol = row["symbol"] or "Unknown"
        ticker = EquityTicker(symbol=symbol)
        fundamental_analysis = FundamentalAnalysis(ticker)
        return index, symbol, fundamental_analysis.piotroski_f1_score()
    except Exception as e:
        print(f"Error processing {symbol}: {e}")
        return index, symbol, None


if __name__ == "__main__":
    # csv_file_path = r"C:\Users\ekaks\OneDrive\Documents\equity project\MW-NIFTY-TOTAL-MARKET-04-Jun-2025.csv"
    # threshold = 50e9  # 50 billion
    # step1(csv_file_path, threshold)
    # step2()
    # step3()
    breakout_scanner(50, 200, "Classic")
    breakout_scanner(21, 55, "Swing")
