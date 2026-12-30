"""The daily automatic run: one full analysis per NSE trading day, after the close.

Windows Task Scheduler starts ``run.py --mode scheduled`` on weekdays after the close,
checks again every hour for a few hours, and also after sign-in, so a day missed while
the PC was off is caught up. Each start runs only if a run is due, so extra starts cost
one small download. A holiday has no trading session, so nothing is due on it.
"""

import io
import os
import subprocess
import sys
import tempfile
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Optional
from xml.sax.saxutils import escape

import pandas as pd
import yfinance as yf

from src import database, paper, stock_lists, whatsapp
from src.config import get_current_csv_file, get_logger
from src.models import YahooRateLimited, call_yahoo, last_final_moment

logger = get_logger(__name__)

TASK_NAME = "EquityFlow daily run"
EXCHANGE_TZ = "Asia/Kolkata"
RUN_AT = time(16, 15)  # India time; prices are final from 16:00
RECHECK_HOURS = 6  # check hourly until 22:15 in case the first try fails
SESSION_FINAL_AT = time(16, 0)
# Yahoo sometimes skips a day for one symbol, so a day counts if any of these traded.
CHECK_SYMBOLS = ("^NSEI", "RELIANCE.NS", "HDFCBANK.NS", "TCS.NS", "INFY.NS")
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def latest_session() -> Optional[date]:
    """The most recent NSE trading day whose prices are final."""
    data = call_yahoo(lambda: yf.download(
        list(CHECK_SYMBOLS), period="10d", group_by="ticker", auto_adjust=True, threads=True, progress=False,
    ), "recent trading days")
    if data is None or data.empty:
        return None
    days: set[date] = set()
    for symbol in CHECK_SYMBOLS:
        if isinstance(data.columns, pd.MultiIndex):
            if symbol not in data.columns.get_level_values(0):
                continue
            frame = data[symbol]
        else:
            frame = data
        days.update(pd.DatetimeIndex(frame.dropna(how="all").index).date)
    final_day = last_final_moment(EXCHANGE_TZ).date()
    eligible = [d for d in days if d <= final_day]
    return max(eligible) if eligible else None


def session_final(day: date) -> datetime:
    return pd.Timestamp(datetime.combine(day, SESSION_FINAL_AT)).tz_localize(EXCHANGE_TZ).to_pydatetime()


def last_full_run() -> Optional[datetime]:
    """When the latest finished full analysis started, as an aware time."""
    for run in database.finished_runs(limit=50):
        if run["kind"] == "Full analysis":
            return datetime.fromisoformat(run["started_at"]).astimezone()
    return None


def is_due() -> tuple[bool, str]:
    session = latest_session()
    if session is None:
        return False, "Yahoo returned no recent trading days"
    last = last_full_run()
    if last and last >= session_final(session):
        return False, f"Already analysed after the {session:%d %b} close"
    return True, f"No full analysis yet after the {session:%d %b} close"


def _paper_days() -> int:
    try:
        return len(paper.days())
    except Exception as e:
        logger.warning(f"Scheduled run: could not read the paper portfolio: {e}")
        return 0


def _paper_expected(days_before: int) -> bool:
    """Whether a finished run should have added a day. Before the first main pick there is none to add."""
    if days_before:
        return True
    try:
        return paper.has_picks()
    except Exception as e:
        logger.warning(f"Scheduled run: could not look for main picks: {e}")
        return True


def _back_up(**kwargs: bool) -> None:
    try:
        from src import backup

        backup.backup_if_due(**kwargs)
    except Exception as e:
        logger.warning(f"Scheduled run: could not back up the database: {e}")


def _copy_to_cloud(**kwargs: bool) -> None:
    try:
        from src import cloud

        cloud.copy_if_due(**kwargs)
    except Exception as e:
        logger.warning(f"Scheduled run: could not copy to the cloud ({type(e).__name__})")


def run_if_due() -> int:
    """Run a full analysis if one is due. Returns a process exit code."""
    from src.pipeline import RunInProgressError, run_full_pipeline

    try:
        due, reason = is_due()
    except YahooRateLimited as e:
        logger.error(f"Scheduled run: {e}")
        return 1
    except Exception as e:
        logger.error(f"Scheduled run: could not check for a trading day: {e}")
        return 1
    logger.info(f"Scheduled run: {reason}")
    if not due:
        _back_up()  # holidays too, and days you ran it yourself
        whatsapp.send_daily()  # you ran it yourself, or the last send failed
        _copy_to_cloud()
        return 0

    try:
        from src import data_check

        data_check.check_if_due()  # weekly; problems are logged and shown on the Pipeline page
    except Exception as e:
        logger.warning(f"Scheduled run: could not check Yahoo's data: {e}")

    csv = get_current_csv_file()
    if csv is None:
        logger.error("Scheduled run: no stock list chosen. Pick one on the Symbols page.")
        whatsapp.send_problem("the daily run needs a stock list. Pick one on the Settings page.")
        return 1
    current = stock_lists.describe(csv)
    if current and current.key:
        try:
            current, warning = stock_lists.use(current.key)  # downloads a month-old list again
            if warning:
                logger.warning(warning)
            csv = current.path
        except Exception as e:
            logger.warning(f"Scheduled run: using the saved list: {e}")
    days_before = _paper_days()
    try:
        result = run_full_pipeline(csv, source="schedule")
    except RunInProgressError:
        logger.info("Scheduled run: another analysis is running, so this one is skipped")
        return 0
    except Exception as e:
        logger.error(f"Scheduled run failed: {e}")
        whatsapp.send_problem("today's run failed. It tries again every hour until 22:15; the log says why.")
        return 1
    logger.info(f"Scheduled run finished: {result}")
    _back_up(new_results=True)  # after the run, so the copy has today's results and paper trades
    if _paper_days() > days_before:
        whatsapp.send_daily()
    elif _paper_expected(days_before):
        whatsapp.send_problem("today's run finished, but the paper portfolio was not updated. The log says why.")
    _copy_to_cloud(new_results=True)  # last, so a slow or missing cloud holds nothing up
    return 0


