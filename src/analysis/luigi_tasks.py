#!/usr/bin/env python3
"""
Luigi Task Definitions for Equity Analysis Pipeline

This module contains all Luigi task classes for the equity analysis pipeline:
- Step0: Gather equity information from CSV symbols
- Step1: Calculate Piotroski F-Score
- Step2: Scan for breakouts
- Step3: Scan for swing highs and lows
"""

import logging
import shutil
from datetime import datetime
from pathlib import Path

import luigi
import pandas as pd

from src.core.global_constants import (
    BREAKOUT_DATE_COLUMN,
    BREAKOUT_TYPE_COLUMN,
    PIOTROSKI_F1_SCORE_COLUMN,
    PIOTROSKI_F1_SCORE_DATE_COLUMN,
    PROCESS_DATA_FILE_PATH,
    get_current_csv_file,
)

# Import functions from main.py that tasks depend on
# These imports will fail gracefully if the functions don't exist
try:
    from src.analysis.main import (
        breakout_scanner,
        f1_calculator,
        gather_equity_info,
        swings_scanner,
    )
except ImportError:
    # Define minimal stub functions to prevent import errors
    def gather_equity_info(csv_file_path):
        raise NotImplementedError("gather_equity_info function not available")

    def f1_calculator(mcap_threshold=50e9):
        raise NotImplementedError("f1_calculator function not available")

    def breakout_scanner(lower_window, upper_window, breakout_type):
        raise NotImplementedError("breakout_scanner function not available")

    def swings_scanner(window=5):
        raise NotImplementedError("swings_scanner function not available")


# Configure logging
logger = logging.getLogger(__name__)


class Step0(luigi.Task):
    """
    Step 0: Gather equity information from CSV symbols.

    This task reads a CSV file containing stock symbols and gathers
    comprehensive equity information for each symbol, saving the results
    to the process data file.
    """

    # take cli input for csv file path
    csv_file_path = luigi.Parameter(default="")

    def run(self):
        try:
            # Use provided csv_file_path or get from global state
            actual_csv_path = self.csv_file_path
            if not actual_csv_path:
                global_csv = get_current_csv_file()
                if not global_csv:
                    logger.error("No CSV file path provided and no uploaded file found.")
                    raise ValueError("No CSV file path provided and no uploaded file found.")
                actual_csv_path = str(global_csv)

            if not Path(actual_csv_path).exists():
                logger.error(f"CSV file {actual_csv_path} does not exist.")
                raise FileNotFoundError(f"CSV file {actual_csv_path} does not exist.")

            gather_equity_info(actual_csv_path)
            logger.info("Step0 completed successfully.")

        except FileNotFoundError as e:
            logger.error(f"File not found in Step0: {e}")
            raise
        except PermissionError as e:
            logger.error(f"Permission denied in Step0: {e}")
            raise
        except ValueError as e:
            logger.error(f"Value error in Step0: {e}")
            raise
        except Exception as e:
            logger.error(f"Unexpected error in Step0: {e}")
            raise

    def complete(self):
        try:
            # Use provided csv_file_path or get from global state
            actual_csv_path = self.csv_file_path
            if not actual_csv_path:
                global_csv = get_current_csv_file()
                if not global_csv:
                    logger.warning("No CSV file path provided and no uploaded file found.")
                    return False
                actual_csv_path = str(global_csv)

            # Check if CSV file exists
            if not Path(actual_csv_path).exists():
                logger.error(f"CSV file {actual_csv_path} does not exist.")
                return False

            csv_df = pd.read_csv(actual_csv_path)
            # Clean column names - remove newlines and whitespace
            columns = [
                col.replace("\n", "").replace("\r", "").strip() for col in csv_df.columns.tolist()
            ]
            csv_df.columns = columns

            if "SYMBOL" not in csv_df.columns:
                logger.error("Available columns in the CSV file: %s", csv_df.columns.tolist())
                return False

            all_symbols = csv_df["SYMBOL"].tolist()
            if not all_symbols:
                logger.warning(f"No symbols found in the CSV file {actual_csv_path}.")
                return False

            # Check if process data file exists, create if not
            if not Path(PROCESS_DATA_FILE_PATH).exists():
                try:
                    df = pd.DataFrame(columns=["symbol"])
                    df.to_excel(PROCESS_DATA_FILE_PATH, index=False)
                    logger.info(f"Created new process data file: {PROCESS_DATA_FILE_PATH}")
                except Exception as e:
                    logger.error(f"Failed to create process data file: {e}")
                    return False

            # Read process data file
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

        except pd.errors.EmptyDataError:
            actual_csv_path = self.csv_file_path or str(get_current_csv_file() or "Unknown")
            logger.error(f"CSV file {actual_csv_path} is empty or corrupted.")
            return False
        except pd.errors.ParserError as e:
            actual_csv_path = self.csv_file_path or str(get_current_csv_file() or "Unknown")
            logger.error(f"Error parsing CSV file {actual_csv_path}: {e}")
            return False
        except FileNotFoundError:
            logger.error(f"Process data file {PROCESS_DATA_FILE_PATH} not found.")
            return False
        except PermissionError:
            logger.error("Permission denied accessing files. Check file permissions.")
            return False
        except Exception as e:
            logger.error(f"Unexpected error in Step0.complete(): {e}")
            return False

    def output(self):
        return luigi.LocalTarget(PROCESS_DATA_FILE_PATH)


