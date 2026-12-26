"""Frozen executable law tests + seeded property fuzzing (locked by laws.lock)."""

from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
import random
import sys
import time
import unittest
from zoneinfo import ZoneInfo

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from finnish_alarm.core import (
    MANAGED_MARKER,
    ORDERED_DAYS,
    AlarmConfig,
    AlarmValidationError,
    IndicatorState,
    calendar_specs,
    desktop_quote,
    next_ring_datetime,
    normalize_config,
    parse_days,
    service_unit,
    systemd_quote,
    transition_indicator,
    validate_duration,
    validate_editor_input,
    validate_project_path,
    validate_time,
)
from finnish_alarm.ui.tokens import ROLES, contrast_ratio

HELSINKI = ZoneInfo("Europe/Helsinki")
FUZZ_SEED = int(os.environ.get("FUZZ_SEED", "20261226"))


class ScheduleLawsTest(unittest.TestCase):
    def test_time_validation_boundaries(self) -> None:
        for valid in ("00:00", "07:05", "12:30", "23:59"):
            self.assertEqual(validate_time(valid), valid)
        for bad in ("", "7:00", "24:00", "23:60", "-1:00", "07:00:00", "ab:cd"):
            with self.assertRaises(AlarmValidationError):
                validate_time(bad)

    def test_duration_boundaries_and_bool_rejection(self) -> None:
        self.assertEqual(validate_duration(10), 10)
        self.assertEqual(validate_duration(3600), 3600)
        for bad in (0, -1, 9, 3601, True, False, "abc", None):
            with self.assertRaises(AlarmValidationError):
                validate_duration(bad)

    def test_spring_dst_shift_law(self) -> None:
        cfg = AlarmConfig(enabled=True, time="03:30", days=("Sun",), duration_seconds=300)
        specs = calendar_specs(cfg)
        self.assertEqual(len(specs), 2)
        self.assertIn("Sun *-03-25..31 04:30:00 Europe/Helsinki", specs)

        # 2026-03-29 is last Sunday of March (spring forward 03:00 -> 04:00 EEST)
        before = datetime(2026, 3, 29, 2, 45, tzinfo=HELSINKI)
        nxt = next_ring_datetime(cfg, now=before)
        self.assertIsNotNone(nxt)
        assert nxt is not None
        self.assertEqual((nxt.year, nxt.month, nxt.day, nxt.hour, nxt.minute), (2026, 3, 29, 4, 30))
        self.assertEqual(nxt.tzname(), "EEST")

    def test_autumn_dst_single_occurrence_law(self) -> None:
        cfg = AlarmConfig(enabled=True, time="03:30", days=("Sun",), duration_seconds=300)
        # 2026-10-25 is last Sunday of October (fall back 04:00 EEST -> 03:00 EET)
        before = datetime(2026, 10, 25, 2, 45, tzinfo=HELSINKI)
        nxt = next_ring_datetime(cfg, now=before)
        self.assertIsNotNone(nxt)
        assert nxt is not None
        self.assertEqual(nxt.fold, 0)
        self.assertEqual(nxt.tzname(), "EEST")

    def test_seeded_fuzz_schedule_invariants(self) -> None:
        rng = random.Random(FUZZ_SEED)
        for _ in range(150):
            hh = rng.randint(0, 23)
            mm = rng.randint(0, 59)
            k = rng.randint(1, 7)
            days = tuple(sorted(rng.sample(ORDERED_DAYS, k), key=ORDERED_DAYS.index))
            dur = rng.randint(10, 3600)
            cfg = normalize_config({"enabled": True, "time": f"{hh:02d}:{mm:02d}", "days": list(days), "duration_seconds": dur})
            self.assertEqual(cfg.days, parse_days(",".join(days)))
            ref = datetime(2026, rng.randint(1, 12), rng.randint(1, 28), rng.randint(0, 23), rng.randint(0, 59), tzinfo=HELSINKI)
            nxt = next_ring_datetime(cfg, now=ref)
            self.assertIsNotNone(nxt)
            assert nxt is not None
            self.assertGreater(nxt, ref)


