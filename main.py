import concurrent.futures
import logging
import multiprocessing
import shutil
from concurrent.futures import Future
from datetime import datetime
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

import luigi
import pandas as pd
from tqdm import tqdm

from global_constants import (
    BREAKOUT_DATE_COLUMN,
    BREAKOUT_TYPE_COLUMN,
    F1_THRESHOLD,
    PIOTROSKI_F1_SCORE_COLUMN,
    PIOTROSKI_F1_SCORE_DATE_COLUMN,
    PROCESS_DATA_FILE_PATH,
)
from yfinance_data.equities import EquityTicker
from yfinance_data.fundamentals import FundamentalAnalysis

# Configure logging
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

log_handler = TimedRotatingFileHandler(
    filename="luigi.log",
    when="midnight",  # Rotate at midnight
    interval=1,
    backupCount=7,  # Keep 7 days of logs
    encoding="utf-8",
    delay=False,
)
log_formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
log_handler.setFormatter(log_formatter)
logger.handlers.clear()  # Remove any existing handlers
logger.addHandler(log_handler)

max_workers = multiprocessing.cpu_count() - 1


def get_equity_info(symbol: str) -> float:
    """
    Returns the market capitalization of the given symbol.
    """
    return EquityTicker(symbol=symbol).model_dump()


def gather_equity_info(csv_file_path: str):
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
    existing_symbols = (
        output_df["symbol"].tolist() if "symbol" in output_df.columns else []
    )

    with concurrent.futures.ProcessPoolExecutor(max_workers=max_workers) as executor:
        futures: dict[str, Future[dict]] = {}

        # Submit tasks to the executor
        futures = {
            row["SYMBOL"]: executor.submit(get_equity_info, symbol=row["SYMBOL"])
            for _, row in df.iterrows()
            if row["SYMBOL"] not in existing_symbols
        }

        # Process the results as they complete
        all_results = []
        pbar = tqdm(total=len(futures), desc="Updating market capitalization")
        for symbol, future in futures.items():
            try:
                result: dict = future.result()
                pbar.update(1)
                if result:
                    all_results.append(result)
            except Exception as e:
                logger.error(f"Error processing {symbol}: {e}")
    pbar.close()

    # create new DataFrame from all_results
    if all_results:
        new_df = pd.DataFrame(all_results)
        output_df = pd.concat([output_df, new_df], ignore_index=True)
        output_df.to_excel(PROCESS_DATA_FILE_PATH, index=False)


def get_f1_score(symbol: str) -> float:
    """
    Returns the Piotroski F-Score for the given symbol.
    """
    try:
        ticker = EquityTicker(symbol=symbol)
        analysis = FundamentalAnalysis(ticker)
        return analysis.piotroski_f1_score()
    except Exception as e:
        logger.error(f"Error calculating F1 Score for {symbol}: {e}")
        return 0.0  # Return a default value in case of error


def f1_calculator(mcap_threshold: float = 50e9):
    df = pd.read_excel(PROCESS_DATA_FILE_PATH)
    df[PIOTROSKI_F1_SCORE_COLUMN] = 0.0
    df[PIOTROSKI_F1_SCORE_DATE_COLUMN] = None

    # Ensure the 'symbol' column exists
    if "symbol" not in df.columns:
        raise ValueError("The DataFrame must contain a 'symbol' column.")

    # Create a ThreadPoolExecutor with a maximum of 10 threads
    with concurrent.futures.ProcessPoolExecutor(max_workers=max_workers) as executor:
        futures: dict[str, Future[float]] = {
            symbol: executor.submit(get_f1_score, symbol=symbol)
            for symbol in df["symbol"].tolist()
            if df.loc[df["symbol"] == symbol, "market_capitalization"].values[0]
            > mcap_threshold
        }

        # Process the results as they complete
        for symbol, future in tqdm(
            futures.items(), desc="Calculating F1 Scores", total=len(futures)
        ):
            try:
                f1_score = future.result()
                df.loc[df["symbol"] == symbol, PIOTROSKI_F1_SCORE_COLUMN] = f1_score
            except Exception as e:
                logger.error(f"Error processing {symbol}: {e}")

    # Update the F1 Score Date column with the current timestamp
    df[PIOTROSKI_F1_SCORE_DATE_COLUMN] = pd.Timestamp.now()

    # Save the DataFrame to the Excel file
    df.to_excel(PROCESS_DATA_FILE_PATH, index=False)


