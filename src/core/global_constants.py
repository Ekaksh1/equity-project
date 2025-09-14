from datetime import datetime
from pathlib import Path
from typing import Optional, Union

# Use __file__ for reliable path resolution instead of Path().parent
_PROJECT_ROOT = Path(__file__).parent.absolute()

FILE_DIR: Path = (_PROJECT_ROOT / "temp").absolute()
# Ensure the FILE_DIR exists
FILE_DIR.mkdir(parents=True, exist_ok=True)

# Global variable to store the current uploaded CSV file path
_CURRENT_UPLOADED_FILE: Optional[Path] = None

# Data directory should be in project root
PROCESS_DATA_FILE_PATH: Path = (_PROJECT_ROOT / "data" / "processed_data.xlsx").absolute()

F1_THRESHOLD: float = 30
PIOTROSKI_F1_SCORE_COLUMN: str = "Piotroski F1 Score"
PIOTROSKI_F1_SCORE_DATE_COLUMN: str = "Piotroski F1 Score Date"
BREAKOUT_TYPE_COLUMN: str = "{breakout_type}"
BREAKOUT_DATE_COLUMN: str = "{breakout_type} Date"


def _get_latest_financial_year(date: Union[datetime, None] = None) -> int:
    """Returns the latest financial year based on the current date."""
    cutoff_month: int = 3  # April is the cutoff month for financial year in India
    current_date: datetime = date or datetime.now()
    if current_date.month <= cutoff_month:
        return current_date.year - 1
    return current_date.year


LATEST_FINANCIAL_YEAR: int = _get_latest_financial_year()


def set_uploaded_file_path(file_path: Union[str, Path]) -> None:
    """Set the global uploaded file path."""
    global _CURRENT_UPLOADED_FILE
    _CURRENT_UPLOADED_FILE = Path(file_path) if file_path else None


def get_uploaded_file_path() -> Optional[Path]:
    """Get the current uploaded file path."""
    return _CURRENT_UPLOADED_FILE


def get_most_recent_uploaded_file() -> Optional[Path]:
    """Get the most recently uploaded CSV file from FILE_DIR."""
    csv_files = list(FILE_DIR.glob("symbols_*.csv"))
    if not csv_files:
        return None
    return max(csv_files, key=lambda x: x.stat().st_mtime)


def get_current_csv_file() -> Optional[Path]:
    """Get the current CSV file to use for analysis.

    Returns the explicitly set uploaded file if available,
    otherwise returns the most recent uploaded file.
    """
    if _CURRENT_UPLOADED_FILE and _CURRENT_UPLOADED_FILE.exists():
        return _CURRENT_UPLOADED_FILE
    return get_most_recent_uploaded_file()


if __name__ == "__main__":
    print(_get_latest_financial_year(datetime(2024, 1, 1)))  # Should return 2023
    print(_get_latest_financial_year(datetime(2024, 4, 1)))  # Should return 2024
    print(
        _get_latest_financial_year(datetime(2025, 3, 31))
    )  # Should return the current financial year based
