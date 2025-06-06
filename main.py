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
    ticker = EquityTicker(symbol="RELIANCE.NS")
    analysis = FundamentalAnalysis(ticker)
    value = analysis._operating_cash_flow()
    print(value)


if __name__ == "__main__":
    # csv_file_path = r'C:\Users\ekaks\OneDrive\Documents\equity project\MW-NIFTY-TOTAL-MARKET-04-Jun-2025.csv'
    # threshold = 50e9  # 50 billion
    # step1(csv_file_path, threshold)
    step2()