def breakout_scanner(  # pylint: disable=too-many-locals
    lower_rolling_window: int, upper_rolling_window: int, breakout_type: str
):
    """
    Step4: Scan stocks for Pullback in Uptrend + Breakout Confirmation.
    """
    df = pd.read_excel(PROCESS_DATA_FILE_PATH)
    # drop breakout_type column if it exists
    breakout_type_column = BREAKOUT_TYPE_COLUMN.format(breakout_type=breakout_type)
    df[breakout_type_column] = False
    breakout_type_date_column = BREAKOUT_DATE_COLUMN.format(breakout_type=breakout_type)

    df = df[df[PIOTROSKI_F1_SCORE_COLUMN] > F1_THRESHOLD]

    breakout_stocks = []
    pbar = tqdm(total=len(df))
    for symbol in df["symbol"].tolist():
        pbar.set_description(desc=f"Scanning {symbol} for {breakout_type.title()}")
        try:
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
            logger.error(f"Error with {symbol}: {e}")

    pbar.close()
    df[breakout_type_column] = df["symbol"].isin(breakout_stocks)
    df[breakout_type_date_column] = pd.Timestamp.now()
    df.to_excel(PROCESS_DATA_FILE_PATH, index=False)


def swings_scanner(window=5):
    """
    Reads stock symbols from an Excel file and returns the last 3 swing high levels for each.
    """

    def process_symbol(symbol):
        try:
            ticker = EquityTicker(symbol)
            hist = ticker.get_historical_data(years_ago=1)
            last_price = hist["Close"].iloc[-1]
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

            # limit swing highs to those above last price
            swing_highs = [x for x in swing_highs if x[3] > last_price]
            # sort by date to ensure the latest swings are considered
            swing_highs.sort(key=lambda x: x[1], reverse=True)
            # limit to latest 3 swings
            swing_highs = swing_highs[:3]
            # limit swing lows to those below last price
            swing_lows = [x for x in swing_lows if x[3] < last_price]
            # sort by date to ensure the latest swings are considered
            swing_lows.sort(key=lambda x: x[1], reverse=True)
            # limit to latest 3 swings
            swing_lows = swing_lows[:3]
            # print(symbol, swing_highs, swing_lows)

            results.extend(swing_highs)
            results.extend(swing_lows)

            # sort results by symbol and date
            results.sort(key=lambda x: (x[0], x[1]))
        except Exception as e:
            logger.error(f"Error with {symbol}: {e}")

    try:
        results = []
        df = pd.read_excel(PROCESS_DATA_FILE_PATH)
        symbols = df["symbol"].tolist()
    except Exception as e:
        logger.error(f"Error reading Excel file: {e}")

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        try:
            list(
                tqdm(
                    executor.map(process_symbol, symbols),
                    desc="Scanning for Swings",
                    total=len(symbols),
                )
            )
        except Exception as e:
            logger.error(f"Error processing symbol: {e}")
    df = pd.DataFrame(results, columns=["symbol", "Date", "Swing Type", "Swing Price"])

    # create a new sheet in the same Excel file if does not exist
    # if the sheet exists, it will be overwritten
    with pd.ExcelWriter(
        PROCESS_DATA_FILE_PATH, engine="openpyxl", mode="a", if_sheet_exists="replace"
    ) as writer:
        df.to_excel(
            writer,
            sheet_name=f"Swings_{window}",
            index=False,
        )


class Step0(luigi.Task):
    # take cli input for csv file path
    csv_file_path = luigi.Parameter(
        default=r"C:\Users\ekaks\OneDrive\Documents\equity project\MW-NIFTY-TOTAL-MARKET-04-Jun-2025.csv"
    )

    def run(self):
        if not self.csv_file_path:
            raise ValueError("CSV file path must be provided.")
        try:
            gather_equity_info(self.csv_file_path)
        except Exception as e:
            logger.error(f"Error in Step0: {e}")

    def complete(self):
        csv_df = pd.read_csv(self.csv_file_path)
        columns = [col.replace("\n", "").strip() for col in csv_df.columns.tolist()]
        csv_df.columns = columns

        if "SYMBOL" not in csv_df.columns:
            logger.error(
                "Available columns in the CSV file: %s", csv_df.columns.tolist()
            )
            raise ValueError(
                f"The CSV file {self.csv_file_path} does not contain a 'SYMBOL' column."
            )

        all_symbols = csv_df["SYMBOL"].tolist()
        if not all_symbols:
            logger.warning(f"No symbols found in the CSV file {self.csv_file_path}.")
            return False

        if not Path(PROCESS_DATA_FILE_PATH).exists():
            df = pd.DataFrame(columns=["symbol"])
            df.to_excel(PROCESS_DATA_FILE_PATH, index=False)

        df = pd.read_excel(PROCESS_DATA_FILE_PATH)
        if "symbol" not in df.columns:
            df["symbol"] = pd.Series(dtype="str")

        processed_symbols = df["symbol"].tolist()
        if not processed_symbols:
            logger.warning("No symbols found in the processed dataFrame")
            return False

        # Check if all symbols in the CSV file are processed
        all_processed = all(symbol in processed_symbols for symbol in all_symbols)
        return all_processed

    def output(self):
        return luigi.LocalTarget(PROCESS_DATA_FILE_PATH)


