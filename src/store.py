"""The current results: one row per stock and the swing levels, kept in data/history.db.

The steps read and write these tables; the pages read them. Each write replaces a whole table
in one transaction, so a page never sees half-written results. Excel exists only as a download.
"""

import json
import sqlite3
from io import BytesIO
from pathlib import Path
from typing import Optional, Union

import pandas as pd

from src import database
from src.config import get_logger

logger = get_logger(__name__)

STOCKS_TABLE = "current_stocks"
SWINGS_TABLE = "current_swings"
SWING_COLUMNS = ["symbol", "Date", "Swing Type", "Swing Price"]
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
    return "text"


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
    """Put the written ``<table>_new`` in place of ``table`` and record its column types."""
    conn.execute(f'DROP TABLE IF EXISTS "{table}"')
    conn.execute(f'ALTER TABLE "{table}_new" RENAME TO "{table}"')
    conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (f"{table}_types", json.dumps(kinds)))


def _write(df: pd.DataFrame, table: str, db_path: PathLike) -> None:
    kinds = {str(column): _kind(df[column]) for column in df.columns}
    frame = df.copy()
    for column, kind in kinds.items():
        if kind == "bool or empty":
            frame[column] = frame[column].map(lambda v: None if pd.isna(v) else int(bool(v)))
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
