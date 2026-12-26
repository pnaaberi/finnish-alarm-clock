"""Event-driven PyQt6 KDE tray app: zero idle subprocess polling."""

from __future__ import annotations

from pathlib import Path
import signal
import sys

from PyQt6.QtCore import QByteArray, QFileSystemWatcher, QObject, QTimer, pyqtSlot
from PyQt6.QtDBus import QDBusConnection, QDBusMessage
from PyQt6.QtGui import QAction, QIcon, QImage, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from finnish_alarm import APP_NAME, TIME_ZONE
from finnish_alarm.core import (
    IndicatorState,
    format_countdown,
    format_days_human,
    format_duration,
    next_ring_datetime,
    transition_indicator,
)
from finnish_alarm.runtime import AlarmController, AlarmError
from .theme import build_qss
from .tokens import MOTION
from .window import AlarmWindow

APP_BUS = "io.github.finnishalarmclock.Tray"
NORMAL_ICON_NAME = "finnish-alarm-clock"
RINGING_ICON_NAME = "finnish-alarm-clock-ringing"


def render_svg_icon(svg_path: Path, size: int = 64) -> QIcon:
    """Fast native C++ QSvgRenderer -> QIcon (replaces Python pixel loop)."""
    if not svg_path.is_file():
        return QIcon.fromTheme("kalarm")
    renderer = QSvgRenderer(QByteArray(svg_path.read_bytes()))
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    painter = QPainter(image)
    renderer.render(painter)
    painter.end()
    return QIcon(QPixmap.fromImage(image))


