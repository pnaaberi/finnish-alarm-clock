"""Pure systemd unit, desktop entry, and safe quoting generators."""

from __future__ import annotations

from pathlib import PurePath

from .schedule import AlarmConfig, AlarmValidationError, calendar_specs

MANAGED_MARKER = "# Managed by Finnish Alarm Clock; remove with finnish-alarm uninstall."
AUTOSTART_MARKER = MANAGED_MARKER
ICON_MARKER = f"<!-- {MANAGED_MARKER[2:]} -->"
ICON_FILES: tuple[str, ...] = ("finnish-alarm-clock.svg", "finnish-alarm-clock-ringing.svg")
_UNSUPPORTED_PATH_CHARS = frozenset("$`\\\n\r")


def validate_project_path(program_path: str | PurePath) -> str:
    """Reject project paths that Desktop Entry Exec cannot portably represent."""
    text = str(program_path)
    if any(char in _UNSUPPORTED_PATH_CHARS for char in text):
        raise AlarmValidationError(
            "The project path contains $, backticks, backslashes, or a newline. "
            "Move it to a simpler path before changing the alarm."
        )
    return text


def systemd_quote(value: str | PurePath) -> str:
    """Quote one systemd ExecStart argument, escaping literal percent signs."""
    escaped = str(value).replace("%", "%%").replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def desktop_quote(value: str | PurePath) -> str:
    """Quote one Desktop Entry Exec argument without invoking a shell."""
    escaped = str(value).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def service_unit(program_path: str | PurePath, config: AlarmConfig | None = None) -> str:
    duration = config.duration_seconds if config is not None else 300
    quoted = systemd_quote(program_path)
    return f"""{MANAGED_MARKER}
[Unit]
Description=Ring Finnish Alarm Clock
Wants=pipewire-pulse.service
After=pipewire-pulse.service

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 {quoted} ring --seconds {duration} --vibrate off
TimeoutStartSec=61min
KillMode=control-group
NoNewPrivileges=true
PrivateTmp=true
UMask=0077
"""


def timer_unit(config: AlarmConfig) -> str:
    calendars = "\n".join(f"OnCalendar={spec}" for spec in calendar_specs(config))
    return f"""{MANAGED_MARKER}
[Unit]
Description=Finnish Alarm Clock ({config.time} {','.join(config.days)})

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


def autostart_entry(tray_launcher_path: str | PurePath) -> str:
    quoted = desktop_quote(tray_launcher_path)
    return f"""{AUTOSTART_MARKER}
[Desktop Entry]
Type=Application
Name=Finnish Alarm Clock
Comment=Control the Finnish-time alarm from the system tray
Exec={quoted}
Icon=finnish-alarm-clock
Terminal=false
StartupNotify=false
X-GNOME-Autostart-enabled=true
OnlyShowIn=KDE;
"""
