#!/usr/bin/env python3
"""A small, local alarm clock scheduled in Europe/Helsinki time."""

from __future__ import annotations

import argparse
import json
import os
import re
import signal
import shutil
import stat
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


APP_NAME = "Finnish Alarm Clock"
APP_ID = "finnish-alarm"
TIME_ZONE = "Europe/Helsinki"
MANAGED_MARKER = "# Managed by Finnish Alarm Clock; remove with finnish-alarm uninstall."
SOUND_FILE = Path("/usr/share/sounds/freedesktop/stereo/alarm-clock-elapsed.oga")
DAY_NAMES = {
    "mon": "Mon", "monday": "Mon",
    "tue": "Tue", "tues": "Tue", "tuesday": "Tue",
    "wed": "Wed", "wednesday": "Wed",
    "thu": "Thu", "thur": "Thu", "thurs": "Thu", "thursday": "Thu",
    "fri": "Fri", "friday": "Fri",
    "sat": "Sat", "saturday": "Sat",
    "sun": "Sun", "sunday": "Sun",
}
ORDERED_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
WEEKDAY_SET = set(ORDERED_DAYS[:5])

PROGRAM = Path(__file__).resolve()
CONFIG_ROOT = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
CONFIG_DIR = CONFIG_ROOT / "finnish-alarm-clock"
CONFIG_FILE = CONFIG_DIR / "alarm.json"
RUNTIME_DIR = Path(os.environ.get("XDG_RUNTIME_DIR", f"/tmp/finnish-alarm-{os.getuid()}"))
TEST_PROCESS_FILE = RUNTIME_DIR / "finnish-alarm-clock-test.json"
USER_UNIT_DIR = CONFIG_ROOT / "systemd" / "user"
SERVICE_FILE = USER_UNIT_DIR / "finnish-alarm.service"
TIMER_FILE = USER_UNIT_DIR / "finnish-alarm.timer"
AUTOSTART_FILE = CONFIG_ROOT / "autostart" / "finnish-alarm-clock-tray.desktop"
AUTOSTART_MARKER = "# Managed by Finnish Alarm Clock; remove with finnish-alarm uninstall."
ICON_MARKER = f"<!-- {MANAGED_MARKER[2:]} -->"
DATA_ROOT = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
USER_ICON_DIR = DATA_ROOT / "icons" / "hicolor" / "64x64" / "apps"
ICON_FILES = ("finnish-alarm-clock.svg", "finnish-alarm-clock-ringing.svg")


class AlarmError(RuntimeError):
    pass


def run(command: list[str], *, check: bool = True, quiet: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        check=check,
        text=True,
        stdout=subprocess.DEVNULL if quiet else None,
        stderr=subprocess.DEVNULL if quiet else None,
    )


