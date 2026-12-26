"""XDG config, icon, and atomic file storage with foreign-file protection."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import stat

from finnish_alarm.core import (
    ICON_FILES,
    ICON_MARKER,
    MANAGED_MARKER,
    AlarmConfig,
    AlarmValidationError,
    normalize_config,
)

SOUND_FILE = Path("/usr/share/sounds/freedesktop/stereo/alarm-clock-elapsed.oga")


class AlarmError(RuntimeError):
    """Operational error surfaced cleanly to CLI and UI."""


@dataclass(frozen=True)
class RuntimePaths:
    project_root: Path
    program: Path
    tray_launcher: Path
    config_root: Path
    data_root: Path
    runtime_dir: Path

    @classmethod
    def default(cls, project_root: Path | None = None) -> RuntimePaths:
        root = (project_root or Path(__file__).resolve().parents[3]).resolve()
        config_root = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
        data_root = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
        runtime_dir = Path(os.environ.get("XDG_RUNTIME_DIR", f"/tmp/finnish-alarm-{os.getuid()}"))
        return cls(
            project_root=root,
            program=root / "finnish_alarm.py",
            tray_launcher=root / "finnish-alarm-tray",
            config_root=config_root,
            data_root=data_root,
            runtime_dir=runtime_dir,
        )

    @property
    def config_dir(self) -> Path:
        return self.config_root / "finnish-alarm-clock"

    @property
    def config_file(self) -> Path:
        return self.config_dir / "alarm.json"

    @property
    def test_process_file(self) -> Path:
        return self.runtime_dir / "finnish-alarm-clock-test.json"

    @property
    def user_unit_dir(self) -> Path:
        return self.config_root / "systemd" / "user"

    @property
    def service_file(self) -> Path:
        return self.user_unit_dir / "finnish-alarm.service"

    @property
    def timer_file(self) -> Path:
        return self.user_unit_dir / "finnish-alarm.timer"

    @property
    def autostart_file(self) -> Path:
        return self.config_root / "autostart" / "finnish-alarm-clock-tray.desktop"

    @property
    def user_icon_dir(self) -> Path:
        return self.data_root / "icons" / "hicolor" / "64x64" / "apps"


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


def ensure_runtime_dir(paths: RuntimePaths) -> None:
    """Keep fallback runtime state private before trusting it for process control."""
    try:
        paths.runtime_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
        details = paths.runtime_dir.stat()
        if not stat.S_ISDIR(details.st_mode) or details.st_uid != os.getuid():
            raise AlarmError(f"Unsafe runtime directory: {paths.runtime_dir}")
        paths.runtime_dir.chmod(0o700)
    except OSError as error:
        raise AlarmError(f"Could not prepare runtime directory {paths.runtime_dir}: {error}") from error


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


def install_icons(paths: RuntimePaths) -> None:
    for name in ICON_FILES:
        source = paths.project_root / name
        destination = paths.user_icon_dir / name
        if not source.is_file():
            raise AlarmError(f"Alarm icon is missing: {source}")
        if destination.exists() and not managed_icon(destination):
            raise AlarmError(f"Refusing to overwrite unrecognized icon: {destination}")
        atomic_write(destination, source.read_text(encoding="utf-8"), 0o644)


def load_config(paths: RuntimePaths, *, required: bool = True) -> AlarmConfig | None:
    if not paths.config_file.exists():
        if required:
            raise AlarmError("No alarm is set. Run: finnish-alarm set 07:00 weekdays")
        return None
    try:
        raw = json.loads(paths.config_file.read_text(encoding="utf-8"))
        return normalize_config(raw)
    except (OSError, ValueError, TypeError, AlarmValidationError, json.JSONDecodeError) as error:
        raise AlarmError(f"Invalid alarm settings in {paths.config_file}: {error}") from error


def save_config(paths: RuntimePaths, config: AlarmConfig) -> None:
    payload = json.dumps(config.to_dict(), indent=2, sort_keys=True) + "\n"
    atomic_write(paths.config_file, payload, 0o600)
