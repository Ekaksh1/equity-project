"""A copy of the database in your own Supabase project, so a dead PC does not lose the results.

The database on this PC stays the one the app uses. After a run every table is copied up in one
transaction, so the cloud always holds one complete copy. Finished runs never change, so only new
ones are sent. ``restore`` brings it all back.

The tables go in a schema of their own, not ``public``, which Supabase can serve on the web.
The connection link holds the password: it stays in data/cloud.json, which git ignores, and is
never logged. Neither is a driver's error text, which can name the project.
"""

import json
import os
import sqlite3
import subprocess
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Optional, Union
from xml.sax.saxutils import escape

import psycopg
from psycopg import sql

from src import backup, database
from src.config import DATA_DIR, get_logger

logger = get_logger(__name__)

SETTINGS_FILE = DATA_DIR / "cloud.json"
STATUS_FILE = DATA_DIR / "cloud_status.json"
SCHEMA = "equity"
BY_RUN = ("run_stocks", "run_swings")  # the big ones: their rows never change once the run is finished
FULL_AT = 400 * 1024 * 1024  # bytes; a free Supabase project holds 500 MB
KEEP_AWAKE = timedelta(days=1)  # copy at least this often, as a free project switches off after a quiet week
DASHBOARD = "https://supabase.com/dashboard"

OFF = (f"The cloud copy failed: Supabase says the project is not there. A free project switches itself off after a week "
       f"without use. Open {DASHBOARD}, choose the project and press Restore.")
NO_ANSWER = (f"The cloud copy failed: Supabase did not answer. If your internet works, the project may have switched itself "
             f"off after a week without use. Open {DASHBOARD}, choose the project and press Restore.")
PASSWORD = "The cloud copy failed: Supabase refused the password. Check the link in data/cloud.json."
FULL = "The cloud copy works, but the free Supabase space is nearly full (over 400 of 500 MB)."

PathLike = Optional[Union[str, Path]]


class CloudError(Exception):
    """The copy or restore could not be done; the message is safe to show and says what to do."""


# ---------------------------------------------------------------- settings and status

def make_settings_file() -> None:
    """Write a blank settings file to fill in; one that exists is left alone."""
    if not SETTINGS_FILE.exists():
        SETTINGS_FILE.write_text(json.dumps({"url": ""}, indent=2) + "\n", encoding="utf-8")


def _url() -> Optional[str]:
    try:
        url = str(json.loads(SETTINGS_FILE.read_text(encoding="utf-8-sig")).get("url") or "").strip()  # Notepad may add a BOM
    except FileNotFoundError:
        return None
    except (OSError, ValueError, AttributeError):
        logger.warning("Cloud copy: data/cloud.json is not readable, so nothing is copied")
        return None
    return url or None


def is_set_up() -> bool:
    return _url() is not None


def status() -> dict[str, Any]:
    """``copied_at`` (the last good copy) and ``problem`` (what is wrong now, or None)."""
    try:
        saved = json.loads(STATUS_FILE.read_text(encoding="utf-8"))
        return {"copied_at": saved.get("copied_at"), "problem": saved.get("problem"), "told": saved.get("told")}
    except (OSError, ValueError, AttributeError):
        return {"copied_at": None, "problem": None, "told": None}


def _save_status(**changes: Any) -> None:
    STATUS_FILE.write_text(json.dumps(status() | changes, indent=2) + "\n", encoding="utf-8")


def problem() -> Optional[str]:
    """What is wrong with the cloud copy, for the Today page; None when it works or is not set up."""
    return status()["problem"] if is_set_up() else None


def summary() -> str:
    if not is_set_up():
        return "Off. The README says how to turn it on with a free Supabase project."
    saved = status()
    when = f"Last copied {datetime.fromisoformat(saved['copied_at']):%d %b %Y, %H:%M}." if saved["copied_at"] else "Not copied yet."
    return f"{when} {saved['problem']}" if saved["problem"] else when


# ---------------------------------------------------------------- talking to Supabase

