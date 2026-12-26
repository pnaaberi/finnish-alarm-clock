"""Pure state transitions for tray indicator and editor validation."""

from __future__ import annotations

from dataclasses import dataclass

from .schedule import ORDERED_DAYS, AlarmConfig, AlarmValidationError, validate_duration, validate_time


@dataclass(frozen=True)
class IndicatorState:
    ringing: bool = False
    blink_phase: bool = False
    icon_name: str = "finnish-alarm-clock"
    sni_status: str = "Active"


@dataclass(frozen=True)
class EditorValidation:
    ok: bool
    config: AlarmConfig | None = None
    error: str = ""


def transition_indicator(
    current: IndicatorState,
    *,
    scheduled_active: bool,
    test_active: bool,
    toggle_blink: bool = False,
) -> IndicatorState:
    """Compute next tray indicator state without side effects."""
    ringing = bool(scheduled_active or test_active)
    if not ringing:
        return IndicatorState(
            ringing=False,
            blink_phase=False,
            icon_name="finnish-alarm-clock",
            sni_status="Active",
        )
    if not current.ringing:
        blink = True
    else:
        blink = (not current.blink_phase) if toggle_blink else current.blink_phase
    return IndicatorState(
        ringing=True,
        blink_phase=blink,
        icon_name="finnish-alarm-clock-ringing" if blink else "finnish-alarm-clock",
        sni_status="NeedsAttention",
    )


def validate_editor_input(
    *,
    hour: int,
    minute: int,
    days: list[str] | tuple[str, ...] | set[str],
    duration_seconds: int,
    enabled: bool,
) -> EditorValidation:
    """Validate editor form values into an AlarmConfig or actionable error."""
    if not (isinstance(hour, int) and not isinstance(hour, bool) and 0 <= hour <= 23):
        return EditorValidation(ok=False, error="Hour must be between 00 and 23.")
    if not (isinstance(minute, int) and not isinstance(minute, bool) and 0 <= minute <= 59):
        return EditorValidation(ok=False, error="Minute must be between 00 and 59.")
    ordered = tuple(day for day in ORDERED_DAYS if day in days)
    if not ordered:
        return EditorValidation(ok=False, error="Select at least one day for the alarm.")
    try:
        time_str = validate_time(f"{hour:02d}:{minute:02d}")
        secs = validate_duration(duration_seconds)
    except AlarmValidationError as error:
        return EditorValidation(ok=False, error=str(error))
    return EditorValidation(
        ok=True,
        config=AlarmConfig(
            enabled=bool(enabled),
            time=time_str,
            days=ordered,
            duration_seconds=secs,
        ),
    )