# ---------------------------------------------------------------- Task Scheduler

def _local_run_time(today: Optional[date] = None) -> datetime:
    """RUN_AT in India time, as this PC's local time."""
    day = today or date.today()
    india = pd.Timestamp(datetime.combine(day, RUN_AT)).tz_localize(EXCHANGE_TZ)
    return india.tz_convert(datetime.now().astimezone().tzinfo).tz_localize(None).to_pydatetime()


def _pythonw() -> Path:
    exe = Path(sys.executable)
    windowless = exe.with_name("pythonw.exe")
    return windowless if windowless.exists() else exe


def task_xml(user: Optional[str] = None) -> str:
    start = _local_run_time().replace(microsecond=0).isoformat()
    user = user or f"{os.environ.get('USERDOMAIN', '')}\\{os.environ.get('USERNAME', '')}".lstrip("\\")
    days = "".join(f"<{d}/>" for d in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday"))
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.4" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>Runs the equity analysis once per NSE trading day after the close. It does nothing when the day is already done or was a holiday.</Description>
  </RegistrationInfo>
  <Triggers>
    <CalendarTrigger>
      <StartBoundary>{start}</StartBoundary>
      <Repetition>
        <Interval>PT1H</Interval>
        <Duration>PT{RECHECK_HOURS}H</Duration>
        <StopAtDurationEnd>false</StopAtDurationEnd>
      </Repetition>
      <ScheduleByWeek>
        <DaysOfWeek>{days}</DaysOfWeek>
        <WeeksInterval>1</WeeksInterval>
      </ScheduleByWeek>
    </CalendarTrigger>
    <LogonTrigger>
      <UserId>{escape(user)}</UserId>
      <Delay>PT5M</Delay>
    </LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{escape(user)}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>true</RunOnlyIfNetworkAvailable>
    <ExecutionTimeLimit>PT2H</ExecutionTimeLimit>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{escape(str(_pythonw()))}</Command>
      <Arguments>{escape(f'"{PROJECT_ROOT / "run.py"}" --mode scheduled')}</Arguments>
      <WorkingDirectory>{escape(str(PROJECT_ROOT))}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""


def _schtasks(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["schtasks", *args], capture_output=True, text=True, timeout=30,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def install() -> None:
    """Create or replace the Windows scheduled task."""
    if os.name != "nt":
        raise RuntimeError("The daily run uses Windows Task Scheduler, so it needs Windows")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "task.xml"
        path.write_text(task_xml(), encoding="utf-16")
        result = _schtasks("/Create", "/TN", TASK_NAME, "/XML", str(path), "/F")
    if result.returncode != 0:
        raise RuntimeError(f"Could not create the scheduled task: {(result.stderr or result.stdout).strip()}")
    logger.info(f"Created the scheduled task '{TASK_NAME}'")


def remove() -> None:
    result = _schtasks("/Delete", "/TN", TASK_NAME, "/F")
    if result.returncode != 0 and installed():
        raise RuntimeError(f"Could not remove the scheduled task: {(result.stderr or result.stdout).strip()}")
    logger.info(f"Removed the scheduled task '{TASK_NAME}'")


def installed() -> bool:
    return os.name == "nt" and _schtasks("/Query", "/TN", TASK_NAME).returncode == 0


def status() -> dict[str, Any]:
    """Whether the task exists, when it next runs, and the latest scheduled run."""
    info: dict[str, Any] = {"installed": False, "next_run": None, "last_run": None}
    if os.name == "nt":
        result = _schtasks("/Query", "/TN", TASK_NAME, "/FO", "CSV", "/V")
        if result.returncode == 0:
            info["installed"] = True
            try:
                rows = pd.read_csv(io.StringIO(result.stdout))
                info["next_run"] = str(rows["Next Run Time"].iloc[0])
            except Exception:
                pass
    for run in database.recent_runs(limit=50).to_dict("records"):
        if run.get("source") == "schedule":
            info["last_run"] = run
            break
    return info


def next_run_text(when: Optional[str]) -> str:
    if not when or when.strip().upper() in ("N/A", "NAN"):
        return ""
    return f"Next check {when}."


def run_time_text() -> str:
    local = _local_run_time()
    last = local + timedelta(hours=RECHECK_HOURS)
    return f"weekdays at {local:%H:%M}, again every hour until {last:%H:%M} if needed, and after you sign in"
