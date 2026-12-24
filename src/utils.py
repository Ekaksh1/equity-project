import gc
import os
import re
import shutil
import threading
import time
import zipfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Generator, Optional, Union

import pandas as pd

from src.config import DEFAULT_SYMBOL_SUFFIX, get_logger

logger = get_logger(__name__)


class FileHandlingError(Exception):
    pass


def ensure_directory(path: Union[str, Path]) -> Path:
    dir_path = Path(path)
    dir_path.mkdir(parents=True, exist_ok=True)
    return dir_path


def safe_read_csv(file_path: Union[str, Path], **kwargs) -> pd.DataFrame:
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")
    kwargs.setdefault("encoding", "utf-8")
    kwargs.setdefault("dtype", str)
    kwargs.setdefault("na_values", ["", "NULL", "null", "NaN", "nan"])
    try:
        df = pd.read_csv(path, **kwargs)
        logger.info(f"Read CSV: {len(df)} rows, {len(df.columns)} columns")
        return df
    except pd.errors.EmptyDataError:
        return pd.DataFrame()
    except pd.errors.ParserError as e:
        raise FileHandlingError(f"Failed to parse CSV {file_path}: {e}") from e


def safe_write_csv(df: pd.DataFrame, file_path: Union[str, Path], **kwargs) -> Path:
    output_path = Path(file_path)
    ensure_directory(output_path.parent)
    kwargs.setdefault("index", False)
    kwargs.setdefault("encoding", "utf-8")
    df.to_csv(output_path, **kwargs)
    logger.info(f"Wrote CSV: {output_path} ({len(df)} rows)")
    return output_path


def safe_read_excel(file_path: Union[str, Path], sheet_name: Union[str, int] = 0, **kwargs) -> pd.DataFrame:
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")
    kwargs.setdefault("na_values", ["", "NULL", "null", "NaN", "nan"])
    df = pd.read_excel(path, sheet_name=sheet_name, **kwargs)
    logger.info(f"Read Excel: {len(df)} rows, {len(df.columns)} columns")
    return df


def safe_write_excel(
    df: pd.DataFrame,
    file_path: Union[str, Path],
    sheet_name: str = "Sheet1",
    replace_file: bool = False,
    drop_sheets: Optional[Callable[[str], bool]] = None,
    **kwargs,
) -> Path:
    """Write ``df`` as one sheet; with ``drop_sheets``, other sheets it matches are removed."""
    output_path = Path(file_path)
    ensure_directory(output_path.parent)
    kwargs.setdefault("index", False)

    # Build the new workbook beside the old one and swap it in, so a page reading the
    # file during a run never sees it half-written.
    temp_path = output_path.with_name(f"~{output_path.stem}.tmp.xlsx")
    try:
        mode: dict[str, Any] = {"mode": "w"}
        if output_path.exists() and not replace_file:
            if zipfile.is_zipfile(output_path):
                shutil.copyfile(output_path, temp_path)
                mode = {"mode": "a", "if_sheet_exists": "replace"}
            else:
                logger.warning(f"{output_path.name} is not a valid workbook; writing a new one")
        with pd.ExcelWriter(temp_path, engine="openpyxl", **mode) as writer:
            df.to_excel(writer, sheet_name=sheet_name, **kwargs)
            if drop_sheets:
                for name in list(writer.book.sheetnames):
                    if name != sheet_name and drop_sheets(name):
                        del writer.book[name]
                        logger.info(f"Removed old sheet {name} from {output_path.name}")
        _replace_file(temp_path, output_path)
    finally:
        temp_path.unlink(missing_ok=True)
    logger.info(f"Wrote Excel: {output_path} ({len(df)} rows, sheet={sheet_name})")
    return output_path


def _replace_file(source: Path, target: Path, attempts: int = 15) -> None:
    """Swap a file in, waiting briefly if another program (Excel, OneDrive) has it open."""
    for attempt in range(attempts):
        try:
            os.replace(source, target)
            return
        except PermissionError as e:
            if attempt == attempts - 1:
                raise FileHandlingError(f"Could not save {target.name}. Close it in Excel and try again.") from e
            time.sleep(0.2)


