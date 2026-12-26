"""QSS stylesheet builder strictly derived from canonical semantic tokens."""

from __future__ import annotations

from .tokens import FONT_FAMILY, GEOMETRY, ROLES, TYPE_SCALE


def build_qss() -> str:
    """Generate the complete PyQt6 stylesheet strictly from semantic roles."""
    r = ROLES
    t = TYPE_SCALE
    g = GEOMETRY
    return f"""
QWidget {{
    background-color: {r['canvas']};
    color: {r['text']};
    font-family: {FONT_FAMILY};
    font-size: {t['body']}px;
}}
QFrame#LeftSlab {{
    background-color: {r['surface']};
    border-right: {g['border_hairline']}px solid {r['border_subtle']};
}}
QFrame#AccentBar[armed="true"] {{ background-color: {r['accent_bar_armed']}; }}
QFrame#AccentBar[armed="false"] {{ background-color: {r['accent_bar_disarmed']}; }}
QFrame#RuleLine {{
    border: none;
    background-color: {r['border_subtle']};
    min-height: {g['border_hairline']}px;
    max-height: {g['border_hairline']}px;
}}
QFrame#StatusCard {{
    background-color: {r['surface_raised']};
    border: {g['border_hairline']}px solid {r['border_subtle']};
    border-radius: {g['radius_sharp']}px;
}}
QLabel {{ background-color: transparent; }}
QLabel#BrandTitle {{
    font-size: {t['title']}px;
    font-weight: 700;
    letter-spacing: 2px;
    color: {r['text']};
}}
QLabel#ZoneBadge {{
    font-size: {t['meta']}px;
    font-weight: 600;
    letter-spacing: 1px;
    color: {r['text_muted']};
}}
QLabel#ChronoTime {{
    font-size: {t['chrono']}px;
    font-weight: 700;
    color: {r['text']};
}}
QLabel#ChronoDate {{
    font-size: {t['meta']}px;
    color: {r['text_secondary']};
}}
QLabel#CountdownLabel {{
    font-size: {t['body']}px;
    font-weight: 600;
    color: {r['dial_target_arc']};
}}
QLabel#SectionTitle {{
    font-size: {t['section']}px;
    font-weight: 700;
    letter-spacing: 2px;
    color: {r['text_muted']};
}}
QLabel#TimeColon {{
    font-size: {t['display']}px;
    font-weight: 700;
    color: {r['text_secondary']};
}}
QLabel#StatusBanner[tone="ok"] {{
    background-color: {r['feedback_ok_bg']};
    color: {r['feedback_ok_fg']};
    border: {g['border_hairline']}px solid {r['feedback_ok_fg']};
    padding: 8px 12px;
    font-weight: 600;
}}
QLabel#StatusBanner[tone="warn"] {{
    background-color: {r['feedback_warn_bg']};
    color: {r['feedback_warn_fg']};
    border: {g['border_hairline']}px solid {r['feedback_warn_fg']};
    padding: 8px 12px;
    font-weight: 600;
}}
QLabel#StatusBanner[tone="danger"] {{
    background-color: {r['feedback_danger_bg']};
    color: {r['feedback_danger_fg']};
    border: {g['border_hairline']}px solid {r['feedback_danger_fg']};
    padding: 8px 12px;
    font-weight: 600;
}}
QSpinBox#TimeSpin {{
    background-color: {r['surface']};
    color: {r['text']};
    border: {g['border_structural']}px solid {r['border_control']};
    border-radius: {g['radius_sharp']}px;
    font-size: {t['display']}px;
    font-weight: 700;
    padding: 4px 12px;
    min-width: 118px;
    min-height: 76px;
}}
QSpinBox#TimeSpin:focus {{ border: {g['border_structural']}px solid {r['focus_ring']}; }}
QSpinBox::up-button, QSpinBox::down-button {{
    background-color: {r['surface_raised']};
    border-left: {g['border_hairline']}px solid {r['border_control']};
    width: 26px;
}}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
    background-color: {r['surface_interactive']};
}}
QSpinBox::up-arrow {{
    width: 0px;
    height: 0px;
    border-left: 5px solid transparent;
    border-right: 5px solid transparent;
    border-bottom: 6px solid {r['text_secondary']};
}}
QSpinBox::down-arrow {{
    width: 0px;
    height: 0px;
    border-left: 5px solid transparent;
    border-right: 5px solid transparent;
    border-top: 6px solid {r['text_secondary']};
}}
QSpinBox#DurationSpin {{
    background-color: {r['surface']};
    color: {r['text']};
    border: {g['border_hairline']}px solid {r['border_control']};
    border-radius: {g['radius_sharp']}px;
    font-size: {t['body']}px;
    font-weight: 600;
    padding: 6px 10px;
    min-width: 82px;
    min-height: {g['target_min']}px;
}}
QSpinBox#DurationSpin:focus {{ border: {g['border_structural']}px solid {r['focus_ring']}; }}
QPushButton {{
    background-color: {r['surface_raised']};
    color: {r['text']};
    border: {g['border_hairline']}px solid {r['border_control']};
    border-radius: {g['radius_sharp']}px;
    padding: 8px 14px;
    min-height: {g['target_min']}px;
    font-weight: 600;
}}
QPushButton:hover {{ background-color: {r['surface_interactive']}; }}
QPushButton:focus {{ border: {g['border_structural']}px solid {r['focus_ring']}; }}
QPushButton#DayButton {{
    min-width: 54px;
    min-height: {g['target_touch']}px;
    padding: 6px 4px;
    font-size: {t['meta']}px;
    letter-spacing: 1px;
}}
QPushButton#DayButton:checked {{
    background-color: {r['selected_bg']};
    color: {r['selected_text']};
    border: {g['border_structural']}px solid {r['selected_bg']};
    font-weight: 700;
}}
QPushButton#DayButton:checked:focus {{ border: {g['border_structural']}px solid {r['focus_ring']}; }}
QPushButton#ChipButton {{
    min-height: 32px;
    padding: 4px 10px;
    font-size: {t['meta']}px;
    color: {r['text_secondary']};
}}
QPushButton#ArmToggle {{
    min-height: {g['target_touch']}px;
    padding: 8px 16px;
    text-align: left;
    font-weight: 700;
    letter-spacing: 1px;
}}
QPushButton#ArmToggle:checked {{
    background-color: {r['feedback_ok_bg']};
    color: {r['feedback_ok_fg']};
    border: {g['border_structural']}px solid {r['feedback_ok_fg']};
}}
QPushButton#PrimaryAction {{
    background-color: {r['action_bg']};
    color: {r['text_on_action']};
    border: {g['border_structural']}px solid {r['action_bg']};
    min-height: {g['target_touch']}px;
    padding: 8px 24px;
    font-weight: 700;
    letter-spacing: 1px;
}}
QPushButton#PrimaryAction:hover {{
    background-color: {r['action_hover']};
    border-color: {r['action_hover']};
}}
QPushButton#PrimaryAction:pressed {{ background-color: {r['action_pressed']}; }}
QPushButton#PrimaryAction:focus {{ border: {g['border_structural']}px solid {r['focus_ring']}; }}
QPushButton#DangerAction {{
    background-color: {r['feedback_danger_bg']};
    color: {r['feedback_danger_fg']};
    border: {g['border_hairline']}px solid {r['feedback_danger_fg']};
    min-height: {g['target_min']}px;
}}
QPushButton#DangerAction:hover {{
    background-color: {r['action_bg']};
    color: {r['text_on_action']};
}}
QMenu {{
    background-color: {r['surface']};
    color: {r['text']};
    border: {g['border_hairline']}px solid {r['border_control']};
    padding: 4px;
}}
QMenu::item {{ padding: 6px 16px; }}
QMenu::item:selected {{ background-color: {r['action_bg']}; color: {r['text_on_action']}; }}
QMenu::item:disabled {{ color: {r['text_muted']}; }}
"""