class Step1(luigi.Task):
    """
    Step 1: Calculate Piotroski F-Score.
    """

    def requires(self):
        return Step0()

    def run(self):
        try:
            # Backup the existing file if it exists
            if Path(PROCESS_DATA_FILE_PATH).exists():
                # Create a backup with a timestamp
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                backup_path = PROCESS_DATA_FILE_PATH.with_suffix(
                    f".backup {timestamp}.xlsx"
                )
                shutil.copy2(PROCESS_DATA_FILE_PATH, backup_path)
                logger.info(f"Existing file backed up as {backup_path}")

            f1_calculator(mcap_threshold=50e9)
        except Exception as e:
            logger.error(f"Error in Step1: {e}")

    def output(self):
        return luigi.LocalTarget(PROCESS_DATA_FILE_PATH)

    def complete(self):
        if not Path(PROCESS_DATA_FILE_PATH).exists():
            logger.warning(f"File {PROCESS_DATA_FILE_PATH} does not exist.")
            return False

        df = pd.read_excel(PROCESS_DATA_FILE_PATH)
        if PIOTROSKI_F1_SCORE_COLUMN not in df.columns:
            logger.warning(
                f"Column {PIOTROSKI_F1_SCORE_COLUMN} not found in DataFrame."
            )
            return False

        if PIOTROSKI_F1_SCORE_DATE_COLUMN not in df.columns:
            logger.warning(
                f"Column {PIOTROSKI_F1_SCORE_DATE_COLUMN} not found in DataFrame."
            )
            return False

        max_f1_score = df[PIOTROSKI_F1_SCORE_COLUMN].max()
        logger.info(f"Max F1 Score: {max_f1_score}")
        if max_f1_score == 0.0:
            logger.warning("No valid F1 Scores found.")
            return False

        # F1 Score date column max value should not be before 1st month of every quarter
        f1_score_date: pd.Timestamp = df[PIOTROSKI_F1_SCORE_DATE_COLUMN].max()
        if not isinstance(f1_score_date, pd.Timestamp):
            logger.warning("F1 Score date is None.")
            return False
        logger.info(f"Last F1 Score date: {f1_score_date}")

        current_quarter = (datetime.now().month - 1) // 3 + 1
        logger.info(f"Current quarter: {current_quarter}")
        if f1_score_date.month < (current_quarter - 1) * 3 + 1:
            logger.warning(
                f"F1 Score date {f1_score_date} is not in the current quarter."
            )
            return False

        return True


class Step2(luigi.Task):
    """
    Step 2: Scan for Breakouts.
    """

    lower_rolling_window = luigi.IntParameter(default=20)
    upper_rolling_window = luigi.IntParameter(default=50)
    breakout_type = luigi.Parameter(default="Classic Breakout")

    def requires(self):
        return Step1()

    def run(self):
        try:
            breakout_scanner(
                self.lower_rolling_window,
                self.upper_rolling_window,
                self.breakout_type,
            )
        except Exception as e:
            logger.error(f"Error in Step2: {e}")

    def complete(self):
        if not Path(PROCESS_DATA_FILE_PATH).exists():
            logger.warning(f"File {PROCESS_DATA_FILE_PATH} does not exist.")
            return False

        df = pd.read_excel(PROCESS_DATA_FILE_PATH)

        breakout_type_column = BREAKOUT_TYPE_COLUMN.format(
            breakout_type=self.breakout_type
        )
        if breakout_type_column not in df.columns:
            logger.warning(f"Column {breakout_type_column} not found in DataFrame.")
            return False

        breakout_date_column = BREAKOUT_DATE_COLUMN.format(
            breakout_type=self.breakout_type
        )
        # check if the date column is older than 1 day
        if breakout_date_column not in df.columns:
            logger.warning(f"Column {breakout_date_column} not found in DataFrame.")
            return False

        logger.info(f"Checking if {breakout_date_column} is recent...")
        return df[breakout_date_column].max() > pd.Timestamp.now() - pd.Timedelta(
            days=1
        )

    def output(self):
        return luigi.LocalTarget(PROCESS_DATA_FILE_PATH)


class Step3(luigi.Task):
    """
    Step 3: Scan for Swing Highs and Lows.
    """

    window = luigi.IntParameter(default=5)

    def requires(self):
        return Step2()

    def run(self):
        try:
            swings_scanner(self.window)
        except Exception as e:
            logger.error(f"Error in Step3: {e}")


if __name__ == "__main__":
    luigi.run(["Step3", "--local-scheduler", "--workers", "1"])
    # breakout_scanner(20, 50, "Classic")
