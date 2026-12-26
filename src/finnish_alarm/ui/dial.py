"""Custom QPainter Constructivist radial chronometer dial for Helsinki time."""

from __future__ import annotations

from datetime import datetime
import math
from zoneinfo import ZoneInfo

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QWidget

from finnish_alarm import TIME_ZONE
from .tokens import ROLES

_HELSINKI = ZoneInfo(TIME_ZONE)


class ConstructivistDial(QWidget):
    """Minimal geometric chronometer inspired by Rodchenko & Braun dark instruments."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(188, 188)
        self.setMaximumSize(216, 216)
        self._now: datetime = datetime.now(_HELSINKI)
        self._alarm_hour: int = 7
        self._alarm_minute: int = 0
        self._armed: bool = True
        self._ringing: bool = False

    def set_state(
        self,
        *,
        now: datetime | None = None,
        alarm_hour: int | None = None,
        alarm_minute: int | None = None,
        armed: bool | None = None,
        ringing: bool | None = None,
    ) -> None:
        if now is not None:
            self._now = now
        if alarm_hour is not None:
            self._alarm_hour = alarm_hour
        if alarm_minute is not None:
            self._alarm_minute = alarm_minute
        if armed is not None:
            self._armed = armed
        if ringing is not None:
            self._ringing = ringing
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        side = min(self.width(), self.height())
        cx = self.width() / 2.0
        cy = self.height() / 2.0
        radius = side * 0.45

        # Matte dark dial face + crisp outer architectural ring
        painter.setBrush(QColor(ROLES["dial_face"]))
        ring_color = QColor(ROLES["action_bg"] if self._ringing else ROLES["dial_ring"])
        painter.setPen(QPen(ring_color, 2.0))
        painter.drawEllipse(QPointF(cx, cy), radius, radius)

        # Geometric cross-hair registration lines (Constructivist grid)
        painter.setPen(QPen(QColor(ROLES["border_subtle"]), 1.0))
        painter.drawLine(QPointF(cx - radius * 0.65, cy), QPointF(cx + radius * 0.65, cy))
        painter.drawLine(QPointF(cx, cy - radius * 0.65), QPointF(cx, cy + radius * 0.65))

        # 60 ticks: bold architectural bars at 12/3/6/9, medium at hours, hairline at minutes
        for idx in range(60):
            angle = math.radians(idx * 6.0 - 90.0)
            cos_a, sin_a = math.cos(angle), math.sin(angle)
            if idx % 15 == 0:
                inner, width, color = radius * 0.77, 3.0, ROLES["dial_tick_major"]
            elif idx % 5 == 0:
                inner, width, color = radius * 0.83, 1.8, ROLES["dial_tick_major"]
            else:
                inner, width, color = radius * 0.90, 1.0, ROLES["dial_tick_minor"]
            outer = radius * 0.95
            painter.setPen(QPen(QColor(color), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            painter.drawLine(
                QPointF(cx + inner * cos_a, cy + inner * sin_a),
                QPointF(cx + outer * cos_a, cy + outer * sin_a),
            )

        # Alarm target marker wedge on outer rim (when armed)
        if self._armed:
            alarm_deg = ((self._alarm_hour % 12) + self._alarm_minute / 60.0) * 30.0
            arc_rect = QRectF(cx - radius * 0.99, cy - radius * 0.99, radius * 1.98, radius * 1.98)
            qt_start = int((90.0 - alarm_deg - 4.0) * 16)
            painter.setPen(QPen(QColor(ROLES["dial_target_arc"]), 4.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            painter.drawArc(arc_rect, qt_start, int(8.0 * 16))

        # Hour, minute, and Constructivist vermilion second hands
        hour_angle = math.radians(((self._now.hour % 12) + self._now.minute / 60.0) * 30.0 - 90.0)
        min_angle = math.radians((self._now.minute + self._now.second / 60.0) * 6.0 - 90.0)
        sec_angle = math.radians(self._now.second * 6.0 - 90.0)

        painter.setPen(QPen(QColor(ROLES["dial_hand_main"]), 4.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
        painter.drawLine(
            QPointF(cx, cy),
            QPointF(cx + radius * 0.50 * math.cos(hour_angle), cy + radius * 0.50 * math.sin(hour_angle)),
        )

        painter.setPen(QPen(QColor(ROLES["dial_hand_main"]), 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
        painter.drawLine(
            QPointF(cx, cy),
            QPointF(cx + radius * 0.72 * math.cos(min_angle), cy + radius * 0.72 * math.sin(min_angle)),
        )

        # Second hand + tail counterweight
        painter.setPen(QPen(QColor(ROLES["dial_hand_second"]), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
        painter.drawLine(
            QPointF(cx - radius * 0.18 * math.cos(sec_angle), cy - radius * 0.18 * math.sin(sec_angle)),
            QPointF(cx + radius * 0.80 * math.cos(sec_angle), cy + radius * 0.80 * math.sin(sec_angle)),
        )

        # Center vermilion Constructivist pivot dot
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(ROLES["dial_hand_second"]))
        painter.drawEllipse(QPointF(cx, cy), 4.2, 4.2)
        painter.end()
