import json
import logging
import math
import os
from pathlib import Path
from typing import Optional, Union

# Settings from the environment that could not be used, as messages for the log and Settings.
SETTING_PROBLEMS: list[str] = []


def _number_text(value: float) -> str:
    return f"{value:,.0f}" if float(value).is_integer() else f"{value:g}"


def env_number(name: str, default: float, low: float, high: float = math.inf,
               problems: Optional[list[str]] = None) -> float:
    """A number setting from the environment, or the default when it is missing or unusable."""
    problems = SETTING_PROBLEMS if problems is None else problems
    text = os.getenv(name)
    if text is None or not text.strip():
        return default
    try:
        value = float(text)
    except ValueError:
        problems.append(f"{name}={text!r} is not a number; using {_number_text(default)}")
        return default
    if not math.isfinite(value):
        problems.append(f"{name}={text} is not a usable number; using {_number_text(default)}")
        return default
    if value < low:
        problems.append(f"{name}={text} is below {_number_text(low)}; using {_number_text(default)}")
        return default
    if value > high:
        problems.append(f"{name}={text} is above {_number_text(high)}; using {_number_text(default)}")
        return default
    return value


PROJECT_ROOT: Path = Path(__file__).parent.parent.absolute()
FILE_DIR: Path = (PROJECT_ROOT / os.getenv("TEMP_DIR", "temp")).absolute()
DATA_DIR: Path = (PROJECT_ROOT / os.getenv("DATA_DIR", "data")).absolute()
LOGS_DIR: Path = (PROJECT_ROOT / os.getenv("LOGS_DIR", "logs")).absolute()
PROCESS_DATA_FILE_PATH: Path = (DATA_DIR / "processed_data.xlsx").absolute()
LOG_FILE_PATH: Path = (LOGS_DIR / "equity_analysis.log").absolute()

# The breakout scan looks at stocks with this F-Score (0-9) or more; it skips Weak ones (0-3).
F1_THRESHOLD: float = 4.0
# Checks passed, 0-9, as Piotroski (2000) scores them. This is the score the pages show.
F_SCORE_COLUMN: str = "F-Score"
# The older 50/30/20 weighted score (0-100), kept in the data and downloads for comparison.
WEIGHTED_SCORE_COLUMN: str = "Weighted F-Score"
# What the weighted score's column was called before the 0-9 score; renamed when read.
LEGACY_SCORE_COLUMN: str = "Piotroski F1 Score"
PIOTROSKI_F1_SCORE_DATE_COLUMN: str = "Piotroski F1 Score Date"
F_SCORE_STATUS_COLUMN: str = "F-Score Status"
# How thin the financial cushion is (src/distress.py); low is weak. Empty when not known.
Z_SCORE_COLUMN: str = "Altman Z-Score"
# Promoter shares pledged, as a fraction (src/pledges.py), the filing's quarter (ISO date) and its kind:
# "pledged", or "encumbered" for older filings that count other encumbrances too. Empty when not known.
PLEDGE_COLUMN: str = "Promoter pledge"
PLEDGE_QUARTER_COLUMN: str = "Pledge quarter"
PLEDGE_KIND_COLUMN: str = "Pledge kind"
# Banks only (src/bank_health.py): checks passed out of 5, the results' quarter, and JSON of the checks.
BANK_SCORE_COLUMN: str = "Bank health"
BANK_QUARTER_COLUMN: str = "Bank results quarter"
BANK_DETAILS_COLUMN: str = "Bank Details"
F_SCORE_SIGNAL_COLUMN_TEMPLATE: str = "Signal: {signal}"
# JSON of the figures behind each signal, for the details view (left out of downloads).
F_SCORE_DETAILS_COLUMN: str = "Signal Details"
F_SCORE_NOT_APPLICABLE: str = "Not applicable (bank, insurer or lender)"
# With fewer known signals than this (out of 9), no F-Score is given.
F_SCORE_MIN_KNOWN_SIGNALS: int = 7
BREAKOUT_TYPE_COLUMN_TEMPLATE: str = "{breakout_type}"
BREAKOUT_DATE_COLUMN_TEMPLATE: str = "{breakout_type} Date"
BREAKOUT_TYPE_COLUMN: str = "breakout_type"
BREAKOUT_DATE_COLUMN: str = "breakout_date"
# Step 1 only scores stocks above this market cap, in rupees: 10e9 is ₹1,000 crore. Low, so
# smaller Nifty 500 companies are scored; the volume floor keeps thin ones out of the scan.
# Market caps in other currencies are converted with Yahoo's rate (src/currency.py).
F1_MCAP_THRESHOLD: float = env_number("F1_MCAP_THRESHOLD", 10e9, low=0)
# Step 0 re-fetches company info for rows whose updated_at is older than this.
# Added to symbols written without an exchange, e.g. RELIANCE -> RELIANCE.NS. Set it to an
# empty string to leave such symbols alone. Write US stocks as AAPL.US either way.
DEFAULT_SYMBOL_SUFFIX: str = os.getenv("DEFAULT_SYMBOL_SUFFIX", ".NS")
# Annual statements change rarely, so they are downloaded again only after this many days.
STATEMENTS_MAX_AGE_DAYS: float = env_number("STATEMENTS_MAX_AGE_DAYS", 7, low=0, high=365)
INFO_MAX_AGE_HOURS: float = env_number("INFO_MAX_AGE_HOURS", 24, low=0, high=24 * 30)

