"""Built-in stock lists: NSE's Nifty indices, downloaded from niftyindices.com.

A chosen list is saved as temp/symbols_<key>.csv, the same kind of file an upload makes,
so the rest of the app reads it unchanged. The newest symbols file is the one a run uses.
"""

import io
import json
import os
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

import pandas as pd

from src.config import FILE_DIR, get_logger, set_uploaded_file_path
from src.utils import normalize_stock_symbol, safe_write_csv, validate_stock_symbol

logger = get_logger(__name__)

SOURCE_URL = "https://niftyindices.com/IndexConstituent/ind_{key}list.csv"
LISTS: dict[str, str] = {
    "nifty50": "Nifty 50",
    "niftynext50": "Nifty Next 50",
    "nifty100": "Nifty 100",
    "nifty200": "Nifty 200",
    "nifty500": "Nifty 500",
    "niftymidcap150": "Nifty Midcap 150",
    "niftysmallcap250": "Nifty Smallcap 250",
}
# NSE changes index members twice a year, so a month-old copy is refreshed when chosen.
REFRESH_AFTER_DAYS = 30
MIN_ROWS = 10  # anything shorter is not a real index list


@dataclass
class ListInfo:
    key: Optional[str]  # None for an uploaded file
    title: str
    path: Path
    count: int
    downloaded_at: Optional[datetime] = None

    @property
    def summary(self) -> str:
        text = f"{self.title}, {self.count} stocks"
        if self.downloaded_at:
            text += f", downloaded {self.downloaded_at:%d %b %Y}"
        return text


def list_path(key: str) -> Path:
    return FILE_DIR / f"symbols_{key}.csv"


def _dates_file() -> Path:
    return FILE_DIR / "stock_lists.json"


def _download_dates() -> dict[str, str]:
    try:
        return json.loads(_dates_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _fetch(key: str) -> bytes:
    request = urllib.request.Request(SOURCE_URL.format(key=key), headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def download(key: str) -> ListInfo:
    """Download an index list from NSE and save it as a symbols file."""
    if key not in LISTS:
        raise ValueError(f"Unknown list: {key}")
    try:
        frame = pd.read_csv(io.BytesIO(_fetch(key)))
    except Exception as e:
        raise ConnectionError(f"Could not download the {LISTS[key]} list from niftyindices.com: {e}") from e
    columns = {str(c).strip().lower(): c for c in frame.columns}
    if "symbol" not in columns:
        raise ValueError(f"The {LISTS[key]} list from niftyindices.com has no Symbol column")
    symbols = frame[columns["symbol"]].dropna().astype(str).map(normalize_stock_symbol)
    names = frame[columns["company name"]] if "company name" in columns else pd.Series("", index=frame.index)
    rows = pd.DataFrame({"SYMBOL": symbols, "NAME": names.fillna("").astype(str).str.strip()})
    rows = rows[rows["SYMBOL"].map(validate_stock_symbol)].drop_duplicates("SYMBOL")
    if len(rows) < MIN_ROWS:
        raise ValueError(f"The {LISTS[key]} list from niftyindices.com has only {len(rows)} valid symbols")

    path = list_path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".part")
    safe_write_csv(rows, partial)
    os.replace(partial, path)
    dates = _download_dates()
    now = datetime.now()
    dates[key] = now.isoformat(timespec="seconds")
    _dates_file().write_text(json.dumps(dates, indent=2), encoding="utf-8")
    logger.info(f"Downloaded the {LISTS[key]} list: {len(rows)} stocks")
    return ListInfo(key, LISTS[key], path, len(rows), now)


def saved(key: str) -> Optional[ListInfo]:
    path = list_path(key)
    if not path.exists():
        return None
    when = _download_dates().get(key)
    return ListInfo(key, LISTS[key], path, _count(path), datetime.fromisoformat(when) if when else None)


def use(key: str, refresh: bool = False) -> tuple[ListInfo, Optional[str]]:
    """Make a list the one runs use, downloading it if missing, old, or asked to.

    Returns the list and a warning when a saved copy is used because the download failed.
    """
    info = saved(key)
    old = info is None or info.downloaded_at is None or (datetime.now() - info.downloaded_at).days >= REFRESH_AFTER_DAYS
    warning = None
    if refresh or old:
        try:
            info = download(key)
        except Exception as e:
            if info is None:
                raise
            logger.warning(f"Keeping the saved {LISTS[key]} list: {e}")
            when = f" from {info.downloaded_at:%d %b %Y}" if info.downloaded_at else ""
            warning = f"Could not refresh the {LISTS[key]} list, so using the saved copy{when}. {e}"
    os.utime(info.path)  # the newest symbols file is the one runs use
    set_uploaded_file_path(info.path)
    return info, warning


def describe(path: Optional[Path]) -> Optional[ListInfo]:
    """What a symbols file is: a built-in list or an uploaded file."""
    if path is None or not Path(path).exists():
        return None
    path = Path(path)
    for key in LISTS:
        if path.name == list_path(key).name:
            return saved(key)
    title = "Uploaded file" if path.name.startswith("symbols_") else path.name
    return ListInfo(None, title, path, _count(path))


def _count(path: Path) -> int:
    try:
        return int(pd.read_csv(path, usecols=lambda c: str(c).strip().upper() == "SYMBOL").iloc[:, 0].nunique())
    except Exception:
        return 0
