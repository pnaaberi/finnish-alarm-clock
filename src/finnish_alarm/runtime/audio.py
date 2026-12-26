"""Audio playback, PID-verified test-process control, and desktop notifications."""

from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
from typing import Any
from zoneinfo import ZoneInfo

from finnish_alarm import APP_NAME, TIME_ZONE
from .storage import SOUND_FILE, AlarmError, RuntimePaths, atomic_write, ensure_runtime_dir
from .systemd import run_cmd


def process_start_ticks(pid: int) -> str | None:
    """Linux process start time, used to reject a reused PID safely."""
    try:
        stat_text = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
        return stat_text.rsplit(") ", 1)[1].split()[19]
    except (IndexError, OSError):
        return None


def save_test_process(paths: RuntimePaths, pid: int) -> None:
    ensure_runtime_dir(paths)
    start_ticks = process_start_ticks(pid)
    if start_ticks is None:
        raise AlarmError("The test alarm did not start.")
    payload = json.dumps({"pid": pid, "start_ticks": start_ticks}) + "\n"
    atomic_write(paths.test_process_file, payload, 0o600)


def clear_test_process(paths: RuntimePaths, pid: int) -> None:
    """Remove test state only when it still belongs to this finished test."""
    try:
        data = json.loads(paths.test_process_file.read_text(encoding="utf-8"))
        if int(data["pid"]) == pid:
            paths.test_process_file.unlink()
    except (KeyError, TypeError, ValueError, OSError, json.JSONDecodeError):
        pass


def test_alarm_active(paths: RuntimePaths) -> bool:
    """Return True only for a live test process launched by this app."""
    try:
        state = json.loads(paths.test_process_file.read_text(encoding="utf-8"))
        pid = int(state["pid"])
        if state["start_ticks"] != process_start_ticks(pid):
            return False
        command = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
        return str(paths.program).encode() in command and b"ring" in command and b"--test" in command
    except (KeyError, TypeError, ValueError, OSError, json.JSONDecodeError):
        return False


def stop_test_process(paths: RuntimePaths) -> bool:
    """Stop only a test process group we launched, never an arbitrary reused PID."""
    try:
        saved = json.loads(paths.test_process_file.read_text(encoding="utf-8"))
        pid = int(saved["pid"])
        valid = saved["start_ticks"] == process_start_ticks(pid)
        command = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
        valid = valid and str(paths.program).encode() in command and b"ring" in command and b"--test" in command
        valid = valid and os.getpgid(pid) == pid
        if valid:
            os.killpg(pid, signal.SIGTERM)
            return True
    except (KeyError, TypeError, ValueError, OSError, json.JSONDecodeError):
        pass
    finally:
        try:
            paths.test_process_file.unlink()
        except FileNotFoundError:
            pass
    return False


def start_test_process(paths: RuntimePaths, *, seconds: int = 4) -> None:
    """Start an isolated short test sound process."""
    try:
        stale = stop_test_process(paths)
        if stale:
            time.sleep(0.05)  # perf-ok: brief settle only when replacing an active test
        process = subprocess.Popen(
            [sys.executable, str(paths.program), "ring", "--test", "--seconds", str(seconds)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        save_test_process(paths, process.pid)
    except OSError as error:
        raise AlarmError(f"Could not start test alarm: {error}") from error


def stop_all_sounds(paths: RuntimePaths) -> bool:
    if shutil.which("systemctl"):
        run_cmd(["systemctl", "--user", "stop", "finnish-alarm.service"], check=False, quiet=True)
        run_cmd(["systemctl", "--user", "reset-failed", "finnish-alarm.service"], check=False, quiet=True)
    return stop_test_process(paths)


def notify(summary: str, body: str) -> None:
    command = shutil.which("notify-send")
    if command:
        subprocess.run(
            [command, "--urgency=critical", "--app-name", APP_NAME, "--expire-time=0", summary, body],
            check=False,
        )


def alarm_clock() -> float:
    """Duration clock that advances while the host is suspended."""
    boottime = getattr(time, "CLOCK_BOOTTIME", None)
    if boottime is not None:
        try:
            return time.clock_gettime(boottime)
        except (OSError, ValueError):
            pass
    return time.monotonic()


def stop_player(process: subprocess.Popen[Any]) -> None:
    """Reap one player even when it ignores SIGTERM."""
    if process.poll() is not None:
        return
    try:
        process.terminate()
    except OSError:
        return
    try:
        process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        try:
            process.kill()
        except OSError:
            return
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            pass


def ring(paths: RuntimePaths, seconds: int, *, test: bool = False) -> int:
    if not SOUND_FILE.is_file():
        raise AlarmError(f"Alarm sound is missing: {SOUND_FILE}")
    now = datetime.now(ZoneInfo(TIME_ZONE))
    label = f"{now:%H:%M} {TIME_ZONE}"
    notify(
        "Sound test" if test else "Alarm",
        f"{label} - Open the alarm tray and choose Silence now to stop.",
    )
    player = shutil.which("paplay") or shutil.which("pw-play")
    if not player:
        raise AlarmError("No supported audio player found (paplay or pw-play).")
    deadline = alarm_clock() + seconds
    previous_term = signal.getsignal(signal.SIGTERM)
    signal.signal(signal.SIGTERM, lambda _signum, _frame: (_ for _ in ()).throw(KeyboardInterrupt()))
    process: subprocess.Popen[Any] | None = None
    try:
        while alarm_clock() < deadline:
            try:
                process = subprocess.Popen(
                    [player, str(SOUND_FILE)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except OSError as error:
                raise AlarmError(f"Could not start audio player: {error}") from error
            try:
                process.wait(timeout=min(10, max(1, deadline - alarm_clock())))
            except subprocess.TimeoutExpired:
                stop_player(process)
            finally:
                stop_player(process)
                process = None
            remaining = deadline - alarm_clock()
            if remaining > 0:
                time.sleep(min(2, remaining))  # perf-ok: intentional cadence gap between rings
    except KeyboardInterrupt:
        return 130
    finally:
        if process is not None:
            stop_player(process)
        signal.signal(signal.SIGTERM, previous_term)
        if test:
            clear_test_process(paths, os.getpid())
    return 0
