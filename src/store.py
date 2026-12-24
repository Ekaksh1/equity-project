"""The current results: one row per stock and the swing levels, kept in data/history.db.

The steps read and write these tables; the pages read them. Each write replaces a whole table
in one transaction, so a page never sees half-written results. Excel exists only as a download.
"""

import json
import sqlite3
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Optional, Union

import pandas as pd

from src import config, database
from src.config import get_logger

logger = get_logger(__name__)

STOCKS_TABLE = "current_stocks"
SWINGS_TABLE = "current_swings"
SWING_COLUMNS = ["symbol", "Date", "Swing Type", "Swing Price"]
IMPORTED_KEY = "workbook_imported"  # meta: the old workbook's results were copied in
PathLike = Optional[Union[str, Path]]


def _ensure_meta(conn: sqlite3.Connection) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")


def _exists(conn: sqlite3.Connection, table: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone() is not None


def _kind(series: pd.Series) -> str:
    """How a column must be restored after a trip through SQLite, which keeps no types."""
    if pd.api.types.is_bool_dtype(series):
        return "bool"
    if pd.api.types.is_datetime64_any_dtype(series):
        return "datetime"
    if pd.api.types.is_integer_dtype(series):
        return "int"
    if pd.api.types.is_float_dtype(series):
        return "float"
    values = series.dropna()
    if len(values) and values.map(lambda v: isinstance(v, bool)).all():
        return "bool or empty"
    if len(values) and values.map(lambda v: isinstance(v, (pd.Timestamp, datetime))).all():
        return "datetime"
    if len(values) and values.map(lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
                                  or (hasattr(v, "dtype") and v.dtype.kind in "iuf")).all():
        return "float"
    return "text"


def _plain(value: object) -> object:
    """A value SQLite can store: dates as ISO text, numpy numbers as Python numbers."""
    if value is None or (not isinstance(value, (str, bytes)) and pd.isna(value)):
        return None
    if isinstance(value, (pd.Timestamp, datetime)):
        return value.isoformat(sep=" ")
    if hasattr(value, "item"):  # numpy scalars
        return value.item()
    if isinstance(value, (str, int, float, bytes)):
        return value
    return str(value)


def _restore(df: pd.DataFrame, kinds: dict[str, str]) -> pd.DataFrame:
    for column, kind in kinds.items():
        if column not in df.columns:
            continue
        if kind == "bool":
            df[column] = df[column].astype(bool)
        elif kind == "datetime":
            df[column] = pd.to_datetime(df[column])
        elif kind == "int":
            df[column] = df[column].astype("int64")
        elif kind == "float":
            df[column] = pd.to_numeric(df[column], errors="coerce").astype("float64")
        elif kind == "bool or empty":
            df[column] = df[column].map(lambda v: None if pd.isna(v) else bool(v)).astype(object)
    return df


def _swap_in(conn: sqlite3.Connection, table: str, kinds: dict[str, str]) -> None:
    """Put the written ``<table>_new`` in place of ``table`` and record its column types.

    sqlite3 does not open a transaction for DROP or ALTER on its own, so one is begun here:
    a reader sees the old table or the new one, and a failure part-way keeps the old one.
    """
    conn.execute("BEGIN IMMEDIATE")
    conn.execute(f'DROP TABLE IF EXISTS "{table}"')
    conn.execute(f'ALTER TABLE "{table}_new" RENAME TO "{table}"')
    conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (f"{table}_types", json.dumps(kinds)))


def _write(df: pd.DataFrame, table: str, db_path: PathLike) -> None:
    kinds = {str(column): _kind(df[column]) for column in df.columns}
    frame = df.copy()
    for column, kind in kinds.items():
        if kind == "bool or empty":
            frame[column] = frame[column].map(lambda v: None if pd.isna(v) else int(bool(v)))
        elif kind == "float" and frame[column].dtype == object:
            frame[column] = pd.to_numeric(frame[column], errors="coerce").astype("float64")
        elif frame[column].dtype == object:
            frame[column] = frame[column].map(_plain).astype(object)
    with database.get_connection(db_path) as conn:
        _ensure_meta(conn)
        # to_sql commits on its own, so the rows go into a side table first...
        frame.to_sql(f"{table}_new", conn, if_exists="replace", index=False)
    try:
        with database.get_connection(db_path) as conn:  # ...and one transaction swaps it in
            _swap_in(conn, table, kinds)
    except Exception:
        with database.get_connection(db_path) as conn:
            conn.execute(f'DROP TABLE IF EXISTS "{table}_new"')
        raise


def _read(table: str, db_path: PathLike) -> Optional[pd.DataFrame]:
    with database.get_connection(db_path) as conn:
        _ensure_meta(conn)
        conn.execute("BEGIN")  # one snapshot, so the rows and their type record match
        if not _exists(conn, table):
            return None
        df = pd.read_sql(f'SELECT * FROM "{table}"', conn)
        row = conn.execute("SELECT value FROM meta WHERE key = ?", (f"{table}_types",)).fetchone()
    return _restore(df, json.loads(row["value"]) if row else {})


