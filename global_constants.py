from datetime import datetime
from pathlib import Path
from typing import Union

TEMP_DIR: Path = Path(Path().parent.absolute(), "temp").absolute()
# Ensure the TEMP_DIR exists
TEMP_DIR.mkdir(parents=True, exist_ok=True)

PROCESS_DATA_FILE_PATH: Path = Path(
    Path().parent.absolute(), "data", "processed_data.xlsx"
).absolute()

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

if __name__ == "__main__":
    print(_get_latest_financial_year(datetime(2024, 1, 1)))  # Should return 2023
    print(_get_latest_financial_year(datetime(2024, 4, 1)))  # Should return 2024
    print(
        _get_latest_financial_year(datetime(2025, 3, 31))
    )  # Should return the current financial year based