def atomic_write(path: Path, text: str, mode: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    try:
        temporary.write_text(text, encoding="utf-8")
        temporary.chmod(mode)
        temporary.replace(path)
    finally:
        if temporary.exists():
            temporary.unlink()


def saved_file(path: Path) -> tuple[str, int] | None:
    """Capture a small file so a failed multi-step update can restore it."""
    try:
        details = path.stat()
        return path.read_text(encoding="utf-8"), stat.S_IMODE(details.st_mode)
    except FileNotFoundError:
        return None
    except OSError as error:
        raise AlarmError(f"Could not read existing settings {path}: {error}") from error


def restore_file(path: Path, saved: tuple[str, int] | None) -> None:
    if saved is None:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
    else:
        text, mode = saved
        atomic_write(path, text, mode)


def process_start_ticks(pid: int) -> str | None:
    """Linux process start time, used to reject a reused PID safely."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
        return stat.rsplit(") ", 1)[1].split()[19]
    except (IndexError, OSError):
        return None


def save_test_process(pid: int) -> None:
    ensure_runtime_dir()
    start_ticks = process_start_ticks(pid)
    if start_ticks is None:
        raise AlarmError("The test alarm did not start.")
    atomic_write(TEST_PROCESS_FILE, json.dumps({"pid": pid, "start_ticks": start_ticks}) + "\n", 0o600)


def ensure_runtime_dir() -> None:
    """Keep fallback runtime state private before trusting it for process control."""
    try:
        RUNTIME_DIR.mkdir(parents=True, mode=0o700, exist_ok=True)
        details = RUNTIME_DIR.stat()
        if not stat.S_ISDIR(details.st_mode) or details.st_uid != os.getuid():
            raise AlarmError(f"Unsafe runtime directory: {RUNTIME_DIR}")
        RUNTIME_DIR.chmod(0o700)
    except OSError as error:
        raise AlarmError(f"Could not prepare runtime directory {RUNTIME_DIR}: {error}") from error


def clear_test_process(pid: int) -> None:
    """Remove test state only when it still belongs to this finished test."""
    try:
        if int(json.loads(TEST_PROCESS_FILE.read_text(encoding="utf-8"))["pid"]) == pid:
            TEST_PROCESS_FILE.unlink()
    except (KeyError, TypeError, ValueError, OSError, json.JSONDecodeError):
        pass


def stop_test_process() -> bool:
    """Stop only a test process group we launched, never an arbitrary reused PID."""
    try:
        saved = json.loads(TEST_PROCESS_FILE.read_text(encoding="utf-8"))
        pid = int(saved["pid"])
        valid = saved["start_ticks"] == process_start_ticks(pid)
        command = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
        valid = valid and str(PROGRAM).encode() in command and b"ring" in command and b"--test" in command
        valid = valid and os.getpgid(pid) == pid
        if valid:
            os.killpg(pid, signal.SIGTERM)
            return True
    except (KeyError, TypeError, ValueError, OSError, json.JSONDecodeError):
        pass
    finally:
        try:
            TEST_PROCESS_FILE.unlink()
        except FileNotFoundError:
            pass
    return False


def validate_time(value: str) -> str:
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
        raise AlarmError("Time must use 24-hour HH:MM format, for example 07:00.")
    return value


def parse_days(value: str) -> list[str]:
    compact = value.strip().lower()
    if compact in {"daily", "everyday", "all"}:
        return list(ORDERED_DAYS)
    if compact in {"weekdays", "workdays"}:
        return list(ORDERED_DAYS[:5])
    if compact in {"weekends", "weekend"}:
        return list(ORDERED_DAYS[5:])
    values = [part.strip() for part in compact.split(",") if part.strip()]
    if not values:
        raise AlarmError("Days must be daily, weekdays, weekends, or comma-separated days.")
    try:
        selected = {DAY_NAMES[item] for item in values}
    except KeyError as error:
        raise AlarmError(f"Unknown day: {error.args[0]}") from error
    return [day for day in ORDERED_DAYS if day in selected]


def load_config(required: bool = True) -> dict[str, Any] | None:
    if not CONFIG_FILE.exists():
        if required:
            raise AlarmError("No alarm is set. Run: finnish-alarm set 07:00 weekdays")
        return None
    try:
        config = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        alarm_time = validate_time(str(config["time"]))
        days = parse_days(",".join(config["days"]))
        seconds = int(config.get("duration_seconds", 300))
        if not 10 <= seconds <= 3600:
            raise ValueError("duration")
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as error:
        raise AlarmError(f"Invalid alarm settings in {CONFIG_FILE}: {error}") from error
    return {
        "enabled": bool(config.get("enabled", True)),
        "time": alarm_time,
        "days": days,
        "duration_seconds": seconds,
        # Old settings may contain this field.  Keep it disabled and otherwise
        # ignore it: this app no longer drives controller hardware.
        "vibration_enabled": False,
    }


def save_config(config: dict[str, Any]) -> None:
    atomic_write(CONFIG_FILE, json.dumps(config, indent=2, sort_keys=True) + "\n", 0o600)


def calendar_specs(config: dict[str, Any]) -> list[str]:
    hour, minute = config["time"].split(":")
    clock = f"{hour}:{minute}:00 {TIME_ZONE}"
    days = config["days"]
    day_spec = "*-*-*" if days == list(ORDERED_DAYS) else ",".join(days) + " *-*-*"
    specs = [f"{day_spec} {clock}"]

    # Finland skips 03:00–03:59 on the last Sunday in March.  A 03:xx
    # alarm therefore runs at the corresponding first valid 04:xx time.
    # The autumn repeated 03:xx fires once at the first occurrence; systemd
    # calendar rules intentionally do not produce a duplicate event.
    if hour == "03" and "Sun" in days:
        specs.append(f"Sun *-03-25..31 04:{minute}:00 {TIME_ZONE}")
    return specs


def service_unit(config: dict[str, Any] | None = None) -> str:
    duration = int((config or {}).get("duration_seconds", 300))
    return f"""{MANAGED_MARKER}
[Unit]
Description=Ring Finnish Alarm Clock
Wants=pipewire-pulse.service
After=pipewire-pulse.service

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 {systemd_quote(PROGRAM)} ring --seconds {duration} --vibrate off
TimeoutStartSec=61min
KillMode=control-group
NoNewPrivileges=true
PrivateTmp=true
UMask=0077
"""


def systemd_quote(value: str | Path) -> str:
    """Quote one systemd ExecStart argument, including literal percent signs."""
    escaped = str(value).replace("%", "%%").replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def timer_unit(config: dict[str, Any]) -> str:
    calendars = "\n".join(f"OnCalendar={spec}" for spec in calendar_specs(config))
    return f"""{MANAGED_MARKER}
[Unit]
Description=Finnish Alarm Clock ({config['time']} {','.join(config['days'])})

[Timer]
{calendars}
AccuracySec=1s
RandomizedDelaySec=0
Persistent=true
WakeSystem=true
Unit=finnish-alarm.service

[Install]
WantedBy=timers.target
"""


def desktop_quote(value: str | Path) -> str:
    """Quote one Desktop Entry Exec argument without invoking a shell."""
    escaped = str(value).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def autostart_entry() -> str:
    tray_launcher = PROGRAM.with_name("finnish-alarm-tray")
    return f"""{AUTOSTART_MARKER}
[Desktop Entry]
Type=Application
Name=Finnish Alarm Clock
Comment=Control the Finnish-time alarm from the system tray
Exec={desktop_quote(tray_launcher)}
Icon=alarm
Terminal=false
StartupNotify=false
X-GNOME-Autostart-enabled=true
OnlyShowIn=KDE;
"""


def install_icons() -> None:
    for name in ICON_FILES:
        source = PROGRAM.with_name(name)
        destination = USER_ICON_DIR / name
        if not source.is_file():
            raise AlarmError(f"Alarm icon is missing: {source}")
        if destination.exists() and not managed_icon(destination):
            raise AlarmError(f"Refusing to overwrite unrecognized icon: {destination}")
        atomic_write(destination, source.read_text(encoding="utf-8"), 0o644)


def require_supported_project_path() -> None:
    """Desktop Entry Exec cannot portably represent these project-path characters."""
    unsupported = set("$`\\\n\r")
    if any(character in unsupported for character in str(PROGRAM)):
        raise AlarmError(
            "The project path contains $, backticks, backslashes, or a newline. "
            "Move it to a simpler path before changing the alarm."
        )


def require_commands(*commands: str) -> None:
    missing = [command for command in commands if shutil.which(command) is None]
    if missing:
        raise AlarmError("Missing required command(s): " + ", ".join(missing))


def user_manager_config_root() -> Path:
    """Return the configuration root used by the already-running user manager."""
    require_commands("systemctl")
    result = subprocess.run(
        ["systemctl", "--user", "show-environment"],
        text=True,
        capture_output=True,
    )
    if result.returncode:
        raise AlarmError("Could not inspect the running user systemd manager.")
    values = {}
    for line in result.stdout.splitlines():
        key, separator, value = line.partition("=")
        if separator:
            values[key] = value
    config_home = values.get("XDG_CONFIG_HOME")
    manager_home = values.get("HOME")
    if config_home:
        root = Path(config_home)
    elif manager_home:
        root = Path(manager_home) / ".config"
    else:
        raise AlarmError("The running user systemd manager has no HOME or XDG_CONFIG_HOME.")
    if not root.is_absolute():
        raise AlarmError("The running user systemd manager has an invalid XDG_CONFIG_HOME.")
    return root


def require_manager_unit_path() -> None:
    """Avoid saving a schedule the live user manager can never load."""
    manager_dir = user_manager_config_root() / "systemd" / "user"
    if USER_UNIT_DIR.resolve() != manager_dir.resolve():
        raise AlarmError(
            "This shell's HOME/XDG_CONFIG_HOME differs from the running user systemd manager. "
            "Run finnish-alarm from the desktop session's normal environment."
        )


def install(config: dict[str, Any]) -> None:
    require_commands("systemctl", "systemd-analyze", "python3")
    require_supported_project_path()
    if not SOUND_FILE.is_file():
        raise AlarmError(f"Alarm sound is missing: {SOUND_FILE}")
    for path in (SERVICE_FILE, TIMER_FILE, AUTOSTART_FILE):
        if path.exists() and not managed_file(path):
            raise AlarmError(f"Refusing to overwrite unrecognized integration file: {path}")
    install_icons()
    atomic_write(SERVICE_FILE, service_unit(config), 0o600)
    atomic_write(TIMER_FILE, timer_unit(config), 0o600)
    result = subprocess.run(
        ["systemd-analyze", "verify", "--user", str(SERVICE_FILE), str(TIMER_FILE)],
        text=True,
        capture_output=True,
    )
    if result.returncode:
        raise AlarmError("Generated systemd units failed validation:\n" + result.stderr.strip())
    run(["systemctl", "--user", "daemon-reload"])
    run(["systemctl", "--user", "enable", "--now", "finnish-alarm.timer"])
    atomic_write(AUTOSTART_FILE, autostart_entry(), 0o600)


def save_and_install(config: dict[str, Any]) -> None:
    """Keep saved settings aligned with the timer when installation fails."""
    require_manager_unit_path()
    require_supported_project_path()
    previous = {path: saved_file(path) for path in (CONFIG_FILE, SERVICE_FILE, TIMER_FILE, AUTOSTART_FILE)}
    timer_was_enabled = run(["systemctl", "--user", "is-enabled", "finnish-alarm.timer"], check=False, quiet=True).returncode == 0
    save_config(config)
    try:
        install(config)
    except Exception:
        rollback_errors = []
        try:
            for path in (CONFIG_FILE, SERVICE_FILE, TIMER_FILE, AUTOSTART_FILE):
                restore_file(path, previous[path])
            reload_result = run(["systemctl", "--user", "daemon-reload"], check=False, quiet=True)
            if reload_result.returncode:
                rollback_errors.append("reload")
            timer_command = ["systemctl", "--user", "enable" if timer_was_enabled else "disable", "--now", "finnish-alarm.timer"]
            timer_result = run(timer_command, check=False, quiet=True)
            if timer_result.returncode:
                rollback_errors.append("timer state")
        except OSError:
            rollback_errors.append("files")
        if rollback_errors:
            raise AlarmError("Alarm installation failed and rollback was incomplete: " + ", ".join(rollback_errors))
        raise


def disable_timer() -> None:
    require_manager_unit_path()
    disabled = run(["systemctl", "--user", "disable", "--now", "finnish-alarm.timer"], check=False, quiet=True)
    if disabled.returncode:
        raise AlarmError("Could not disable the alarm timer; settings were not changed.")
    run(["systemctl", "--user", "reset-failed", "finnish-alarm.timer"], check=False, quiet=True)


def managed_file(path: Path) -> bool:
    try:
        return MANAGED_MARKER in path.read_text(encoding="utf-8")
    except OSError:
        return False


def managed_icon(path: Path) -> bool:
    try:
        return ICON_MARKER in path.read_text(encoding="utf-8")
    except OSError:
        return False


def uninstall() -> None:
    require_manager_unit_path()
    for path in (SERVICE_FILE, TIMER_FILE, AUTOSTART_FILE):
        if path.exists() and not managed_file(path):
            raise AlarmError(f"Refusing to remove unrecognized integration file: {path}")
    disable_timer()
    for path in (SERVICE_FILE, TIMER_FILE):
        if path.exists():
            path.unlink()
    if AUTOSTART_FILE.exists() and managed_file(AUTOSTART_FILE):
        AUTOSTART_FILE.unlink()
    for name in ICON_FILES:
        path = USER_ICON_DIR / name
        if path.exists() and managed_icon(path):
            path.unlink()
    run(["systemctl", "--user", "daemon-reload"], check=False, quiet=True)


def status() -> int:
    config = load_config(required=False)
    if config is None:
        print("No alarm is configured.")
        return 0
    now = datetime.now(ZoneInfo(TIME_ZONE))
    state = "on" if config["enabled"] else "off"
    print(f"Alarm: {state}; {config['time']} {TIME_ZONE}; {', '.join(config['days'])}; rings for {config['duration_seconds']}s")
    print(f"Finnish time now: {now:%Y-%m-%d %H:%M:%S %Z}")
    if config["enabled"] and TIMER_FILE.exists():
        run(["systemctl", "--user", "list-timers", "finnish-alarm.timer", "--no-pager"], check=False)
    return 0


def notify(summary: str, body: str) -> None:
    command = shutil.which("notify-send")
    if command:
        subprocess.run([command, "--urgency=critical", "--app-name", APP_NAME, "--expire-time=0", summary, body], check=False)


def alarm_clock() -> float:
    """A duration clock that advances while the Steam Deck is suspended."""
    boottime = getattr(time, "CLOCK_BOOTTIME", None)
    if boottime is not None:
        try:
            return time.clock_gettime(boottime)
        except (OSError, ValueError):
            pass
    return time.monotonic()


def stop_player(process: subprocess.Popen[Any]) -> None:
    """Reap one player even when it ignores SIGTERM or its parent is stopped."""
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


def ring(seconds: int, test: bool = False) -> int:
    if not SOUND_FILE.is_file():
        raise AlarmError(f"Alarm sound is missing: {SOUND_FILE}")
    now = datetime.now(ZoneInfo(TIME_ZONE))
    label = f"{now:%H:%M} {TIME_ZONE}"
    notify(
        "Sound test" if test else "Alarm",
        label + " — To silence it, open the alarm tray and choose Stop sound now.",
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
                process = subprocess.Popen([player, str(SOUND_FILE)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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
                time.sleep(min(2, remaining))
    except KeyboardInterrupt:
        return 130
    finally:
        if process is not None:
            stop_player(process)
        signal.signal(signal.SIGTERM, previous_term)
        if test:
            clear_test_process(os.getpid())
    return 0


def cmd_set(args: argparse.Namespace) -> int:
    config = {
        "enabled": True,
        "time": validate_time(args.time),
        "days": parse_days(args.days),
        "duration_seconds": args.duration,
        "vibration_enabled": False,
    }
    save_and_install(config)
    print(f"Set alarm for {config['time']} {TIME_ZONE} ({', '.join(config['days'])}).")
    return status()


def cmd_on(_: argparse.Namespace) -> int:
    config = load_config()
    assert config is not None
    config["enabled"] = True
    save_and_install(config)
    return status()


def cmd_off(_: argparse.Namespace) -> int:
    config = load_config()
    assert config is not None
    disable_timer()
    config["enabled"] = False
    try:
        save_config(config)
    except OSError as error:
        restored = run(["systemctl", "--user", "enable", "--now", "finnish-alarm.timer"], check=False, quiet=True)
        if restored.returncode:
            raise AlarmError("Could not save disabled settings and could not restore the timer.") from error
        raise AlarmError(f"Could not save disabled alarm settings: {error}") from error
    print("Alarm disabled; settings were kept.")
    return 0


def cmd_remove(_: argparse.Namespace) -> int:
    disable_timer()
    try:
        if CONFIG_FILE.exists():
            CONFIG_FILE.unlink()
    except OSError as error:
        restored = run(["systemctl", "--user", "enable", "--now", "finnish-alarm.timer"], check=False, quiet=True)
        if restored.returncode:
            raise AlarmError("Could not remove settings and could not restore the timer.") from error
        raise AlarmError(f"Could not remove alarm settings: {error}") from error
    print("Alarm settings removed and timer disabled.")
    return 0


def cmd_test(_: argparse.Namespace) -> int:
    # Keep tests out of the tray's process group.  That lets `stop` terminate
    # the ring and any player it spawned without affecting the tray itself.
    try:
        stale = stop_test_process()
        if stale:
            time.sleep(0.05)
        process = subprocess.Popen(
            [sys.executable, str(PROGRAM), "ring", "--test", "--seconds", "4"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        save_test_process(process.pid)
    except OSError as error:
        raise AlarmError(f"Could not start test alarm: {error}") from error
    print("Test alarm started. Use 'finnish-alarm stop' to silence it.")
    return 0


def cmd_stop(_: argparse.Namespace) -> int:
    if shutil.which("systemctl"):
        run(["systemctl", "--user", "stop", "finnish-alarm.service"], check=False, quiet=True)
        # A user-requested silence is successful control flow, not a failed alarm.
        run(["systemctl", "--user", "reset-failed", "finnish-alarm.service"], check=False, quiet=True)
    stopped_test = stop_test_process()
    print("Alarm stopped." if not stopped_test else "Alarm and test sound stopped.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="A local Europe/Helsinki alarm clock.")
    commands = parser.add_subparsers(dest="command", required=True)
    set_parser = commands.add_parser("set", help="set and enable an alarm")
    set_parser.add_argument("time", help="24-hour Finnish time, e.g. 07:00")
    set_parser.add_argument("days", nargs="?", default="daily", help="daily, weekdays, weekends, or mon,tue,...")
    set_parser.add_argument("--duration", type=int, default=300, choices=range(10, 3601), metavar="SECONDS", help="ring duration (10–3600; default 300)")
    commands.add_parser("status", help="show alarm and timer status")
    commands.add_parser("on", help="enable the saved alarm")
    commands.add_parser("off", help="disable the alarm but keep settings")
    commands.add_parser("remove", help="delete saved alarm settings")
    commands.add_parser("test", help="play a four-second test alarm")
    commands.add_parser("stop", help="silence a ringing alarm")
    commands.add_parser("uninstall", help="remove only this app's systemd units; keep settings")
    ring_parser = commands.add_parser("ring", help=argparse.SUPPRESS)
    ring_parser.add_argument("--test", action="store_true")
    ring_parser.add_argument("--seconds", type=int)
    ring_parser.add_argument("--vibrate", choices=("off",), default="off", help=argparse.SUPPRESS)
    commands.metavar = "{set,status,on,off,remove,test,stop,uninstall}"
    commands._choices_actions = [action for action in commands._choices_actions if action.dest != "ring"]
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        if args.command == "set":
            return cmd_set(args)
        if args.command == "status":
            return status()
        if args.command == "on":
            return cmd_on(args)
        if args.command == "off":
            return cmd_off(args)
        if args.command == "remove":
            return cmd_remove(args)
        if args.command == "test":
            return cmd_test(args)
        if args.command == "stop":
            return cmd_stop(args)
        if args.command == "uninstall":
            uninstall()
            print("Finnish Alarm Clock systemd units removed; saved settings were kept.")
            return 0
        if args.command == "ring":
            if args.seconds is not None:
                return ring(args.seconds, test=args.test)
            config = load_config(required=False)
            seconds = args.seconds or (config["duration_seconds"] if config else 300)
            return ring(seconds, test=args.test)
        raise AlarmError("Unknown command")
    except AlarmError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    except subprocess.CalledProcessError as error:
        print(f"Error: command failed ({' '.join(error.cmd)}): exit {error.returncode}", file=sys.stderr)
        return error.returncode or 1


if __name__ == "__main__":
    raise SystemExit(main())
