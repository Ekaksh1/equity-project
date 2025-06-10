import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path

import pandas as pd
from tqdm import tqdm

from global_constants import PROCESS_DATA_FILE_PATH
from yfinance_data.equities import EquityTicker
from yfinance_data.fundamentals import FundamentalAnalysis


def step1(csv_file_path: str, threshold: float = 50e9):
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


def step2():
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

    with ProcessPoolExecutor(max_workers=multiprocessing.cpu_count() - 1) as executor:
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
    step2()
