"""Reusable Constructivist UI panels: Chronometer slab, cadence, and duration."""

from __future__ import annotations

from datetime import datetime

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSpinBox, QVBoxLayout, QWidget

from finnish_alarm.core import ORDERED_DAYS, WEEKDAYS, WEEKENDS
from .dial import ConstructivistDial
from .tokens import SPACING


class ZeroPaddedSpinBox(QSpinBox):
    """Two-digit tabular spinbox for 24-hour alarm entry."""

    def textFromValue(self, value: int) -> str:  # noqa: N802
        return f"{value:02d}"


class ChronoSlab(QFrame):
    """Left architectural slab: Helsinki live dial, tabular clock, next-ring card."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("LeftSlab")
        self.setFixedWidth(268)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING["xl"], SPACING["xl"], SPACING["xl"], SPACING["xl"])
        layout.setSpacing(SPACING["md"])

        title = QLabel("HELSINKI")
        title.setObjectName("BrandTitle")
        self.zone_badge = QLabel("EUROPE/HELSINKI")
        self.zone_badge.setObjectName("ZoneBadge")
        layout.addWidget(title)
        layout.addWidget(self.zone_badge)

        self.dial = ConstructivistDial()
        layout.addWidget(self.dial, alignment=Qt.AlignmentFlag.AlignCenter)

        self.chrono_time = QLabel("00:00:00")
        self.chrono_time.setObjectName("ChronoTime")
        self.chrono_time.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.chrono_date = QLabel("")
        self.chrono_date.setObjectName("ChronoDate")
        self.chrono_date.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.chrono_time)
        layout.addWidget(self.chrono_date)
        layout.addStretch(1)

        card = QFrame()
        card.setObjectName("StatusCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(SPACING["md"], SPACING["md"], SPACING["md"], SPACING["md"])
        card_layout.setSpacing(SPACING["xs"])
        heading = QLabel("NEXT RING")
        heading.setObjectName("SectionTitle")
        self.countdown_label = QLabel("Disarmed")
        self.countdown_label.setObjectName("CountdownLabel")
        self.countdown_label.setWordWrap(True)
        self.summary_label = QLabel("")
        self.summary_label.setObjectName("ChronoDate")
        self.summary_label.setWordWrap(True)
        card_layout.addWidget(heading)
        card_layout.addWidget(self.countdown_label)
        card_layout.addWidget(self.summary_label)
        layout.addWidget(card)

    def update_clock(self, now: datetime) -> None:
        self.chrono_time.setText(now.strftime("%H:%M:%S"))
        self.chrono_date.setText(now.strftime("%a %d %b %Y · %Z"))
        self.zone_badge.setText(f"EUROPE/HELSINKI · {now.strftime('%Z')}")

    def update_preview(
        self,
        *,
        now: datetime,
        alarm_hour: int,
        alarm_minute: int,
        armed: bool,
        ringing: bool,
        countdown_text: str,
        summary_text: str,
    ) -> None:
        self.dial.set_state(
            now=now,
            alarm_hour=alarm_hour,
            alarm_minute=alarm_minute,
            armed=armed,
            ringing=ringing,
        )
        self.countdown_label.setText(countdown_text)
        self.summary_label.setText(summary_text)


class CadencePanel(QWidget):
    """Cadence presets + 7 geometric Constructivist day toggles."""

    changed = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACING["sm"])

        sec_days = QLabel("02 / CADENCE")
        sec_days.setObjectName("SectionTitle")
        layout.addWidget(sec_days)

        cadence_row = QHBoxLayout()
        cadence_row.setSpacing(SPACING["xs"])
        for label, day_set in (
            ("EVERY DAY", set(ORDERED_DAYS)),
            ("WEEKDAYS", set(WEEKDAYS)),
            ("WEEKENDS", set(WEEKENDS)),
        ):
            btn = QPushButton(label)
            btn.setObjectName("ChipButton")
            btn.clicked.connect(lambda _c=False, ds=day_set: self.set_days(ds))
            cadence_row.addWidget(btn)
        cadence_row.addStretch(1)
        layout.addLayout(cadence_row)

        days_row = QHBoxLayout()
        days_row.setSpacing(SPACING["xs"])
        self.day_buttons: dict[str, QPushButton] = {}
        for day in ORDERED_DAYS:
            btn = QPushButton(day.upper())
            btn.setObjectName("DayButton")
            btn.setCheckable(True)
            btn.toggled.connect(self._on_toggle)
            self.day_buttons[day] = btn
            days_row.addWidget(btn)
        layout.addLayout(days_row)

    def _on_toggle(self, _checked: bool) -> None:
        self.changed.emit()

    def set_days(self, day_set: set[str]) -> None:
        for day, btn in self.day_buttons.items():
            btn.setChecked(day in day_set)
        self.changed.emit()

    def selected_days(self) -> list[str]:
        return [day for day in ORDERED_DAYS if self.day_buttons[day].isChecked()]


class AudioDurationPanel(QWidget):
    """Duration stepper, quick minute chips, and test/silence audio controls."""

    test_requested = pyqtSignal()
    stop_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACING["sm"])

        heading = QLabel("03 / RING DURATION & AUDIO")
        heading.setObjectName("SectionTitle")
        layout.addWidget(heading)

        dur_row = QHBoxLayout()
        dur_row.setSpacing(SPACING["xs"])
        self.duration_spin = QSpinBox()
        self.duration_spin.setObjectName("DurationSpin")
        self.duration_spin.setRange(1, 60)
        self.duration_spin.setSuffix(" min")
        self.duration_spin.setAccessibleName("Ring duration in minutes")
        dur_row.addWidget(self.duration_spin)
        for mins in (1, 5, 10, 15):
            btn = QPushButton(f"{mins}m")
            btn.setObjectName("ChipButton")
            btn.clicked.connect(lambda _c=False, m=mins: self.duration_spin.setValue(m))
            dur_row.addWidget(btn)
        dur_row.addStretch(1)
        layout.addLayout(dur_row)

        audio_row = QHBoxLayout()
        audio_row.setSpacing(SPACING["sm"])
        self.test_btn = QPushButton("Test sound (4s)")
        self.test_btn.clicked.connect(self.test_requested.emit)
        self.stop_btn = QPushButton("Silence now")
        self.stop_btn.setObjectName("DangerAction")
        self.stop_btn.clicked.connect(self.stop_requested.emit)
        audio_row.addWidget(self.test_btn)
        audio_row.addWidget(self.stop_btn)
        audio_row.addStretch(1)
        layout.addLayout(audio_row)