class Step1(luigi.Task):
    """
    Step 1: Calculate Piotroski F-Score.

    This task calculates the Piotroski F-Score for stocks that meet the
    market capitalization threshold and updates the process data file.
    """

    def requires(self):
        return Step0()

    def run(self):
        try:
            # Check if process data file exists
            if not Path(PROCESS_DATA_FILE_PATH).exists():
                logger.error(
                    f"Process data file {PROCESS_DATA_FILE_PATH} does not exist. Run Step0 first."
                )
                raise FileNotFoundError(
                    f"Process data file {PROCESS_DATA_FILE_PATH} does not exist."
                )

            # Backup the existing file if it exists
            if Path(PROCESS_DATA_FILE_PATH).exists():
                try:
                    # Create a backup with a timestamp
                    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    backup_path = PROCESS_DATA_FILE_PATH.with_suffix(f".backup_{timestamp}.xlsx")
                    shutil.copy2(PROCESS_DATA_FILE_PATH, backup_path)
                    logger.info(f"Existing file backed up as {backup_path}")
                except Exception as backup_error:
                    logger.warning(
                        f"Failed to create backup: {backup_error}. Continuing without backup."
                    )

            f1_calculator(mcap_threshold=50e9)
            logger.info("Step1 completed successfully.")

        except FileNotFoundError as e:
            logger.error(f"File not found in Step1: {e}")
            raise
        except PermissionError as e:
            logger.error(f"Permission denied in Step1: {e}")
            raise
        except ValueError as e:
            logger.error(f"Value error in Step1: {e}")
            raise
        except Exception as e:
            logger.error(f"Unexpected error in Step1: {e}")
            raise

    def output(self):
        return luigi.LocalTarget(PROCESS_DATA_FILE_PATH)

    def complete(self):
        try:
            if not Path(PROCESS_DATA_FILE_PATH).exists():
                logger.warning(f"File {PROCESS_DATA_FILE_PATH} does not exist.")
                return False

            df = pd.read_excel(PROCESS_DATA_FILE_PATH)

            if PIOTROSKI_F1_SCORE_COLUMN not in df.columns:
                logger.warning(f"Column {PIOTROSKI_F1_SCORE_COLUMN} not found in DataFrame.")
                return False

            if PIOTROSKI_F1_SCORE_DATE_COLUMN not in df.columns:
                logger.warning(f"Column {PIOTROSKI_F1_SCORE_DATE_COLUMN} not found in DataFrame.")
                return False

            # Check if F1 score column has any non-null values
            valid_scores = df[PIOTROSKI_F1_SCORE_COLUMN].dropna()
            if valid_scores.empty:
                logger.warning("No valid F1 Scores found (all null values).")
                return False

            max_f1_score = valid_scores.max()
            logger.info(f"Max F1 Score: {max_f1_score}")
            if max_f1_score == 0.0:
                logger.warning("No valid F1 Scores found (all zeros).")
                return False

            # F1 Score date column max value should not be before 1st month of every quarter
            valid_dates = df[PIOTROSKI_F1_SCORE_DATE_COLUMN].dropna()
            if valid_dates.empty:
                logger.warning("No valid F1 Score dates found.")
                return False

            f1_score_date = valid_dates.max()
            if not isinstance(f1_score_date, pd.Timestamp):
                try:
                    f1_score_date = pd.to_datetime(f1_score_date)
                except (ValueError, TypeError):
                    logger.warning(f"Invalid F1 Score date format: {f1_score_date}")
                    return False

            logger.info(f"Last F1 Score date: {f1_score_date}")

            current_quarter = (datetime.now().month - 1) // 3 + 1
            logger.info(f"Current quarter: {current_quarter}")
            if f1_score_date.month < (current_quarter - 1) * 3 + 1:
                logger.warning(f"F1 Score date {f1_score_date} is not in the current quarter.")
                return False

            return True

        except FileNotFoundError:
            logger.error(f"Process data file {PROCESS_DATA_FILE_PATH} not found.")
            return False
        except PermissionError:
            logger.error(f"Permission denied accessing {PROCESS_DATA_FILE_PATH}.")
            return False
        except pd.errors.EmptyDataError:
            logger.error(f"Process data file {PROCESS_DATA_FILE_PATH} is empty.")
            return False
        except Exception as e:
            logger.error(f"Unexpected error in Step1.complete(): {e}")
            return False


