#!/usr/bin/env python3
"""Isolated temp-dir mutation testing over critical domain, security, and UI laws."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]

MUTANTS: list[tuple[str, str, str, str]] = [
    (
        "spring_dst_rule_dropped",
        "src/finnish_alarm/core/schedule.py",
        '    if hour == "03" and "Sun" in config.days:',
        '    if False and hour == "03" and "Sun" in config.days:',
    ),
    (
        "duration_upper_bound_relaxed",
        "src/finnish_alarm/core/schedule.py",
        "    if not 10 <= seconds <= 3600:",
        "    if not 10 <= seconds <= 9999:",
    ),
    (
        "systemd_percent_escape_dropped",
        "src/finnish_alarm/core/units.py",
        '    escaped = str(value).replace("%", "%%").replace("\\\\", "\\\\\\\\").replace(\'"\', \'\\\\"\')',
        '    escaped = str(value).replace("\\\\", "\\\\\\\\").replace(\'"\', \'\\\\"\')',
    ),
    (
        "service_hardening_dropped",
        "src/finnish_alarm/core/units.py",
        "NoNewPrivileges=true",
        "NoNewPrivileges=false",
    ),
    (
        "indicator_idle_stays_ringing",
        "src/finnish_alarm/core/state.py",
        "    if not ringing:\n        return IndicatorState(",
        "    if False and not ringing:\n        return IndicatorState(",
    ),
    (
        "editor_allows_empty_days",
        "src/finnish_alarm/core/state.py",
        "    if not ordered:\n        return EditorValidation(ok=False",
        "    if False and not ordered:\n        return EditorValidation(ok=False",
    ),
    (
        "wcag_button_contrast_broken",
        "src/finnish_alarm/ui/tokens.py",
        '    "vermilion_500": "#D93022",',
        '    "vermilion_500": "#FF9999",',
    ),
]


def main() -> int:
    killed = 0
    survived: list[str] = []

    with tempfile.TemporaryDirectory(prefix="finnish-alarm-mutate-") as td:
        sandbox = Path(td) / "repo"
        shutil.copytree(
            ROOT,
            sandbox,
            ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc"),
        )
        for name, rel_path, target, replacement in MUTANTS:
            file_path = sandbox / rel_path
            original = file_path.read_text(encoding="utf-8")
            if target not in original:
                print(f"ERROR: mutant '{name}' target not found in {rel_path}")
                return 2
            try:
                file_path.write_text(original.replace(target, replacement, 1), encoding="utf-8")
                res = subprocess.run(
                    [sys.executable, "-m", "unittest", "tests/laws.py"],
                    cwd=sandbox,
                    capture_output=True,
                    text=True,
                )
                if res.returncode != 0:
                    killed += 1
                else:
                    survived.append(name)
            finally:
                file_path.write_text(original, encoding="utf-8")

    total = len(MUTANTS)
    if survived:
        print(f"MUTATE FAIL: {killed}/{total} killed; survived: {', '.join(survived)}")
        return 1
    print(f"MUTATE OK: {killed}/{total} critical mutants killed (100%).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
