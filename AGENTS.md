# Finnish Alarm Clock - Agent Entry

Read `MAP.md`, `LAWS.md`, and `WONTFIX.txt` first.

## Commands
- Full verification gate: `python3 scripts/verify.py`
- Static checks only: `python3 scripts/check.py`
- Regenerate module map: `python3 scripts/check.py --write-map`
- Owner-only law lock: `python3 scripts/check.py --lock-laws`

## Rules
1. Never edit `LAWS.md`, `tests/laws.py`, or `laws.lock` unless the owner explicitly asks.
2. Keep every module under `src/` at `<= 300` lines and respect layer boundaries:
   - `core/` is pure (zero I/O, zero subprocess, zero Qt/DBus).
   - `runtime/` never imports `ui/`.
   - `ui/` never hard-codes raw `#RRGGBB` hex colors outside `ui/tokens.py`.
3. Never play live audio in automated checks; mock audio or use `status` / offscreen UI.
4. Keep `AGENTS.md <= 25` lines, `LAWS.md <= 80` lines, and `WONTFIX.txt <= 80` lines.