class Step2(luigi.Task):
    """
    Step 2: Scan for Breakouts.

    This task scans for breakout patterns in stocks that meet the F-Score
    threshold using configurable parameters for window sizes and breakout type.
    """

    lower_rolling_window = luigi.IntParameter(default=20)
    upper_rolling_window = luigi.IntParameter(default=50)
    breakout_type = luigi.Parameter(default="Classic Breakout")

    def requires(self):
        return Step1()

    def run(self):
        try:
            # Validate parameters
            if self.lower_rolling_window <= 0 or self.upper_rolling_window <= 0:
                logger.error("Rolling windows must be positive integers.")
                raise ValueError("Rolling windows must be positive integers.")

            if self.lower_rolling_window >= self.upper_rolling_window:
                logger.error("Lower rolling window must be less than upper rolling window.")
                raise ValueError("Lower rolling window must be less than upper rolling window.")

            if not self.breakout_type:
                logger.error("Breakout type must be provided.")
                raise ValueError("Breakout type must be provided.")

            # Check if process data file exists
            if not Path(PROCESS_DATA_FILE_PATH).exists():
                logger.error(
                    f"Process data file {PROCESS_DATA_FILE_PATH} does not exist. Run previous steps first."
                )
                raise FileNotFoundError(
                    f"Process data file {PROCESS_DATA_FILE_PATH} does not exist."
                )

            breakout_scanner(
                self.lower_rolling_window,
                self.upper_rolling_window,
                self.breakout_type,
            )
            logger.info("Step2 completed successfully.")

        except FileNotFoundError as e:
            logger.error(f"File not found in Step2: {e}")
            raise
        except ValueError as e:
            logger.error(f"Value error in Step2: {e}")
            raise
        except PermissionError as e:
            logger.error(f"Permission denied in Step2: {e}")
            raise
        except Exception as e:
            logger.error(f"Unexpected error in Step2: {e}")
            raise

    def complete(self):
        try:
            if not Path(PROCESS_DATA_FILE_PATH).exists():
                logger.warning(f"File {PROCESS_DATA_FILE_PATH} does not exist.")
                return False

            df = pd.read_excel(PROCESS_DATA_FILE_PATH)

            breakout_type_column = BREAKOUT_TYPE_COLUMN.format(breakout_type=self.breakout_type)
            if breakout_type_column not in df.columns:
                logger.warning(f"Column {breakout_type_column} not found in DataFrame.")
                return False

            breakout_date_column = BREAKOUT_DATE_COLUMN.format(breakout_type=self.breakout_type)
            # check if the date column is older than 1 day
            if breakout_date_column not in df.columns:
                logger.warning(f"Column {breakout_date_column} not found in DataFrame.")
                return False

            # Check if there are any valid dates in the column
            valid_dates = df[breakout_date_column].dropna()
            if valid_dates.empty:
                logger.warning(f"No valid dates found in {breakout_date_column}.")
                return False

            max_date = valid_dates.max()
            if not isinstance(max_date, pd.Timestamp):
                try:
                    max_date = pd.to_datetime(max_date)
                except (ValueError, TypeError):
                    logger.warning(f"Invalid date format in {breakout_date_column}: {max_date}")
                    return False

            logger.info(f"Checking if {breakout_date_column} is recent... Max date: {max_date}")
            is_recent = max_date > pd.Timestamp.now() - pd.Timedelta(days=1)
            logger.info(f"Date is recent: {is_recent}")
            return is_recent

        except FileNotFoundError:
            logger.error(f"Process data file {PROCESS_DATA_FILE_PATH} not found.")
            return False
        except PermissionError:
            logger.error(f"Permission denied accessing {PROCESS_DATA_FILE_PATH}.")
            return False
        except pd.errors.EmptyDataError:
            logger.error(f"Process data file {PROCESS_DATA_FILE_PATH} is empty.")
            return False
        except Exception as e:
            logger.error(f"Unexpected error in Step2.complete(): {e}")
            return False

    def output(self):
        return luigi.LocalTarget(PROCESS_DATA_FILE_PATH)


