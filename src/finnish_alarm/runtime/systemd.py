"""Systemd user-unit management, transactional rollback, and D-Bus query."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess

from finnish_alarm.core import (
    ICON_FILES,
    AlarmConfig,
    AlarmValidationError,
    autostart_entry,
    service_unit,
    timer_unit,
    validate_project_path,
)
from .storage import (
    SOUND_FILE,
    AlarmError,
    RuntimePaths,
    atomic_write,
    install_icons,
    managed_file,
    managed_icon,
    restore_file,
    save_config,
    saved_file,
)


def run_cmd(command: list[str], *, check: bool = True, quiet: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        check=check,
        text=True,
        stdout=subprocess.DEVNULL if quiet else None,
        stderr=subprocess.DEVNULL if quiet else None,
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
    values: dict[str, str] = {}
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


def require_manager_unit_path(paths: RuntimePaths) -> None:
    """Avoid saving a schedule the live user manager can never load."""
    manager_dir = user_manager_config_root() / "systemd" / "user"
    if paths.user_unit_dir.resolve() != manager_dir.resolve():
        raise AlarmError(
            "This shell's HOME/XDG_CONFIG_HOME differs from the running user systemd manager. "
            "Run finnish-alarm from the desktop session's normal environment."
        )


def install_units(paths: RuntimePaths, config: AlarmConfig) -> None:
    require_commands("systemctl", "systemd-analyze", "python3")
    try:
        validate_project_path(paths.program)
    except AlarmValidationError as error:
        raise AlarmError(str(error)) from error
    if not SOUND_FILE.is_file():
        raise AlarmError(f"Alarm sound is missing: {SOUND_FILE}")
    for path in (paths.service_file, paths.timer_file, paths.autostart_file):
        if path.exists() and not managed_file(path):
            raise AlarmError(f"Refusing to overwrite unrecognized integration file: {path}")
    install_icons(paths)
    atomic_write(paths.service_file, service_unit(paths.program, config), 0o600)
    atomic_write(paths.timer_file, timer_unit(config), 0o600)
    result = subprocess.run(
        ["systemd-analyze", "verify", "--user", str(paths.service_file), str(paths.timer_file)],
        text=True,
        capture_output=True,
    )
    if result.returncode:
        raise AlarmError("Generated systemd units failed validation:\n" + result.stderr.strip())
    run_cmd(["systemctl", "--user", "daemon-reload"])
    run_cmd(["systemctl", "--user", "enable", "--now", "finnish-alarm.timer"])
    atomic_write(paths.autostart_file, autostart_entry(paths.tray_launcher), 0o600)


def save_and_install(paths: RuntimePaths, config: AlarmConfig) -> None:
    """Keep saved settings aligned with the timer when installation fails."""
    require_manager_unit_path(paths)
    try:
        validate_project_path(paths.program)
    except AlarmValidationError as error:
        raise AlarmError(str(error)) from error
    tracked = (paths.config_file, paths.service_file, paths.timer_file, paths.autostart_file)
    previous = {path: saved_file(path) for path in tracked}
    timer_was_enabled = (
        run_cmd(["systemctl", "--user", "is-enabled", "finnish-alarm.timer"], check=False, quiet=True).returncode == 0
    )
    save_config(paths, config)
    try:
        install_units(paths, config)
    except Exception:
        rollback_errors: list[str] = []
        try:
            for path in tracked:
                restore_file(path, previous[path])
            if run_cmd(["systemctl", "--user", "daemon-reload"], check=False, quiet=True).returncode:
                rollback_errors.append("reload")
            action = "enable" if timer_was_enabled else "disable"
            if run_cmd(["systemctl", "--user", action, "--now", "finnish-alarm.timer"], check=False, quiet=True).returncode:
                rollback_errors.append("timer state")
        except OSError:
            rollback_errors.append("files")
        if rollback_errors:
            raise AlarmError("Alarm installation failed and rollback was incomplete: " + ", ".join(rollback_errors))
        raise


def disable_timer(paths: RuntimePaths) -> None:
    require_manager_unit_path(paths)
    disabled = run_cmd(["systemctl", "--user", "disable", "--now", "finnish-alarm.timer"], check=False, quiet=True)
    if disabled.returncode:
        raise AlarmError("Could not disable the alarm timer; settings were not changed.")
    run_cmd(["systemctl", "--user", "reset-failed", "finnish-alarm.timer"], check=False, quiet=True)


def uninstall_units(paths: RuntimePaths) -> None:
    require_manager_unit_path(paths)
    for path in (paths.service_file, paths.timer_file, paths.autostart_file):
        if path.exists() and not managed_file(path):
            raise AlarmError(f"Refusing to remove unrecognized integration file: {path}")
    disable_timer(paths)
    for path in (paths.service_file, paths.timer_file):
        if path.exists():
            path.unlink()
    if paths.autostart_file.exists() and managed_file(paths.autostart_file):
        paths.autostart_file.unlink()
    for name in ICON_FILES:
        icon_path = paths.user_icon_dir / name
        if icon_path.exists() and managed_icon(icon_path):
            icon_path.unlink()
    run_cmd(["systemctl", "--user", "daemon-reload"], check=False, quiet=True)


def query_service_active_dbus(bus=None) -> bool | None:
    """Zero-spawn D-Bus query for finnish-alarm.service ActiveState (<0.5ms)."""
    try:
        import dbus  # type: ignore

        session = bus or dbus.SessionBus()
        manager = session.get_object("org.freedesktop.systemd1", "/org/freedesktop/systemd1")
        unit_path = manager.GetUnit("finnish-alarm.service", dbus_interface="org.freedesktop.systemd1.Manager")
        unit = session.get_object("org.freedesktop.systemd1", unit_path)
        state = str(unit.Get("org.freedesktop.systemd1.Unit", "ActiveState", dbus_interface="org.freedesktop.DBus.Properties"))
        return state in {"active", "activating"}
    except Exception:
        return None


def scheduled_alarm_active(bus=None) -> bool:
    """Fast D-Bus check first; falls back to systemctl only if D-Bus unavailable."""
    dbus_result = query_service_active_dbus(bus=bus)
    if dbus_result is not None:
        return dbus_result
    try:
        return run_cmd(
            ["systemctl", "--user", "is-active", "--quiet", "finnish-alarm.service"],
            check=False,
            quiet=True,
        ).returncode == 0
    except OSError:
        return False
