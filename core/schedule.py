"""Starts a run every day while the app is closed, using the system's own scheduler."""

from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

logger = logging.getLogger(__name__)

TASK_NAME = "Naukri Job Assistant daily run"  # installer.iss removes it by this name
UNIT = "naukri-job-assistant"
FLAG = "--scheduled"
FAILED = "Your computer did not accept the daily run, so it was not changed."


def is_time(text: str) -> bool:
    return bool(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", text))


def command() -> list[str]:
    """Return what starts a scheduled run of this copy of the app."""
    if getattr(sys, "frozen", False):
        return [sys.executable, FLAG]
    python = Path(sys.executable)
    windowless = python.with_name("pythonw.exe")
    return [str(windowless if windowless.exists() else python), str(Path(__file__).resolve().parent.parent / "gui_app.py"), FLAG]


def task_xml(at: str, user: str) -> str:
    """Return the Windows Task Scheduler definition. A run missed while the PC was off starts when it is next on."""
    program, *arguments = command()
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Searches Naukri once a day with your saved settings.</Description></RegistrationInfo>
  <Triggers>
    <CalendarTrigger>
      <StartBoundary>{date.today().isoformat()}T{at}:00</StartBoundary>
      <ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay>
    </CalendarTrigger>
  </Triggers>
  <Principals><Principal id="Author"><UserId>{escape(user)}</UserId><LogonType>InteractiveToken</LogonType></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <ExecutionTimeLimit>PT3H</ExecutionTimeLimit>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{escape(program)}</Command>
      <Arguments>{escape(subprocess.list2cmdline(arguments))}</Arguments>
    </Exec>
  </Actions>
</Task>
"""


def unit_files(at: str) -> dict[str, str]:
    """Return the systemd timer for Linux, and the service it starts, by file name."""

    def quoted(part: str) -> str:
        # Inside quotes systemd still reads backslashes, % and $ as its own codes.
        for character, safe in (("\\", "\\\\"), ('"', '\\"'), ("%", "%%"), ("$", "$$")):
            part = part.replace(character, safe)
        return f'"{part}"'

    about = "[Unit]\nDescription=Naukri Job Assistant daily run\n\n"
    line = " ".join(map(quoted, command()))
    return {
        f"{UNIT}.service": f"{about}[Service]\nType=oneshot\nExecStart={line}\nTimeoutStartSec=3h\n",
        f"{UNIT}.timer": f"{about}[Timer]\nOnCalendar=*-*-* {at}:00\nPersistent=true\n\n[Install]\nWantedBy=timers.target\n",
    }


def _run(*args: str) -> bool:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        done = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=30, creationflags=flags)
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("%s could not run: %s", args[0], exc)
        return False
    if done.returncode:
        logger.warning("%s failed: %s", args[0], (done.stderr or done.stdout).strip()[:300])
    return done.returncode == 0


def _on_windows(at: str | None) -> bool:
    if at is None:
        return not _run("schtasks", "/query", "/tn", TASK_NAME) or _run("schtasks", "/delete", "/tn", TASK_NAME, "/f")
    user = "\\".join(filter(None, (os.getenv("USERDOMAIN"), os.getenv("USERNAME"))))
    with tempfile.TemporaryDirectory() as folder:
        definition = Path(folder) / "task.xml"
        definition.write_text(task_xml(at, user), encoding="utf-16")
        return _run("schtasks", "/create", "/tn", TASK_NAME, "/xml", str(definition), "/f")


def _on_linux(at: str | None) -> bool:
    folder = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config") / "systemd" / "user"
    timer = f"{UNIT}.timer"
    if at is None:
        if not (folder / timer).exists():
            return True
        if not _run("systemctl", "--user", "disable", "--now", timer):
            return False
        for name in unit_files("00:00"):
            (folder / name).unlink(missing_ok=True)
        return True
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in unit_files(at).items():
        (folder / name).write_text(text, encoding="utf-8")
    steps = (("daemon-reload",), ("enable", timer), ("restart", timer))
    return all(_run("systemctl", "--user", *step) for step in steps)


def set_daily_run(at: str | None) -> None:
    """Run every day at this time ("HH:MM"), or never when None."""
    if os.getenv("NAUKRI_DATA_DIR"):
        # A scheduled run would not know about that folder and would use the real data instead.
        raise ValueError("A copy of the app that uses a test folder cannot run on a schedule.")
    if at is not None and not is_time(at):
        raise ValueError("Enter the time as hours and minutes, for example 10:00.")
    if sys.platform == "win32":
        worked = _on_windows(at)
    elif sys.platform.startswith("linux"):
        worked = _on_linux(at)
    else:
        raise RuntimeError("Daily runs are available on Windows and ChromeOS only.")
    if not worked:
        raise RuntimeError(FAILED)