class TrayController(QObject):
    """KDE Plasma tray controller with D-Bus + inotify event-driven state."""

    def __init__(self, controller: AlarmController, app: QApplication) -> None:
        super().__init__()
        self.controller = controller
        self.app = app
        self.state = IndicatorState()
        self._window: AlarmWindow | None = None
        self._shutting_down = False

        root = controller.paths.project_root
        self._icon_normal = render_svg_icon(root / f"{NORMAL_ICON_NAME}.svg")
        self._icon_ringing = render_svg_icon(root / f"{RINGING_ICON_NAME}.svg")

        self.tray = QSystemTrayIcon(self._icon_normal, self)
        self.menu = QMenu()
        self.menu.setStyleSheet(build_qss())
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self._on_tray_activated)

        # Blink timer ONLY runs while ringing (0 idle wakeups when quiet).
        self._blink_timer = QTimer(self)
        self._blink_timer.setInterval(MOTION["blink_ms"])
        self._blink_timer.timeout.connect(self._on_blink_tick)

        self._setup_watchers()
        self.refresh_menu()
        self.sync_ringing_state()
        self.tray.show()

    def _setup_watchers(self) -> None:
        # 1. Watch systemd user bus for finnish-alarm.service state changes.
        bus = QDBusConnection.sessionBus()
        if bus.isConnected():
            bus.connect(
                "org.freedesktop.systemd1",
                "/org/freedesktop/systemd1",
                "org.freedesktop.systemd1.Manager",
                "JobRemoved",
                self._on_systemd_event,
            )
            bus.connect(
                "org.freedesktop.systemd1",
                "",
                "org.freedesktop.DBus.Properties",
                "PropertiesChanged",
                self._on_systemd_event,
            )

        # 2. Watch config + runtime directory via kernel inotify (zero polling).
        self._watcher = QFileSystemWatcher(self)
        for directory in (self.controller.paths.config_dir, self.controller.paths.runtime_dir):
            if directory.is_dir():
                self._watcher.addPath(str(directory))
        self._watcher.directoryChanged.connect(self._on_fs_changed)
        self._watcher.fileChanged.connect(self._on_fs_changed)

    @pyqtSlot(QDBusMessage)
    def _on_systemd_event(self, _message: QDBusMessage) -> None:
        self.sync_ringing_state()

    def _on_fs_changed(self, _path: str) -> None:
        self.controller.invalidate_cache()
        self.refresh_menu()
        self.sync_ringing_state()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
            QSystemTrayIcon.ActivationReason.MiddleClick,
        ):
            self.open_window()

    def open_window(self) -> AlarmWindow:
        if self._window is None:
            self._window = AlarmWindow(self.controller)
            self._window.setWindowIcon(self._icon_normal)
            self._window.schedule_changed.connect(self.refresh_menu)
        else:
            self._window.load_from_controller()
        self._window.set_ringing(self.state.ringing)
        self._window.show()
        self._window.raise_()
        self._window.activateWindow()
        return self._window

    def sync_ringing_state(self) -> None:
        scheduled, test_active = self.controller.is_ringing()
        next_state = transition_indicator(
            self.state,
            scheduled_active=scheduled,
            test_active=test_active,
            toggle_blink=False,
        )
        self._apply_indicator(next_state)

    def _on_blink_tick(self) -> None:
        scheduled, test_active = self.controller.is_ringing()
        next_state = transition_indicator(
            self.state,
            scheduled_active=scheduled,
            test_active=test_active,
            toggle_blink=True,
        )
        self._apply_indicator(next_state)

    def _apply_indicator(self, next_state: IndicatorState) -> None:
        self.state = next_state
        self.tray.setIcon(self._icon_ringing if next_state.blink_phase else self._icon_normal)
        if next_state.ringing and not self._blink_timer.isActive():
            self._blink_timer.start()
        elif not next_state.ringing and self._blink_timer.isActive():
            self._blink_timer.stop()
        if self._window is not None:
            self._window.set_ringing(next_state.ringing)

    def refresh_menu(self) -> None:
        self.menu.clear()
        try:
            config = self.controller.load(required=False)
        except AlarmError:
            config = None

        if config is None:
            head_text = "No alarm configured"
            sub_text = "Open Alarm Clock to schedule"
            tooltip = f"{APP_NAME}\nNo alarm configured ({TIME_ZONE})"
        else:
            state_str = "ARMED" if config.enabled else "DISARMED"
            days_str = format_days_human(config.days)
            dur_str = format_duration(config.duration_seconds)
            countdown = format_countdown(next_ring_datetime(config))
            head_text = f"{state_str} · {config.time} ({countdown})"
            sub_text = f"{days_str} · Rings {dur_str}"
            tooltip = f"{APP_NAME}\n{head_text}\n{sub_text}\n{TIME_ZONE}"

        self.tray.setToolTip(tooltip)

        header = QAction(head_text, self.menu)
        header.setEnabled(False)
        detail = QAction(sub_text, self.menu)
        detail.setEnabled(False)
        self.menu.addAction(header)
        self.menu.addAction(detail)
        self.menu.addSeparator()

        open_act = QAction("Open Alarm Clock…", self.menu)
        open_act.triggered.connect(self.open_window)
        self.menu.addAction(open_act)

        if config is not None:
            toggle_label = "Disarm alarm" if config.enabled else "Arm alarm"
            toggle_act = QAction(toggle_label, self.menu)
            toggle_act.triggered.connect(self._toggle_alarm)
            self.menu.addAction(toggle_act)

        self.menu.addSeparator()
        test_act = QAction("Test sound (4s)", self.menu)
        test_act.triggered.connect(self._test_sound)
        stop_act = QAction("Silence now", self.menu)
        stop_act.triggered.connect(self._stop_sound)
        self.menu.addAction(test_act)
        self.menu.addAction(stop_act)
        self.menu.addSeparator()

        quit_act = QAction("Close tray (alarm stays armed)", self.menu)
        quit_act.triggered.connect(self.quit)
        self.menu.addAction(quit_act)

    def _toggle_alarm(self) -> None:
        try:
            config = self.controller.load(required=False)
            if config is not None:
                if config.enabled:
                    self.controller.turn_off()
                else:
                    self.controller.turn_on()
        except AlarmError as error:
            self.open_window().set_banner(str(error), tone="danger")
        self.refresh_menu()

    def _test_sound(self) -> None:
        try:
            self.controller.start_test(seconds=4)
            self.sync_ringing_state()
        except AlarmError as error:
            self.open_window().set_banner(str(error), tone="danger")

    def _stop_sound(self) -> None:
        self.controller.stop_sound()
        self.sync_ringing_state()

    def shutdown(self) -> None:
        if self._shutting_down:
            return
        self._shutting_down = True
        self._blink_timer.stop()
        scheduled, test_active = self.controller.is_ringing()
        if self.state.ringing or scheduled or test_active:
            self.controller.stop_sound()

    def quit(self) -> None:
        self.shutdown()
        self.tray.hide()
        self.app.quit()


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    app = QApplication(["finnish-alarm-clock", *args])
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)

    bus = QDBusConnection.sessionBus()
    if bus.isConnected() and not bus.registerService(APP_BUS):
        return 0

    controller = AlarmController()
    tray = TrayController(controller, app)
    if "--show" in args:
        tray.open_window()

    signal.signal(signal.SIGINT, lambda *_: tray.quit())
    signal.signal(signal.SIGTERM, lambda *_: tray.quit())
    try:
        return app.exec()
    finally:
        tray.shutdown()
