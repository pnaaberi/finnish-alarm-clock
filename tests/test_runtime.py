"""Runtime, CLI, security, and offscreen Qt6 UI tests (ZERO live audio)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from finnish_alarm.core import AlarmConfig
from finnish_alarm.runtime import AlarmController, AlarmError, RuntimePaths, load_config, save_config
from finnish_alarm.runtime.audio import stop_test_process
from finnish_alarm.runtime.cli import main as cli_main
from finnish_alarm.runtime.storage import install_icons
from finnish_alarm.runtime.systemd import install_units


class RuntimeStorageAndSecurityTest(unittest.TestCase):
    def _make_paths(self, tmp: Path) -> RuntimePaths:
        return RuntimePaths(
            project_root=_ROOT,
            program=_ROOT / "finnish_alarm.py",
            tray_launcher=_ROOT / "finnish-alarm-tray",
            config_root=tmp / "config",
            data_root=tmp / "data",
            runtime_dir=tmp / "runtime",
        )

    def test_atomic_save_and_owner_only_mode(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            paths = self._make_paths(Path(td))
            cfg = AlarmConfig(enabled=True, time="07:15", days=("Mon", "Wed", "Fri"), duration_seconds=600)
            save_config(paths, cfg)
            mode = stat.S_IMODE(paths.config_file.stat().st_mode)
            self.assertEqual(mode, 0o600)
            loaded = load_config(paths)
            self.assertEqual(loaded, cfg)

    def test_refuses_to_overwrite_foreign_icon(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            paths = self._make_paths(Path(td))
            paths.user_icon_dir.mkdir(parents=True, exist_ok=True)
            foreign = paths.user_icon_dir / "finnish-alarm-clock.svg"
            foreign.write_text("<svg>foreign</svg>", encoding="utf-8")
            with self.assertRaises(AlarmError):
                install_icons(paths)

    def test_refuses_to_overwrite_foreign_unit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            paths = self._make_paths(Path(td))
            paths.user_unit_dir.mkdir(parents=True, exist_ok=True)
            paths.service_file.write_text("[Unit]\nDescription=User owned\n", encoding="utf-8")
            cfg = AlarmConfig(enabled=True, time="07:00", days=("Mon",), duration_seconds=300)
            with self.assertRaises(AlarmError):
                install_units(paths, cfg)

    def test_stop_test_process_rejects_reused_pid(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            paths = self._make_paths(Path(td))
            paths.runtime_dir.mkdir(parents=True, exist_ok=True)
            paths.test_process_file.write_text(json.dumps({"pid": os.getpid(), "start_ticks": "0"}), encoding="utf-8")
            self.assertFalse(stop_test_process(paths))
            self.assertFalse(paths.test_process_file.exists())

    def test_controller_mtime_cache_avoids_reread(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            paths = self._make_paths(Path(td))
            cfg = AlarmConfig(enabled=True, time="06:45", days=("Mon", "Tue"), duration_seconds=300)
            save_config(paths, cfg)
            ctrl = AlarmController(paths)
            first = ctrl.load()
            with patch("finnish_alarm.runtime.controller.load_config", side_effect=AssertionError("disk reread")):
                second = ctrl.load()
            self.assertEqual(first, second)

    def test_cli_status_perf_no_config(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            paths = self._make_paths(Path(td))
            code = cli_main(["status", "--perf"], paths=paths)
            self.assertEqual(code, 0)


class OffscreenUiTest(unittest.TestCase):
    def test_window_renders_and_validates_without_audio(self) -> None:
        from PyQt6.QtWidgets import QApplication
        from finnish_alarm.ui.tray import render_svg_icon
        from finnish_alarm.ui.window import AlarmWindow

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as td:
            paths = RuntimePaths(
                project_root=_ROOT,
                program=_ROOT / "finnish_alarm.py",
                tray_launcher=_ROOT / "finnish-alarm-tray",
                config_root=Path(td) / "config",
                data_root=Path(td) / "data",
                runtime_dir=Path(td) / "runtime",
            )
            ctrl = AlarmController(paths)
            win = AlarmWindow(ctrl)
            win.show()
            app.processEvents()

            # Negative case: clearing all days shows inline error banner without modal crash
            for btn in win.day_buttons.values():
                btn.setChecked(False)
            win._on_save()
            self.assertFalse(win.status_banner.isHidden())
            self.assertIn("Select at least one day", win.status_banner.text())

            # Fast SVG icon render works
            icon = render_svg_icon(_ROOT / "finnish-alarm-clock.svg")
            self.assertFalse(icon.isNull())
            win.close()


if __name__ == "__main__":
    unittest.main()