def _connect() -> psycopg.Connection:
    url = _url()
    if url is None:
        raise CloudError(f"The cloud copy is not set up. Put your Supabase connection link in {SETTINGS_FILE}.")
    try:
        parts = psycopg.conninfo.conninfo_to_dict(url)
    except psycopg.Error:
        raise CloudError("The link in data/cloud.json is not a Postgres connection link. Copy it again from Supabase.") from None
    if "YOUR-PASSWORD" in str(parts.get("password", "")).upper():
        raise CloudError("The link in data/cloud.json still says [YOUR-PASSWORD]. Put your database password there.")
    if parts.get("host") not in ("localhost", "127.0.0.1"):
        parts.setdefault("sslmode", "require")
    try:
        # No prepared statements: Supabase's shared connections do not all keep them.
        return psycopg.connect(**{"connect_timeout": 20, **parts}, prepare_threshold=None)
    except psycopg.OperationalError as e:
        text = str(e).lower()
        if "password authentication failed" in text:
            raise CloudError(PASSWORD) from None
        raise CloudError(OFF if "not found" in text else NO_ANSWER) from None


def _name(table: str) -> sql.Identifier:
    return sql.Identifier(SCHEMA, table)


def _tables(local: sqlite3.Connection) -> dict[str, str]:
    """Each table and the statement that makes it."""
    return dict(local.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"))


def _columns(local: sqlite3.Connection, table: str) -> dict[str, str]:
    """Each column and its Postgres type. SQLite lets a column hold anything, so look at what is there."""
    columns = {}
    for _, name, declared, *_ in local.execute(f'PRAGMA table_info("{table}")').fetchall():
        held = {kind for (kind,) in local.execute(f'SELECT DISTINCT typeof("{name}") FROM "{table}"')} - {"null"}
        wanted = {"INTEGER": "bigint", "REAL": "double precision"}.get(declared.upper(), "text")
        if held <= {"integer"} and wanted == "bigint":
            columns[name] = "bigint"
        elif held <= {"integer", "real"} and wanted != "text":
            columns[name] = "double precision"
        else:
            columns[name] = "text"
    return columns


def _send(local: sqlite3.Connection, cursor: psycopg.Cursor, table: str, columns: dict[str, str], where: str = "", args: tuple = ()) -> None:
    text = [kind == "text" for kind in columns.values()]
    names = ", ".join(f'"{c}"' for c in columns)
    with cursor.copy(sql.SQL("COPY {} ({}) FROM STDIN").format(_name(table), sql.SQL(", ").join(map(sql.Identifier, columns)))) as copy:
        for row in local.execute(f'SELECT {names} FROM "{table}" {where}', args):
            # Postgres text cannot hold a zero byte.
            copy.write_row([str(v).replace("\0", "") if is_text and v is not None else v for v, is_text in zip(row, text)])


def _run_starts(connection: Any, table: Any) -> set[str]:
    return {start for (start,) in connection.execute(table).fetchall()}


def _missing_here(local: sqlite3.Connection, remote: psycopg.Connection) -> int:
    """How many runs only the cloud has: more than none means this PC's database is not the one that was copied."""
    if remote.execute("SELECT to_regclass(%s)", (f"{SCHEMA}.runs",)).fetchone()[0] is None:
        return 0
    there = _run_starts(remote, sql.SQL("SELECT started_at FROM {}").format(_name("runs")))
    here = _run_starts(local, "SELECT started_at FROM runs") if "runs" in _tables(local) else set()
    return len(there - here)


def _copy_table(local: sqlite3.Connection, remote: psycopg.Connection, table: str, made_by: str, known: dict[str, str]) -> None:
    columns = _columns(local, table)
    shape = json.dumps({"sql": made_by, "columns": columns})
    cursor = remote.cursor()
    if known.get(table) != shape:
        cursor.execute(sql.SQL("DROP TABLE IF EXISTS {}").format(_name(table)))
        cursor.execute(sql.SQL("CREATE TABLE {} ({})").format(_name(table), sql.SQL(", ").join(
            sql.SQL("{} {}").format(sql.Identifier(c), sql.SQL(kind)) for c, kind in columns.items())))
        cursor.execute(sql.SQL("INSERT INTO {} VALUES (%s, %s) ON CONFLICT (name) DO UPDATE SET shape = excluded.shape")
                       .format(_name("_tables")), (table, shape))
    if table not in BY_RUN:
        cursor.execute(sql.SQL("TRUNCATE {}").format(_name(table)))
        _send(local, cursor, table, columns)
        return
    count = "SELECT run_id, COUNT(*) FROM {} GROUP BY run_id"
    there = dict(cursor.execute(sql.SQL(count).format(_name(table))).fetchall())
    here = dict(local.execute(count.format(table)).fetchall())
    wrong = [run for run in there if there[run] != here.get(run)]
    if wrong:
        cursor.execute(sql.SQL("DELETE FROM {} WHERE run_id = ANY(%s)").format(_name(table)), (wrong,))
    for run in sorted(run for run in here if there.get(run) != here[run]):
        _send(local, cursor, table, columns, "WHERE run_id = ?", (run,))


def _copy(db_path: Path) -> int:
    """Copy everything up in one transaction. Returns the size of the cloud database in bytes."""
    with closing(_connect()) as remote, closing(sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True, timeout=10)) as local:
        local.execute("BEGIN")  # one moment in time, even if a run is writing
        with remote.transaction():
            remote.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(SCHEMA)))
            remote.execute("SELECT pg_advisory_xact_lock(20261230)")  # one copy at a time
            missing = _missing_here(local, remote)
            if missing:
                raise CloudError(f"The cloud has {missing} run(s) this PC does not, so nothing was copied over them. To bring them "
                                 "here, use: run.py --mode cloud-restore")
            remote.execute(sql.SQL("CREATE TABLE IF NOT EXISTS {} (name TEXT PRIMARY KEY, shape TEXT NOT NULL)").format(_name("_tables")))
            known = dict(remote.execute(sql.SQL("SELECT name, shape FROM {}").format(_name("_tables"))).fetchall())
            tables = _tables(local)
            for table, made_by in tables.items():
                _copy_table(local, remote, table, made_by, known)
            for table in set(known) - set(tables):
                remote.execute(sql.SQL("DROP TABLE IF EXISTS {}").format(_name(table)))
                remote.execute(sql.SQL("DELETE FROM {} WHERE name = %s").format(_name("_tables")), (table,))
        return int(remote.execute("SELECT pg_database_size(current_database())").fetchone()[0])


