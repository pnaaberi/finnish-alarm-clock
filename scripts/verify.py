#!/usr/bin/env python3
"""Single Poteto verification gate: check + laws + runtime/UI tests + mutate."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]

STEPS = [
    ("check", [sys.executable, "scripts/check.py"]),
    ("laws", [sys.executable, "-m", "unittest", "-v", "tests/laws.py"]),
    ("runtime", [sys.executable, "-m", "unittest", "-v", "tests/test_runtime.py"]),
    ("mutate", [sys.executable, "scripts/mutate.py"]),
]


def main() -> int:
    for name, cmd in STEPS:
        res = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True)
        if res.returncode != 0:
            print(f"[{name.upper()} FAILED] exit={res.returncode}")
            if res.stdout.strip():
                print(res.stdout.strip())
            if res.stderr.strip():
                print(res.stderr.strip())
            return res.returncode
        summary_line = (res.stdout.strip() or res.stderr.strip()).splitlines()[-1]
        print(f"[{name.upper()} PASS] {summary_line}")
    print("VERIFY OK: all gates passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