class SecurityQuotingLawsTest(unittest.TestCase):
    def test_systemd_and_desktop_quoting(self) -> None:
        self.assertEqual(systemd_quote('/opt/100% "a\\b"'), '"/opt/100%% \\"a\\\\b\\""')
        self.assertEqual(desktop_quote('/opt/"a\\b"'), '"/opt/\\"a\\\\b\\""')

    def test_hostile_project_paths_rejected(self) -> None:
        for hostile in ("/tmp/$HOME/app", "/tmp/`id`/app", "/tmp/a\\b", "/tmp/a\nb"):
            with self.assertRaises(AlarmValidationError):
                validate_project_path(hostile)

    def test_service_unit_hardening_present(self) -> None:
        unit = service_unit("/opt/finnish-alarm/finnish_alarm.py")
        for token in (MANAGED_MARKER, "NoNewPrivileges=true", "PrivateTmp=true", "UMask=0077"):
            self.assertIn(token, unit)


class StateMachineLawsTest(unittest.TestCase):
    def test_indicator_transitions(self) -> None:
        idle = IndicatorState()
        ring1 = transition_indicator(idle, scheduled_active=True, test_active=False)
        self.assertTrue(ring1.ringing)
        self.assertTrue(ring1.blink_phase)
        self.assertEqual(ring1.sni_status, "NeedsAttention")

        ring2 = transition_indicator(ring1, scheduled_active=True, test_active=False, toggle_blink=True)
        self.assertFalse(ring2.blink_phase)

        stopped = transition_indicator(ring2, scheduled_active=False, test_active=False, toggle_blink=True)
        self.assertFalse(stopped.ringing)
        self.assertFalse(stopped.blink_phase)
        self.assertEqual(stopped.sni_status, "Active")

    def test_editor_validation_rejects_empty_days(self) -> None:
        res = validate_editor_input(hour=7, minute=0, days=[], duration_seconds=300, enabled=True)
        self.assertFalse(res.ok)
        self.assertTrue(res.error)


class ContrastAndPerfLawsTest(unittest.TestCase):
    def test_wcag_dark_mode_contrast_floors(self) -> None:
        text_pairs = [
            ("text", "canvas", 4.5),
            ("text", "surface", 4.5),
            ("text_secondary", "canvas", 4.5),
            ("text_secondary", "surface", 4.5),
            ("text_muted", "canvas", 4.5),
            ("text_muted", "surface", 4.5),
            ("text_on_action", "action_bg", 4.5),
            ("selected_text", "selected_bg", 4.5),
            ("feedback_ok_fg", "feedback_ok_bg", 4.5),
            ("feedback_warn_fg", "feedback_warn_bg", 4.5),
            ("feedback_danger_fg", "feedback_danger_bg", 4.5),
            ("border_control", "canvas", 3.0),
            ("border_control", "surface", 3.0),
        ]
        for fg, bg, floor in text_pairs:
            ratio = contrast_ratio(ROLES[fg], ROLES[bg])
            self.assertGreaterEqual(ratio, floor, f"{fg} on {bg} = {ratio:.2f} < {floor}")

    def test_schedule_p95_budget(self) -> None:
        cfg = AlarmConfig(enabled=True, time="07:00", days=("Mon", "Tue", "Wed", "Thu", "Fri"), duration_seconds=300)
        ref = datetime(2026, 12, 26, 22, 50, tzinfo=HELSINKI)
        samples_ms: list[float] = []
        for _ in range(100):
            t0 = time.perf_counter()
            calendar_specs(cfg)
            next_ring_datetime(cfg, now=ref)
            samples_ms.append((time.perf_counter() - t0) * 1000.0)
        samples_ms.sort()
        p95 = samples_ms[94]
        self.assertLessEqual(p95, 2.0, f"p95={p95:.3f}ms exceeded 2.0ms budget")


if __name__ == "__main__":
    unittest.main()