def copy_now(db_path: PathLike = None) -> None:
    """Copy the database to the cloud and note how it went. Raises CloudError when it fails."""
    path = Path(db_path) if db_path else Path(database.DB_PATH)
    if not path.exists():
        raise CloudError("No database yet; it is made by the first run.")
    try:
        size = _copy(path)
    except CloudError as e:
        _save_status(problem=str(e))
        raise
    except Exception as e:  # only the kind: the details can name the project
        text = f"The cloud copy failed ({type(e).__name__}). It is tried again at the next check."
        _save_status(problem=text)
        raise CloudError(text) from None
    _save_status(copied_at=datetime.now().isoformat(timespec="seconds"), problem=FULL if size > FULL_AT else None)
    logger.info(f"Copied the database to Supabase ({size / 1024 / 1024:.0f} MB there)")


def copy_if_due(new_results: bool = False) -> None:
    """For the daily run: copy after new results, after a failure, and once a day. Never raises."""
    if not is_set_up() or not Path(database.DB_PATH).exists():
        return
    try:
        saved = status()
        copied = datetime.fromisoformat(saved["copied_at"]) if saved["copied_at"] else None
        finished = max((datetime.fromisoformat(r["finished_at"]) for r in database.finished_runs(limit=5) if r["finished_at"]), default=None)
        failed = saved["problem"] not in (None, FULL)
        if (new_results or failed or copied is None or (finished and finished > copied)
                or datetime.now() - copied >= KEEP_AWAKE):
            try:
                copy_now()
            except CloudError as e:
                logger.warning(str(e))
        _remind()
    except Exception as e:
        logger.warning(f"Cloud copy: could not finish ({type(e).__name__})")


# ---------------------------------------------------------------- the reminder