_current_uploaded_file: Optional[Path] = None


def init_project_dirs() -> None:
    FILE_DIR.mkdir(parents=True, exist_ok=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    LOGS_DIR.mkdir(parents=True, exist_ok=True)


def _choice_file() -> Path:
    return FILE_DIR / "current_list.json"


def _saved_choice() -> Optional[Path]:
    """The symbols file chosen last, as saved on disk, if it still exists."""
    try:
        path = Path(json.loads(_choice_file().read_text(encoding="utf-8"))["path"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not path.is_absolute():
        path = FILE_DIR / path
    return path if path.is_file() else None


def set_uploaded_file_path(file_path: Optional[Union[str, Path]]) -> None:
    """Choose the symbols file runs use. The choice is saved, so it survives restarts."""
    global _current_uploaded_file
    if not file_path:
        _current_uploaded_file = None
        _choice_file().unlink(missing_ok=True)
        return
    path = Path(file_path)
    if not (path.exists() and path.is_file()):
        raise FileNotFoundError(f"Uploaded file does not exist: {file_path}")
    _current_uploaded_file = path
    # Inside temp/ only the name is kept, so the folder can move.
    stored = path.name if path.resolve().parent == FILE_DIR.resolve() else str(path.resolve())
    try:
        FILE_DIR.mkdir(parents=True, exist_ok=True)
        _choice_file().write_text(json.dumps({"path": stored}), encoding="utf-8")
    except OSError:
        logging.getLogger(__name__).warning(f"Could not save the chosen list {path.name}")


def get_uploaded_file_path() -> Optional[Path]:
    if _current_uploaded_file and _current_uploaded_file.exists():
        return _current_uploaded_file
    return _saved_choice()


def get_most_recent_uploaded_file() -> Optional[Path]:
    if not FILE_DIR.exists():
        return None
    csv_files = list(FILE_DIR.glob("symbols_*.csv"))
    return max(csv_files, key=lambda x: x.stat().st_mtime) if csv_files else None


def get_current_csv_file() -> Optional[Path]:
    """The list chosen last; before anything is chosen, the newest symbols file."""
    return get_uploaded_file_path() or get_most_recent_uploaded_file()


LOG_MAX_BYTES = 2 * 1024 * 1024
LOG_BACKUPS = 3


def rotate_log(path: Path = LOG_FILE_PATH, max_bytes: int = LOG_MAX_BYTES, backups: int = LOG_BACKUPS) -> bool:
    """Move a large log aside (log.1 ... log.N) before opening it. Returns True if it did.

    The app and the scheduled run can both have the log open, and Windows cannot rename an
    open file, so this runs once at start-up and quietly gives up if the file is busy.
    """
    try:
        if not path.exists() or path.stat().st_size < max_bytes:
            return False
        oldest = path.with_name(f"{path.name}.{backups}")
        oldest.unlink(missing_ok=True)
        for n in range(backups - 1, 0, -1):
            older = path.with_name(f"{path.name}.{n}")
            if older.exists():
                older.replace(path.with_name(f"{path.name}.{n + 1}"))
        path.replace(path.with_name(f"{path.name}.1"))
        return True
    except OSError:
        return False


def setup_logging(level: int = logging.INFO) -> None:
    init_project_dirs()
    root_logger = logging.getLogger()
    root_logger.setLevel(level)
    formatter = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")

    has_stream = any(
        isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler)
        for h in root_logger.handlers
    )
    if not has_stream:
        stream_handler = logging.StreamHandler()
        stream_handler.setFormatter(formatter)
        root_logger.addHandler(stream_handler)

    target_log = str(LOG_FILE_PATH.resolve())
    has_file = any(
        isinstance(h, logging.FileHandler) and str(Path(h.baseFilename).resolve()) == target_log
        for h in root_logger.handlers
    )
    if not has_file:
        rotate_log()
        file_handler = logging.FileHandler(LOG_FILE_PATH, encoding="utf-8")
        file_handler.setFormatter(formatter)
        root_logger.addHandler(file_handler)


_logged_problems = False


def get_logger(name: Optional[str] = None) -> logging.Logger:
    global _logged_problems
    setup_logging()
    if not _logged_problems:
        _logged_problems = True
        for problem in SETTING_PROBLEMS:
            logging.getLogger(__name__).warning(f"Setting ignored: {problem}")
    return logging.getLogger(name or __name__)


init_project_dirs()