class Step3(luigi.Task):
    """
    Step 3: Scan for Swing Highs and Lows.

    This task identifies swing highs and lows for stocks in the portfolio
    and saves them to a separate sheet in the Excel file.
    """

    window = luigi.IntParameter(default=5)

    def requires(self):
        return Step2()

    def complete(self):
        try:
            if not Path(PROCESS_DATA_FILE_PATH).exists():
                logger.warning(f"File {PROCESS_DATA_FILE_PATH} does not exist.")
                return False

            # Check if the swings sheet exists in the Excel file
            sheet_name = f"Swings_{self.window}"
            try:
                with pd.ExcelFile(PROCESS_DATA_FILE_PATH) as xls:
                    if sheet_name not in xls.sheet_names:
                        logger.info(f"Sheet {sheet_name} not found in Excel file.")
                        return False

                    # Read the swings sheet to verify it has data
                    swings_df = pd.read_excel(PROCESS_DATA_FILE_PATH, sheet_name=sheet_name)
                    if swings_df.empty:
                        logger.warning(f"Sheet {sheet_name} is empty.")
                        return False

                    logger.info(f"Found {len(swings_df)} swing records in {sheet_name}.")
                    return True

            except ValueError as e:
                logger.warning(f"Error reading sheet {sheet_name}: {e}")
                return False

        except FileNotFoundError:
            logger.error(f"Process data file {PROCESS_DATA_FILE_PATH} not found.")
            return False
        except PermissionError:
            logger.error(f"Permission denied accessing {PROCESS_DATA_FILE_PATH}.")
            return False
        except Exception as e:
            logger.error(f"Unexpected error in Step3.complete(): {e}")
            return False

    def output(self):
        return luigi.LocalTarget(PROCESS_DATA_FILE_PATH)

    def run(self):
        try:
            # Validate parameters
            if self.window <= 0:
                logger.error("Window size must be a positive integer.")
                raise ValueError("Window size must be a positive integer.")

            if self.window > 50:  # Reasonable upper limit
                logger.warning(
                    f"Window size {self.window} is unusually large. Consider using a smaller window."
                )

            # Check if process data file exists
            if not Path(PROCESS_DATA_FILE_PATH).exists():
                logger.error(
                    f"Process data file {PROCESS_DATA_FILE_PATH} does not exist. Run previous steps first."
                )
                raise FileNotFoundError(
                    f"Process data file {PROCESS_DATA_FILE_PATH} does not exist."
                )

            swings_scanner(self.window)
            logger.info("Step3 completed successfully.")

        except FileNotFoundError as e:
            logger.error(f"File not found in Step3: {e}")
            raise
        except ValueError as e:
            logger.error(f"Value error in Step3: {e}")
            raise
        except PermissionError as e:
            logger.error(f"Permission denied in Step3: {e}")
            raise
        except Exception as e:
            logger.error(f"Unexpected error in Step3: {e}")
            raise