def _remind() -> None:
    """Say what is wrong, once a day, with a Windows notification and on WhatsApp if that is set up."""
    saved, today = status(), date.today().isoformat()
    if not saved["problem"] or saved["told"] == today:
        return
    from src import whatsapp

    _notify(saved["problem"])
    whatsapp.send(f"Equity project: {saved['problem']}")
    _save_status(told=today)


def _notify(text: str) -> None:
    """A Windows notification. It is only a reminder, so failing to show one is not an error."""
    if os.name != "nt":
        return
    toast = (f"<toast scenario='reminder'><visual><binding template='ToastGeneric'><text>Equity project</text><text>{escape(text)}</text>"
             "</binding></visual><actions><action content='OK' arguments='' activationType='system'/></actions></toast>")
    script = ("[void][Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime];"
              "$x=[Windows.Data.Xml.Dom.XmlDocument,Windows.Data.Xml.Dom,ContentType=WindowsRuntime]::new();"
              "$x.LoadXml($env:EQUITY_TOAST);"
              "$id='{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe';"
              "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($id)"
              ".Show([Windows.UI.Notifications.ToastNotification]::new($x))")
    try:
        result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, timeout=60,
                                env={**os.environ, "EQUITY_TOAST": toast}, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if result.returncode or result.stderr:
            logger.warning("Cloud copy: Windows did not show the reminder")
    except (OSError, subprocess.SubprocessError) as e:
        logger.warning(f"Cloud copy: could not show the reminder ({type(e).__name__})")


# ---------------------------------------------------------------- bringing it back

def _download(target: Path) -> dict[str, int]:
    """Rebuild the database in ``target`` from the cloud. Returns the rows in each table."""
    with closing(_connect()) as remote, closing(sqlite3.connect(target)) as local, remote.transaction():
        remote.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        if remote.execute("SELECT to_regclass(%s)", (f"{SCHEMA}._tables",)).fetchone()[0] is None:
            raise CloudError("The cloud has no copy yet, so there is nothing to bring back.")
        shapes = dict(remote.execute(sql.SQL("SELECT name, shape FROM {}").format(_name("_tables"))).fetchall())
        rows = {}
        for table, shape in shapes.items():
            made = json.loads(shape)
            local.execute(made["sql"])
            columns = list(made["columns"])
            insert = f'INSERT INTO "{table}" ({", ".join(chr(34) + c + chr(34) for c in columns)}) VALUES ({", ".join("?" * len(columns))})'
            with remote.cursor(name=f"read_{table}") as cursor:
                cursor.itersize = 5000
                cursor.execute(sql.SQL("SELECT {} FROM {}").format(sql.SQL(", ").join(map(sql.Identifier, columns)), _name(table)))
                rows[table] = local.executemany(insert, cursor).rowcount if columns else 0
        local.commit()
    return rows


def restore(db_path: PathLike = None, replace: bool = False) -> dict[str, int]:
    """Replace this PC's database with the cloud copy, after backing it up. Returns the rows in each table.

    Refuses when this PC has runs the cloud does not, unless ``replace`` is given.
    """
    path = Path(db_path) if db_path else Path(database.DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name("cloud_restore.tmp")
    partial.unlink(missing_ok=True)
    try:
        try:
            rows = _download(partial)
        except CloudError:
            raise
        except Exception as e:
            raise CloudError(f"Could not read the cloud copy ({type(e).__name__}). Nothing here was changed.") from None
        with closing(sqlite3.connect(partial)) as copy:
            if path.exists():
                with closing(sqlite3.connect(path, timeout=10)) as here:
                    runs = "SELECT started_at FROM runs"
                    only_here = _run_starts(here, runs) - _run_starts(copy, runs) if "runs" in _tables(here) else set()
                if only_here and not replace:
                    raise CloudError(f"This PC has {len(only_here)} run(s) the cloud does not, so nothing was changed. Add --replace to use "
                                     "the cloud copy anyway; the database here is backed up first.")
                backup.make_backup(path, path.parent / "backups")
            with closing(sqlite3.connect(path, timeout=10)) as here:
                copy.backup(here)  # safe while the app has it open
        database.init_schema(path)  # its indexes, and anything newer than the copy
    finally:
        partial.unlink(missing_ok=True)
    logger.info("Brought the database back from Supabase")
    return rows
