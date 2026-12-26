# Frozen Laws (`LAWS.md`)

Human-owned invariants locked by `laws.lock`. Agents must never weaken these.

## 1. Domain & Finnish DST Invariants
- Valid alarm times are strictly 24-hour `HH:MM` (`00:00`..`23:59`).
- Valid ring durations are strictly integers in `10..3600` seconds (booleans rejected).
- Day parsing accepts `daily`, `weekdays`, `weekends`, or comma-separated day names,
  normalizing to canonical `Mon..Sun` order with no duplicates.
- Spring DST (last Sunday of March, Europe/Helsinki): a `03:xx` Sunday alarm MUST
  emit an extra `Sun *-03-25..31 04:xx:00 Europe/Helsinki` calendar rule and compute
  `next_ring_datetime` at `04:xx EEST`.
- Autumn DST (last Sunday of October, Europe/Helsinki): a `03:xx` Sunday alarm MUST
  resolve to the first occurrence (`fold=0`, EEST) without duplicating calendar rules.

## 2. Security & Systemd Quoting Invariants
- `systemd_quote` MUST escape `%` as `%%`, `\` as `\\`, and `"` as `\"`.
- `desktop_quote` MUST escape `\` as `\\` and `"` as `\"`.
- `validate_project_path` MUST reject `$`, backticks, `\`, `\n`, and `\r`.
- Generated service units MUST include `NoNewPrivileges=true`, `PrivateTmp=true`,
  `UMask=0077`, and `MANAGED_MARKER`.

## 3. Tray State Machine Invariants
- When `scheduled_active=False` and `test_active=False`, `transition_indicator` MUST
  always return `ringing=False`, `blink_phase=False`, `sni_status="Active"`.
- When ringing starts, `blink_phase` MUST start `True` and `sni_status="NeedsAttention"`.
- `validate_editor_input` MUST reject empty day sets and out-of-range times/durations.

## 4. Visual Contrast & Dark Mode Invariants (WCAG 2.1)
- All primary/secondary/muted text roles on `canvas` and `surface` MUST meet `>= 4.5:1`.
- Primary action `text_on_action` on `action_bg` MUST meet `>= 4.5:1`.
- All feedback foreground/background pairs (`ok`, `warn`, `danger`) MUST meet `>= 4.5:1`.
- Structural control borders (`border_control`) on `canvas` and `surface` MUST meet `>= 3.0:1`.

## 5. Performance Budgets (`perf-10x`)
- `next_ring_datetime` + `calendar_specs` p95 latency MUST be `<= 2.0 ms` (`p95_ms_max=2.0`).
- Tray idle state MUST perform zero `systemctl` subprocess polls (event-driven D-Bus + inotify).