def safe_append_to_excel(df: pd.DataFrame, file_path: Union[str, Path], sheet_name: str = "Sheet1", **kwargs) -> Path:
    return safe_write_excel(df, file_path, sheet_name=sheet_name, replace_file=False, **kwargs)


def validate_csv_structure(file_path: Union[str, Path], required_columns: Optional[list[str]] = None, min_rows: int = 0) -> dict[str, Any]:
    df = safe_read_csv(file_path)
    result: dict[str, Any] = {
        "is_valid": True,
        "errors": [],
        "warnings": [],
        "info": {"rows": len(df), "columns": len(df.columns), "column_names": df.columns.tolist()},
    }
    if required_columns:
        normalized_cols = {str(c).strip().upper() for c in df.columns}
        required_upper = {str(c).strip().upper() for c in required_columns}
        missing = required_upper - normalized_cols
        if missing:
            result["is_valid"] = False
            result["errors"].append(f"Missing columns: {sorted(missing)}")
    if len(df) < min_rows:
        result["is_valid"] = False
        result["errors"].append(f"Need {min_rows} rows, got {len(df)}")
    return result


def cleanup_old_uploads(temp_dir: Union[str, Path], max_age_hours: float = 24) -> int:
    """Delete uploaded symbol CSVs older than ``max_age_hours``.

    The newest upload is always kept because the app falls back to it when no file
    has been uploaded in the current session. Returns the number of files deleted.
    """
    uploads = sorted(Path(temp_dir).glob("symbols_*.csv"), key=lambda p: p.stat().st_mtime)
    cutoff = time.time() - max_age_hours * 3600
    deleted = 0
    for path in uploads[:-1]:
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
                deleted += 1
        except OSError as e:
            logger.warning(f"Could not delete old upload {path.name}: {e}")
    return deleted


@contextmanager
def safe_file_operation(operation_name: str = "file operation") -> Generator[None, None, None]:
    try:
        yield
    except Exception as e:
        logger.error(f"Error in {operation_name}: {e}")
        raise
    finally:
        gc.collect()


# Yahoo writes US stocks with no suffix. This app stores them as AAPL.US, so they
# are not mistaken for Indian symbols that still need .NS added.
US_SUFFIX = ".US"


def normalize_stock_symbol(symbol: str, default_suffix: Optional[str] = None) -> str:
    """Upper-case a symbol and add the default exchange suffix if it has none."""
    if not isinstance(symbol, str):
        return ""
    cleaned = symbol.strip().upper()
    if not cleaned:
        return ""
    suffix = DEFAULT_SYMBOL_SUFFIX if default_suffix is None else default_suffix
    if suffix and "." not in cleaned:
        cleaned = f"{cleaned}{suffix}"
    return cleaned


def yahoo_symbol(symbol: str) -> str:
    """The symbol as Yahoo Finance expects it."""
    return symbol[: -len(US_SUFFIX)] if symbol.endswith(US_SUFFIX) else symbol


def validate_stock_symbol(symbol: str) -> bool:
    """Letters, digits and . - & only. NSE uses & (M&M) and - (BAJAJ-AUTO)."""
    if not isinstance(symbol, str):
        return False
    symbol = symbol.strip().upper()
    if len(symbol) < 1 or len(symbol) > 20:
        return False
    return bool(re.fullmatch(r"[A-Z0-9&-]+(\.[A-Z]{1,3})?", symbol))


def sanitize_filename(filename: str) -> str:
    if not isinstance(filename, str):
        return "unknown_file"
    filename = Path(filename).name
    filename = re.sub(r'[<>:"/\\|?*]', "_", filename)
    filename = re.sub(r"[\x00-\x1f\x7f]", "", filename)
    return filename[:100] or "unknown_file"


class api_rate_limiter:
    _last_request: float = 0.0
    _lock = threading.Lock()

    @classmethod
    def wait_if_needed(cls, min_interval: float = 0.5) -> None:
        with cls._lock:
            elapsed = time.time() - cls._last_request
            if elapsed < min_interval:
                time.sleep(min_interval - elapsed)
            cls._last_request = time.time()
