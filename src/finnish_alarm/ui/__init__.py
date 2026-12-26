"""UI layer: Constructivist dark-mode Qt6 instrument and event-driven KDE tray."""

from .theme import build_qss
from .tokens import PALETTE, ROLES, SPACING, TYPE_SCALE, contrast_ratio

__all__ = ["PALETTE", "ROLES", "SPACING", "TYPE_SCALE", "build_qss", "contrast_ratio"]
