"""Pure Europe/Helsinki alarm schedule, DST rules, and formatting."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import re
from typing import Any
from zoneinfo import ZoneInfo

from finnish_alarm import TIME_ZONE

DAY_NAMES: dict[str, str] = {
    "mon": "Mon",
    "monday": "Mon",
    "tue": "Tue",
    "tues": "Tue",
    "tuesday": "Tue",
    "wed": "Wed",
    "wednesday": "Wed",
    "thu": "Thu",
    "thur": "Thu",
    "thurs": "Thu",
    "thursday": "Thu",
    "fri": "Fri",
    "friday": "Fri",
    "sat": "Sat",
    "saturday": "Sat",
    "sun": "Sun",
    "sunday": "Sun",
}
ORDERED_DAYS: tuple[str, ...] = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
WEEKDAYS: frozenset[str] = frozenset(ORDERED_DAYS[:5])
WEEKENDS: frozenset[str] = frozenset(ORDERED_DAYS[5:])
DAY_LABELS: dict[str, str] = {
    "Mon": "Monday",
    "Tue": "Tuesday",
    "Wed": "Wednesday",
    "Thu": "Thursday",
    "Fri": "Friday",
    "Sat": "Saturday",
    "Sun": "Sunday",
}
_TIME_RE = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d")
_HELSINKI = ZoneInfo(TIME_ZONE)


class AlarmValidationError(ValueError):
    """Raised when alarm schedule inputs violate domain invariants."""


@dataclass(frozen=True)
class AlarmConfig:
    enabled: bool
    time: str
    days: tuple[str, ...]
    duration_seconds: int = 300

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "time": self.time,
            "days": list(self.days),
            "duration_seconds": self.duration_seconds,
            "vibration_enabled": False,
        }


def validate_time(value: str) -> str:
    if not isinstance(value, str) or not _TIME_RE.fullmatch(value):
        raise AlarmValidationError("Time must use 24-hour HH:MM format, for example 07:00.")
    return value


def validate_duration(value: Any) -> int:
    if isinstance(value, bool):
        raise AlarmValidationError("Duration must be an integer between 10 and 3600 seconds.")
    try:
        seconds = int(value)
    except (TypeError, ValueError) as error:
        raise AlarmValidationError("Duration must be an integer between 10 and 3600 seconds.") from error
    if not 10 <= seconds <= 3600:
        raise AlarmValidationError("Duration must be between 10 and 3600 seconds.")
    return seconds


def parse_days(value: str) -> tuple[str, ...]:
    if not isinstance(value, str):
        raise AlarmValidationError("Days must be daily, weekdays, weekends, or comma-separated days.")
    compact = value.strip().lower()
    if compact in {"daily", "everyday", "all"}:
        return ORDERED_DAYS
    if compact in {"weekdays", "workdays"}:
        return ORDERED_DAYS[:5]
    if compact in {"weekends", "weekend"}:
        return ORDERED_DAYS[5:]
    parts = [part.strip() for part in compact.split(",") if part.strip()]
    if not parts:
        raise AlarmValidationError("Days must be daily, weekdays, weekends, or comma-separated days.")
    selected: set[str] = set()
    for item in parts:
        if item not in DAY_NAMES:
            raise AlarmValidationError(f"Unknown day: {item}")
        selected.add(DAY_NAMES[item])
    return tuple(day for day in ORDERED_DAYS if day in selected)


def normalize_config(raw: Any) -> AlarmConfig:
    if not isinstance(raw, dict):
        raise AlarmValidationError("Alarm settings must be a JSON object.")
    if "time" not in raw or "days" not in raw:
        raise AlarmValidationError("Alarm settings must include 'time' and 'days'.")
    alarm_time = validate_time(str(raw["time"]))
    raw_days = raw["days"]
    if not isinstance(raw_days, (list, tuple)):
        raise AlarmValidationError("Alarm 'days' must be a list of day names.")
    days = parse_days(",".join(str(item) for item in raw_days))
    duration = validate_duration(raw.get("duration_seconds", 300))
    return AlarmConfig(
        enabled=bool(raw.get("enabled", True)),
        time=alarm_time,
        days=days,
        duration_seconds=duration,
    )


def calendar_specs(config: AlarmConfig) -> list[str]:
    hour, minute = config.time.split(":")
    clock = f"{hour}:{minute}:00 {TIME_ZONE}"
    day_spec = "*-*-*" if config.days == ORDERED_DAYS else ",".join(config.days) + " *-*-*"
    specs = [f"{day_spec} {clock}"]
    # Finland skips 03:00-03:59 on the last Sunday in March. A Sunday 03:xx
    # alarm runs at the corresponding first valid 04:xx time. Autumn repeated
    # 03:xx fires once at the first occurrence (EEST).
    if hour == "03" and "Sun" in config.days:
        specs.append(f"Sun *-03-25..31 04:{minute}:00 {TIME_ZONE}")
    return specs


def _is_nonexistent_local_time(dt_naive: datetime) -> bool:
    """Return True if wall clock dt_naive is skipped by Europe/Helsinki spring DST."""
    dt0 = dt_naive.replace(tzinfo=_HELSINKI, fold=0)
    roundtrip = dt0.astimezone(ZoneInfo("UTC")).astimezone(_HELSINKI)
    return (roundtrip.hour, roundtrip.minute) != (dt_naive.hour, dt_naive.minute)


def next_ring_datetime(config: AlarmConfig, now: datetime | None = None) -> datetime | None:
    """Compute the exact next Europe/Helsinki datetime this alarm will ring."""
    if not config.enabled or not config.days:
        return None
    ref = now.astimezone(_HELSINKI) if now is not None else datetime.now(_HELSINKI)
    hour, minute = (int(part) for part in config.time.split(":"))
    allowed_weekdays = {ORDERED_DAYS.index(day) for day in config.days}

    for offset in range(0, 9):
        day_date = (ref + timedelta(days=offset)).date()
        if day_date.weekday() not in allowed_weekdays:
            continue
        naive = datetime(day_date.year, day_date.month, day_date.day, hour, minute, 0)
        if _is_nonexistent_local_time(naive):
            # Spring-forward gap: shift 03:MM -> 04:MM to match calendar_specs.
            candidate = datetime(day_date.year, day_date.month, day_date.day, hour + 1, minute, 0, tzinfo=_HELSINKI, fold=0)
        else:
            # fold=0 selects the first occurrence during autumn fallback.
            candidate = naive.replace(tzinfo=_HELSINKI, fold=0)
        if candidate > ref:
            return candidate
    return None


def format_countdown(target: datetime | None, now: datetime | None = None) -> str:
    if target is None:
        return "Disarmed"
    ref = now.astimezone(_HELSINKI) if now is not None else datetime.now(_HELSINKI)
    delta_seconds = int((target - ref).total_seconds())
    if delta_seconds <= 0:
        return "Ringing now"
    total_minutes = (delta_seconds + 59) // 60
    days, rem_min = divmod(total_minutes, 1440)
    hours, minutes = divmod(rem_min, 60)
    parts: list[str] = []
    if days:
        parts.append(f"{days}d")
    if hours:
        parts.append(f"{hours}h")
    if minutes or not parts:
        parts.append(f"{minutes}m")
    return "in " + " ".join(parts)


def format_days_human(days: tuple[str, ...]) -> str:
    day_set = set(days)
    if day_set == set(ORDERED_DAYS):
        return "Every day"
    if day_set == WEEKDAYS:
        return "Weekdays"
    if day_set == WEEKENDS:
        return "Weekends"
    names = [DAY_LABELS.get(day, day) for day in days]
    if not names:
        return "No days selected"
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return f"{names[0]} and {names[1]}"
    return ", ".join(names[:-1]) + f", and {names[-1]}"


def format_duration(seconds: int) -> str:
    if seconds % 60 == 0:
        minutes = seconds // 60
        return f"{minutes} min"
    return f"{seconds} sec"
