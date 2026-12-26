"""In-process runtime controller: zero subprocess spawns from the UI."""

from __future__ import annotations

from dataclasses import replace

from finnish_alarm.core import AlarmConfig
from .audio import start_test_process, stop_all_sounds, test_alarm_active
from .storage import AlarmError, RuntimePaths, load_config, save_config
from .systemd import (
    disable_timer,
    run_cmd,
    save_and_install,
    scheduled_alarm_active,
    uninstall_units,
)


class AlarmController:
    """Single clean boundary between UI/CLI and runtime side effects."""

    def __init__(self, paths: RuntimePaths | None = None) -> None:
        self.paths = paths or RuntimePaths.default()
        self._cached_mtime_ns: int = -1
        self._cached_config: AlarmConfig | None = None

    def load(self, *, required: bool = False) -> AlarmConfig | None:
        """Load config with mtime cache (zero redundant disk parses when unchanged)."""
        path = self.paths.config_file
        try:
            mtime_ns = path.stat().st_mtime_ns
        except FileNotFoundError:
            self._cached_mtime_ns = -1
            self._cached_config = None
            if required:
                raise AlarmError("No alarm is set. Run: finnish-alarm set 07:00 weekdays")
            return None
        if mtime_ns == self._cached_mtime_ns and self._cached_config is not None:
            return self._cached_config
        config = load_config(self.paths, required=required)
        self._cached_mtime_ns = mtime_ns
        self._cached_config = config
        return config

    def invalidate_cache(self) -> None:
        self._cached_mtime_ns = -1
        self._cached_config = None

    def save_schedule(self, config: AlarmConfig) -> AlarmConfig:
        """Save config and install/enable or disable the systemd timer."""
        if config.enabled:
            save_and_install(self.paths, config)
        else:
            save_and_install(self.paths, replace(config, enabled=True))
            self.turn_off()
        self.invalidate_cache()
        return config

    def turn_on(self) -> AlarmConfig:
        config = self.load(required=True)
        assert config is not None
        updated = replace(config, enabled=True)
        save_and_install(self.paths, updated)
        self.invalidate_cache()
        return updated

    def turn_off(self) -> AlarmConfig:
        config = self.load(required=True)
        assert config is not None
        disable_timer(self.paths)
        updated = replace(config, enabled=False)
        try:
            save_config(self.paths, updated)
        except OSError as error:
            restored = run_cmd(["systemctl", "--user", "enable", "--now", "finnish-alarm.timer"], check=False, quiet=True)
            if restored.returncode:
                raise AlarmError("Could not save disabled settings and could not restore the timer.") from error
            raise AlarmError(f"Could not save disabled alarm settings: {error}") from error
        self.invalidate_cache()
        return updated

    def remove(self) -> None:
        disable_timer(self.paths)
        try:
            if self.paths.config_file.exists():
                self.paths.config_file.unlink()
        except OSError as error:
            restored = run_cmd(["systemctl", "--user", "enable", "--now", "finnish-alarm.timer"], check=False, quiet=True)
            if restored.returncode:
                raise AlarmError("Could not remove settings and could not restore the timer.") from error
            raise AlarmError(f"Could not remove alarm settings: {error}") from error
        self.invalidate_cache()

    def uninstall(self) -> None:
        uninstall_units(self.paths)

    def start_test(self, *, seconds: int = 4) -> None:
        start_test_process(self.paths, seconds=seconds)

    def stop_sound(self) -> bool:
        return stop_all_sounds(self.paths)

    def is_ringing(self, bus=None) -> tuple[bool, bool]:
        return scheduled_alarm_active(bus=bus), test_alarm_active(self.paths)