def has_results(db_path: PathLike = None) -> bool:
    with database.get_connection(db_path) as conn:
        if not _exists(conn, STOCKS_TABLE):
            return False
        return conn.execute(f'SELECT 1 FROM "{STOCKS_TABLE}" LIMIT 1').fetchone() is not None


def read_stocks(db_path: PathLike = None) -> pd.DataFrame:
    """The current results, one row per stock; empty when there are none yet."""
    df = _read(STOCKS_TABLE, db_path)
    return pd.DataFrame() if df is None else df


def write_stocks(df: pd.DataFrame, db_path: PathLike = None) -> None:
    _write(df, STOCKS_TABLE, db_path)
    logger.info(f"Saved results: {len(df)} stocks")


def read_swings(db_path: PathLike = None) -> pd.DataFrame:
    """The current swing levels; an empty table with the swing columns when there are none."""
    df = _read(SWINGS_TABLE, db_path)
    if df is None or (df.empty and not len(df.columns)):
        return pd.DataFrame(columns=SWING_COLUMNS)
    return df


def write_swings(df: pd.DataFrame, db_path: PathLike = None) -> None:
    _write(df, SWINGS_TABLE, db_path)
    logger.info(f"Saved swing levels: {len(df)} rows")


def clear(db_path: PathLike = None) -> None:
    """Delete the current results. The run history and the watchlist stay."""
    with database.get_connection(db_path) as conn:
        _ensure_meta(conn)
        for table in (STOCKS_TABLE, SWINGS_TABLE):
            conn.execute(f'DROP TABLE IF EXISTS "{table}"')
            conn.execute(f'DROP TABLE IF EXISTS "{table}_new"')
            conn.execute("DELETE FROM meta WHERE key = ?", (f"{table}_types",))
    logger.info("Cleared the current results")


def export_workbook(db_path: PathLike = None) -> bytes:
    """An Excel file of every stored column (first sheet) and the swing levels (Swings)."""
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        read_stocks(db_path).to_excel(writer, sheet_name="Sheet1", index=False)
        read_swings(db_path).to_excel(writer, sheet_name="Swings", index=False)
    return buffer.getvalue()


# ----- the one-time move from the old workbook -----

def _meta(key: str, db_path: PathLike) -> Optional[str]:
    with database.get_connection(db_path) as conn:
        _ensure_meta(conn)
        row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def imported_at(db_path: PathLike = None) -> Optional[str]:
    """When the old workbook was last saved, if its results were copied in (ISO time)."""
    value = _meta(IMPORTED_KEY, db_path)
    return json.loads(value).get("saved_at") if value else None


def _read_workbook(path: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    with pd.ExcelFile(path) as book:
        stocks = pd.read_excel(book, sheet_name=0)
        names = [str(n) for n in book.sheet_names]
        sheet = "Swings" if "Swings" in names else next((n for n in names if n.startswith("Swings_")), None)
        swings = pd.read_excel(book, sheet_name=sheet) if sheet else pd.DataFrame(columns=SWING_COLUMNS)
    return stocks, swings


def _backup_name(path: Path) -> Path:
    backup = path.with_name(f"{path.stem}.imported{path.suffix}")
    if backup.exists():  # never overwrite an earlier backup
        backup = path.with_name(f"{path.stem}.imported {datetime.now():%Y%m%d_%H%M%S}{path.suffix}")
    return backup


def import_workbook_once(workbook: PathLike = None, db_path: PathLike = None) -> None:
    """Copy the old workbook's results in, once, then rename the file so it is kept as a backup.

    A failed copy keeps nothing and leaves the file where it is; once a run saves new results,
    it is not tried again. A failed rename (the file open in Excel) keeps the copied results
    and only retries the rename.
    """
    path = Path(workbook) if workbook else Path(config.PROCESS_DATA_FILE_PATH)
    if not path.exists():
        return
    if _meta(IMPORTED_KEY, db_path) is None:
        if has_results(db_path):
            return  # results came from runs; this workbook is not ours to move
        try:
            stocks, swings = _read_workbook(path)
            saved = datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds")
            write_swings(swings, db_path)
            write_stocks(stocks, db_path)
        except Exception as e:
            logger.error(f"Could not copy {path.name} into the database ({e}). It is left in place; "
                         "its old results are not used, and the next run starts fresh.")
            clear(db_path)
            return
        with database.get_connection(db_path) as conn:
            conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)",
                         (IMPORTED_KEY, json.dumps({"saved_at": saved, "file": path.name})))
        logger.info(f"Copied {len(stocks)} stocks and {len(swings)} swing levels from {path.name}")
    backup = _backup_name(path)
    try:
        path.rename(backup)
        logger.info(f"Kept the old workbook as {backup.name}")
    except OSError as e:
        logger.warning(f"Could not rename {path.name} (is it open in Excel?); will try again: {e}")


def remove_empty_old_database(path: PathLike = None) -> bool:
    """Delete data/equity.db, left by an old version, if none of its tables hold a row."""
    old = Path(path) if path else config.DATA_DIR / "equity.db"
    if not old.exists():
        return False
    conn = sqlite3.connect(old)
    try:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        rows = sum(conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
                   for t in tables if t != "sqlite_sequence")
    finally:
        conn.close()
    if rows:
        return False
    old.unlink()
    logger.info(f"Deleted the empty, unused {old.name}")
    return True
