import gc
import os
import re
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Generator, Optional, Union

import pandas as pd
from openpyxl import load_workbook

from src.config import get_logger

logger = get_logger(__name__)


class FileHandlingError(Exception):
    pass


class ValidationError(Exception):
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


def safe_write_excel(df: pd.DataFrame, file_path: Union[str, Path], sheet_name: str = "Sheet1", **kwargs) -> Path:
    output_path = Path(file_path)
    ensure_directory(output_path.parent)
    kwargs.setdefault("index", False)
    df.to_excel(output_path, sheet_name=sheet_name, **kwargs)
    logger.info(f"Wrote Excel: {output_path} ({len(df)} rows)")
    return output_path


def safe_append_to_excel(df: pd.DataFrame, file_path: Union[str, Path], sheet_name: str = "Sheet1", **kwargs) -> Path:
    output_path = Path(file_path)
    ensure_directory(output_path.parent)
    kwargs.setdefault("index", False)
    if output_path.exists():
        try:
            existing = load_workbook(output_path)
            if sheet_name in existing.sheetnames:
                del existing[sheet_name]
            existing.save(output_path)
        except Exception:
            pass
        mode = "a"
        writer_kwargs: dict[str, Any] = {"engine": "openpyxl", "mode": mode, "if_sheet_exists": "replace"}
    else:
        writer_kwargs = {"engine": "openpyxl", "mode": "w"}

    with pd.ExcelWriter(output_path, **writer_kwargs) as writer:
        df.to_excel(writer, sheet_name=sheet_name, **kwargs)
    logger.info(f"Appended to Excel: {output_path} ({len(df)} rows, sheet={sheet_name})")
    return output_path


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


def cleanup_temp_directory(temp_dir: Union[str, Path], max_age_hours: int = 24) -> None:
    temp_path = Path(temp_dir)
    if not temp_path.exists():
        return
    now = time.time()
    for entry in os.scandir(temp_path):
        try:
            if entry.is_file() and (now - entry.stat().st_mtime) > max_age_hours * 3600:
                Path(entry.path).unlink()
        except Exception:
            pass


@contextmanager
def safe_file_operation(operation_name: str = "file operation") -> Generator[None, None, None]:
    try:
        yield
    except Exception as e:
        logger.error(f"Error in {operation_name}: {e}")
        raise
    finally:
        gc.collect()


def normalize_stock_symbol(symbol: str, default_suffix: str = ".NS") -> str:
    if not isinstance(symbol, str):
        return ""
    cleaned = symbol.strip().upper()
    if not cleaned:
        return ""
    if default_suffix and "." not in cleaned:
        cleaned = f"{cleaned}{default_suffix}"
    return cleaned


def validate_stock_symbol(symbol: str) -> bool:
    if not isinstance(symbol, str):
        return False
    symbol = symbol.strip().upper()
    if len(symbol) < 1 or len(symbol) > 20:
        return False
    return bool(re.match(r"^[A-Z0-9.-]+$", symbol))


def sanitize_filename(filename: str) -> str:
    if not isinstance(filename, str):
        return "unknown_file"
    filename = Path(filename).name
    filename = re.sub(r'[<>:"/\\|?*]', "_", filename)
    filename = re.sub(r"[\x00-\x1f\x7f]", "", filename)
    return filename[:100] or "unknown_file"


def check_file_size(file_path: Union[str, Path], max_size_mb: float = 50) -> bool:
    path = Path(file_path)
    if not path.exists():
        return False
    return path.stat().st_size / (1024 * 1024) <= max_size_mb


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
