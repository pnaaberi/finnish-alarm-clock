"""CLI entrypoint preserving 100% compatibility + stage-clock --perf telemetry."""

from __future__ import annotations

import argparse
from datetime import datetime
import subprocess
import sys
import time
from zoneinfo import ZoneInfo

from finnish_alarm import TIME_ZONE
from finnish_alarm.core import (
    AlarmConfig,
    AlarmValidationError,
    format_countdown,
    next_ring_datetime,
    parse_days,
    validate_duration,
    validate_time,
)
from .audio import ring
from .controller import AlarmController
from .storage import AlarmError, RuntimePaths
from .systemd import run_cmd


def print_status(controller: AlarmController, *, perf: bool = False) -> int:
    t0 = time.perf_counter()
    config = controller.load(required=False)
    t1 = time.perf_counter()
    if config is None:
        print("No alarm is configured.")
        if perf:
            print(f"perf: load_ms={(t1 - t0) * 1000:.3f} total_ms={(t1 - t0) * 1000:.3f}")
        return 0
    now = datetime.now(ZoneInfo(TIME_ZONE))
    next_dt = next_ring_datetime(config, now=now)
    t2 = time.perf_counter()
    state = "on" if config.enabled else "off"
    countdown = format_countdown(next_dt, now=now)
    print(
        f"Alarm: {state}; {config.time} {TIME_ZONE}; {', '.join(config.days)}; "
        f"rings for {config.duration_seconds}s ({countdown})"
    )
    print(f"Finnish time now: {now:%Y-%m-%d %H:%M:%S %Z}")
    if config.enabled and controller.paths.timer_file.exists():
        run_cmd(["systemctl", "--user", "list-timers", "finnish-alarm.timer", "--no-pager"], check=False)
    t3 = time.perf_counter()
    if perf:
        print(
            f"perf: s0_load_ms={(t1 - t0) * 1000:.3f} "
            f"s1_calc_ms={(t2 - t1) * 1000:.3f} "
            f"s2_systemd_ms={(t3 - t2) * 1000:.3f} "
            f"total_ms={(t3 - t0) * 1000:.3f}"
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="A local Europe/Helsinki alarm clock.")
    commands = parser.add_subparsers(dest="command", required=True)
    set_parser = commands.add_parser("set", help="set and enable an alarm")
    set_parser.add_argument("time", help="24-hour Finnish time, e.g. 07:00")
    set_parser.add_argument("days", nargs="?", default="daily", help="daily, weekdays, weekends, or mon,tue,...")
    set_parser.add_argument(
        "--duration",
        type=int,
        default=300,
        choices=range(10, 3601),
        metavar="SECONDS",
        help="ring duration (10-3600; default 300)",
    )
    status_parser = commands.add_parser("status", help="show alarm and timer status")
    status_parser.add_argument("--perf", action="store_true", help="print stage-by-stage timing in ms")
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


def main(argv: list[str] | None = None, paths: RuntimePaths | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    controller = AlarmController(paths)
    try:
        if args.command == "set":
            config = AlarmConfig(
                enabled=True,
                time=validate_time(args.time),
                days=parse_days(args.days),
                duration_seconds=validate_duration(args.duration),
            )
            controller.save_schedule(config)
            print(f"Set alarm for {config.time} {TIME_ZONE} ({', '.join(config.days)}).")
            return print_status(controller)
        if args.command == "status":
            return print_status(controller, perf=bool(getattr(args, "perf", False)))
        if args.command == "on":
            controller.turn_on()
            return print_status(controller)
        if args.command == "off":
            controller.turn_off()
            print("Alarm disabled; settings were kept.")
            return 0
        if args.command == "remove":
            controller.remove()
            print("Alarm settings removed and timer disabled.")
            return 0
        if args.command == "test":
            controller.start_test(seconds=4)
            print("Test alarm started. Use 'finnish-alarm stop' to silence it.")
            return 0
        if args.command == "stop":
            stopped_test = controller.stop_sound()
            print("Alarm stopped." if not stopped_test else "Alarm and test sound stopped.")
            return 0
        if args.command == "uninstall":
            controller.uninstall()
            print("Finnish Alarm Clock systemd units removed; saved settings were kept.")
            return 0
        if args.command == "ring":
            if args.seconds is not None:
                return ring(controller.paths, args.seconds, test=args.test)
            config = controller.load(required=False)
            seconds = config.duration_seconds if config is not None else 300
            return ring(controller.paths, seconds, test=args.test)
        raise AlarmError("Unknown command")
    except (AlarmError, AlarmValidationError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    except subprocess.CalledProcessError as error:
        print(f"Error: command failed ({' '.join(error.cmd)}): exit {error.returncode}", file=sys.stderr)
        return error.returncode or 1
