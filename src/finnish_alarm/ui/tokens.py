"""Canonical Constructivist Dark Mode design tokens and WCAG contrast math."""

from __future__ import annotations

# 1. Palette Primitives (centralized; never hard-coded in widgets)
PALETTE: dict[str, str] = {
    "obsidian_950": "#0E0E10",
    "obsidian_900": "#161619",
    "obsidian_850": "#1F1F24",
    "obsidian_800": "#2A2A32",
    "rule_subtle": "#2E2E36",
    "rule_control": "#686876",
    "bone_100": "#F2EFE9",
    "bone_300": "#C2BDB3",
    "bone_500": "#9A958C",
    "vermilion_500": "#D93022",
    "vermilion_400": "#E94235",
    "vermilion_600": "#B62418",
    "vermilion_bg": "#2B1413",
    "vermilion_fg": "#FF948A",
    "ochre_400": "#E5A93B",
    "ochre_bg": "#261E10",
    "emerald_400": "#4CC38A",
    "emerald_bg": "#11241B",
    "white": "#FFFFFF",
}

# 2. Semantic Roles (components consume ONLY these)
ROLES: dict[str, str] = {
    "canvas": PALETTE["obsidian_950"],
    "surface": PALETTE["obsidian_900"],
    "surface_raised": PALETTE["obsidian_850"],
    "surface_interactive": PALETTE["obsidian_800"],
    "border_subtle": PALETTE["rule_subtle"],
    "border_control": PALETTE["rule_control"],
    "focus_ring": PALETTE["bone_100"],
    "text": PALETTE["bone_100"],
    "text_secondary": PALETTE["bone_300"],
    "text_muted": PALETTE["bone_500"],
    "action_bg": PALETTE["vermilion_500"],
    "action_hover": PALETTE["vermilion_400"],
    "action_pressed": PALETTE["vermilion_600"],
    "text_on_action": PALETTE["white"],
    "selected_bg": PALETTE["vermilion_500"],
    "selected_text": PALETTE["white"],
    "accent_bar_armed": PALETTE["vermilion_500"],
    "accent_bar_disarmed": PALETTE["rule_control"],
    "dial_face": PALETTE["obsidian_950"],
    "dial_ring": PALETTE["rule_control"],
    "dial_tick_major": PALETTE["bone_100"],
    "dial_tick_minor": PALETTE["bone_500"],
    "dial_hand_main": PALETTE["bone_100"],
    "dial_hand_second": PALETTE["vermilion_400"],
    "dial_target_arc": PALETTE["ochre_400"],
    "feedback_ok_bg": PALETTE["emerald_bg"],
    "feedback_ok_fg": PALETTE["emerald_400"],
    "feedback_warn_bg": PALETTE["ochre_bg"],
    "feedback_warn_fg": PALETTE["ochre_400"],
    "feedback_danger_bg": PALETTE["vermilion_bg"],
    "feedback_danger_fg": PALETTE["vermilion_fg"],
}

# 3. Typography, Spacing, Geometry, Motion
FONT_FAMILY = '"Fira Sans", "Adwaita Sans", "DejaVu Sans", sans-serif'
TYPE_SCALE: dict[str, int] = {
    "display": 46,
    "chrono": 26,
    "title": 16,
    "section": 12,
    "body": 14,
    "meta": 12,
}
SPACING: dict[str, int] = {"xs": 4, "sm": 8, "md": 12, "lg": 16, "xl": 24, "xxl": 32}
GEOMETRY: dict[str, int] = {
    "radius_none": 0,
    "radius_sharp": 2,
    "border_hairline": 1,
    "border_structural": 2,
    "accent_bar_w": 6,
    "target_min": 36,
    "target_touch": 44,
}
MOTION: dict[str, int] = {"dial_tick_ms": 1000, "blink_ms": 500}


def _srgb_channel(component: int) -> float:
    c = component / 255.0
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def relative_luminance(hex_color: str) -> float:
    cleaned = hex_color.lstrip("#")
    r = _srgb_channel(int(cleaned[0:2], 16))
    g = _srgb_channel(int(cleaned[2:4], 16))
    b = _srgb_channel(int(cleaned[4:6], 16))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    """Compute WCAG 2.1 contrast ratio between two #RRGGBB colors."""
    l1 = relative_luminance(fg_hex)
    l2 = relative_luminance(bg_hex)
    lighter, darker = (l1, l2) if l1 >= l2 else (l2, l1)
    return (lighter + 0.05) / (darker + 0.05)
