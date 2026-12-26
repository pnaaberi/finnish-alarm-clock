"""Constructivist Dark Mode PyQt6 Alarm Instrument Window."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from finnish_alarm import TIME_ZONE
from finnish_alarm.core import (
    WEEKDAYS, AlarmConfig, format_countdown, format_days_human,
    next_ring_datetime, validate_editor_input,
)
from finnish_alarm.runtime import AlarmController, AlarmError
from .panels import AudioDurationPanel, CadencePanel, ChronoSlab, ZeroPaddedSpinBox
from .theme import build_qss
from .tokens import GEOMETRY, MOTION, SPACING

_HELSINKI = ZoneInfo(TIME_ZONE)


class AlarmWindow(QWidget):
    """Tactile Constructivist desktop alarm instrument with zero modal popups."""

    schedule_changed = pyqtSignal()

    def __init__(self, controller: AlarmController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._ringing = False
        self.setWindowTitle("Finnish Alarm Clock")
        self.setMinimumSize(840, 680)
        self.resize(880, 690)
        self.setStyleSheet(build_qss())

        self._build_layout()
        self._bind_shortcuts()
        self.load_from_controller()

        self._clock_timer = QTimer(self)
        self._clock_timer.timeout.connect(self._tick_clock)
        self._clock_timer.start(MOTION["dial_tick_ms"])
        self._tick_clock()

    def _build_layout(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.accent_bar = QFrame()
        self.accent_bar.setObjectName("AccentBar")
        self.accent_bar.setFixedWidth(GEOMETRY["accent_bar_w"])
        root.addWidget(self.accent_bar)

        self.chrono_slab = ChronoSlab(self)
        root.addWidget(self.chrono_slab)
        root.addWidget(self._build_control_deck(), stretch=1)

    def _build_control_deck(self) -> QWidget:
        deck = QWidget()
        layout = QVBoxLayout(deck)
        layout.setContentsMargins(SPACING["xl"], SPACING["xl"], SPACING["xl"], SPACING["xl"])
        layout.setSpacing(SPACING["md"])

        sec_time = QLabel("01 / ALARM TIME (24H FINLAND)")
        sec_time.setObjectName("SectionTitle")
        layout.addWidget(sec_time)

        time_row = QHBoxLayout()
        time_row.setSpacing(SPACING["sm"])
        self.hour_spin = ZeroPaddedSpinBox()
        self.hour_spin.setObjectName("TimeSpin")
        self.hour_spin.setRange(0, 23)
        self.hour_spin.setWrapping(True)
        self.hour_spin.setAccessibleName("Alarm hour")
        self.hour_spin.valueChanged.connect(self._update_preview)

        colon = QLabel(":")
        colon.setObjectName("TimeColon")

        self.minute_spin = ZeroPaddedSpinBox()
        self.minute_spin.setObjectName("TimeSpin")
        self.minute_spin.setRange(0, 59)
        self.minute_spin.setWrapping(True)
        self.minute_spin.setAccessibleName("Alarm minute")
        self.minute_spin.valueChanged.connect(self._update_preview)

        time_row.addWidget(self.hour_spin)
        time_row.addWidget(colon)
        time_row.addWidget(self.minute_spin)
        time_row.addSpacing(SPACING["md"])
        time_row.addLayout(self._build_time_presets())
        time_row.addStretch(1)
        layout.addLayout(time_row)

        self.arm_toggle = QPushButton()
        self.arm_toggle.setObjectName("ArmToggle")
        self.arm_toggle.setCheckable(True)
        self.arm_toggle.toggled.connect(self._sync_arm_label)
        layout.addWidget(self.arm_toggle)
        layout.addWidget(self._make_rule())

        self.cadence = CadencePanel(self)
        self.day_buttons = self.cadence.day_buttons
        self.cadence.changed.connect(self._update_preview)
        layout.addWidget(self.cadence)
        layout.addWidget(self._make_rule())

        self.audio_panel = AudioDurationPanel(self)
        self.duration_spin = self.audio_panel.duration_spin
        self.audio_panel.test_requested.connect(self._on_test_sound)
        self.audio_panel.stop_requested.connect(self._on_stop_sound)
        layout.addWidget(self.audio_panel)

        self.status_banner = QLabel("")
        self.status_banner.setObjectName("StatusBanner")
        self.status_banner.setWordWrap(True)
        self.status_banner.setIndent(10)
        self.status_banner.hide()
        layout.addWidget(self.status_banner)
        layout.addStretch(1)

        footer = QHBoxLayout()
        footer.setSpacing(SPACING["sm"])
        footer.addStretch(1)
        self.cancel_btn = QPushButton("Close")
        self.cancel_btn.clicked.connect(self.close)
        self.save_btn = QPushButton("SAVE ALARM")
        self.save_btn.setObjectName("PrimaryAction")
        self.save_btn.clicked.connect(self._on_save)
        footer.addWidget(self.cancel_btn)
        footer.addWidget(self.save_btn)
        layout.addLayout(footer)
        return deck

    def _build_time_presets(self) -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(SPACING["xs"])
        top = QHBoxLayout()
        top.setSpacing(SPACING["xs"])
        for label, hh, mm in (("06:00", 6, 0), ("07:00", 7, 0), ("08:00", 8, 0)):
            btn = QPushButton(label)
            btn.setObjectName("ChipButton")
            btn.clicked.connect(lambda _c=False, h=hh, m=mm: self._set_time(h, m))
            top.addWidget(btn)
        bot = QHBoxLayout()
        bot.setSpacing(SPACING["xs"])
        for label, delta in (("+5m", 5), ("+15m", 15), ("+30m", 30)):
            btn = QPushButton(label)
            btn.setObjectName("ChipButton")
            btn.clicked.connect(lambda _c=False, d=delta: self._nudge_minutes(d))
            bot.addWidget(btn)
        col.addLayout(top)
        col.addLayout(bot)
        return col

    @staticmethod
    def _make_rule() -> QFrame:
        line = QFrame()
        line.setObjectName("RuleLine")
        line.setFrameShape(QFrame.Shape.HLine)
        return line

    def _bind_shortcuts(self) -> None:
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, activated=self.close)
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self._on_save)
        QShortcut(QKeySequence("Ctrl+S"), self, activated=self._on_save)
        QShortcut(QKeySequence("Ctrl+T"), self, activated=self._on_test_sound)
        QShortcut(QKeySequence("Ctrl+."), self, activated=self._on_stop_sound)

    def load_from_controller(self) -> None:
        try:
            config = self.controller.load(required=False)
        except AlarmError as error:
            config = None
            self.set_banner(str(error), tone="danger")
        if config is None:
            self.hour_spin.setValue(7)
            self.minute_spin.setValue(0)
            self.cadence.set_days(set(WEEKDAYS))
            self.duration_spin.setValue(5)
            self.arm_toggle.setChecked(True)
        else:
            hh, mm = (int(part) for part in config.time.split(":"))
            self.hour_spin.setValue(hh)
            self.minute_spin.setValue(mm)
            self.cadence.set_days(set(config.days))
            self.duration_spin.setValue(max(1, min(60, round(config.duration_seconds / 60))))
            self.arm_toggle.setChecked(config.enabled)
        self._sync_arm_label(self.arm_toggle.isChecked())
        self._update_preview()

    def set_ringing(self, ringing: bool) -> None:
        self._ringing = ringing
        self._update_preview()
        if ringing:
            self.set_banner("ALARM RINGING - Press Silence now or Ctrl+.", tone="danger")

    def set_banner(self, text: str, *, tone: str = "ok") -> None:
        if not text:
            self.status_banner.hide()
            return
        self.status_banner.setText(text)
        self.status_banner.setProperty("tone", tone)
        self.status_banner.style().unpolish(self.status_banner)
        self.status_banner.style().polish(self.status_banner)
        self.status_banner.show()

    def _set_time(self, hour: int, minute: int) -> None:
        self.hour_spin.setValue(hour)
        self.minute_spin.setValue(minute)

    def _nudge_minutes(self, delta: int) -> None:
        total = (self.hour_spin.value() * 60 + self.minute_spin.value() + delta) % 1440
        self.hour_spin.setValue(total // 60)
        self.minute_spin.setValue(total % 60)

    def _sync_arm_label(self, armed: bool) -> None:
        self.arm_toggle.setText(
            "● ARMED  -  Alarm will ring on schedule" if armed else "○ DISARMED  -  Schedule kept, will not ring"
        )
        self.accent_bar.setProperty("armed", "true" if armed else "false")
        self.accent_bar.style().unpolish(self.accent_bar)
        self.accent_bar.style().polish(self.accent_bar)
        self._update_preview()

    def _tick_clock(self) -> None:
        now = datetime.now(_HELSINKI)
        self.chrono_slab.update_clock(now)
        self._update_preview(now=now)

    def _update_preview(self, *_args, now: datetime | None = None) -> None:
        ref = now or datetime.now(_HELSINKI)
        hh, mm = self.hour_spin.value(), self.minute_spin.value()
        armed = self.arm_toggle.isChecked()
        days = self.cadence.selected_days()
        if not days:
            countdown, summary = "Select at least one day", ""
        else:
            preview = AlarmConfig(
                enabled=armed,
                time=f"{hh:02d}:{mm:02d}",
                days=tuple(days),
                duration_seconds=self.duration_spin.value() * 60,
            )
            target = next_ring_datetime(preview, now=ref)
            if not armed or target is None:
                countdown = "Disarmed"
                summary = f"{preview.time} · {format_days_human(preview.days)}"
            else:
                countdown = f"Rings {format_countdown(target, now=ref)}"
                summary = f"{target.strftime('%a %H:%M %Z')} · {format_days_human(preview.days)}"
        self.chrono_slab.update_preview(
            now=ref, alarm_hour=hh, alarm_minute=mm, armed=armed,
            ringing=self._ringing, countdown_text=countdown, summary_text=summary,
        )

    def _on_save(self) -> None:
        validation = validate_editor_input(
            hour=self.hour_spin.value(),
            minute=self.minute_spin.value(),
            days=self.cadence.selected_days(),
            duration_seconds=self.duration_spin.value() * 60,
            enabled=self.arm_toggle.isChecked(),
        )
        if not validation.ok or validation.config is None:
            self.set_banner(validation.error, tone="danger")
            return
        try:
            self.controller.save_schedule(validation.config)
        except AlarmError as error:
            self.set_banner(str(error), tone="danger")
            return
        state_word = "armed" if validation.config.enabled else "saved (disarmed)"
        self.set_banner(f"Alarm {state_word}: {validation.config.time} {TIME_ZONE}.", tone="ok")
        self.schedule_changed.emit()

    def _on_test_sound(self) -> None:
        try:
            self.controller.start_test(seconds=4)
            self.set_banner("Test sound playing (4s). Press Silence now to stop.", tone="warn")
        except AlarmError as error:
            self.set_banner(str(error), tone="danger")

    def _on_stop_sound(self) -> None:
        try:
            self.controller.stop_sound()
            self._ringing = False
            self._update_preview()
            self.set_banner("Sound silenced.", tone="ok")
        except AlarmError as error:
            self.set_banner(str(error), tone="danger")
