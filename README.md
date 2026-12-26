# Finnish Alarm Clock

A small, local alarm clock for KDE Linux desktops. Schedule alarms in Finnish
time (`Europe/Helsinki`) even when the computer uses another timezone.

It uses a user-level systemd timer to run the alarm and a KDE tray app to edit
and control it. No account, network connection, cloud service, or browser is
required.

## Scope and requirements

Supported target: a Linux desktop running systemd with a graphical KDE session.
The tray integration is KDE-only; the command-line alarm can still be useful
without the tray if the required user services are available.

The first setup needs:

- Python 3 with the standard `zoneinfo` module
- `systemctl` and `systemd-analyze` with a working `systemctl --user` manager
- PipeWire/PulseAudio playback through `paplay` or `pw-play`
- `/usr/share/sounds/freedesktop/stereo/alarm-clock-elapsed.oga`
- For the desktop instrument and tray: KDE Plasma, PyQt6 (`QtWidgets`, `QtSvg`, `QtDBus`), and Python D-Bus bindings

The app plays sound. It does not control or promise device vibration.

## Install and first alarm

Keep the project in a stable path that does not contain `$`, backticks,
backslashes, or newlines. Then set the first alarm:

```sh
cd "$HOME/finnish-alarm-clock"
./finnish-alarm set 07:00 weekdays
```

This saves the schedule, validates and installs the user systemd units, enables
the timer, installs the app icons, and creates KDE's tray autostart entry. The
default duration is five minutes.

More examples:

```sh
./finnish-alarm set 09:30 daily --duration 600
./finnish-alarm set 10:00 sat,sun
./finnish-alarm status
```

Times use 24-hour `HH:MM`. Day sets may be `daily`, `weekdays`, `weekends`, or
a comma-separated list such as `mon,wed,fri`. Valid durations are 10–3600
seconds.

## Time and daylight saving in Finland

Every systemd calendar rule includes the IANA timezone `Europe/Helsinki`.
Finnish EET/EEST transitions therefore apply regardless of the host timezone.

- On the last Sunday in March, Finland skips 03:00–03:59. A Sunday 03:xx alarm
  rings at the corresponding first valid 04:xx time.
- On the last Sunday in October, 03:00–03:59 occurs twice. An alarm in that
  hour rings once, at the first occurrence.

`Persistent=true` asks systemd to run a missed timer when the user manager is
next available. `WakeSystem=true` asks the system to wake for the timer, but
firmware, power policy, and system configuration may refuse it. Keep the system
clock accurate with normal time synchronization.

## Tray control

On KDE login, the app starts a system-tray icon. Start it manually if needed:

```sh
./finnish-alarm-tray
```

Click the icon to open the editor. It lets you choose a time, enabled state,
days, and duration; it also has **Test sound** and **Stop sound** controls.
Right-click the icon for the same core actions, Help, and Close.

While a scheduled alarm or four-second sound test is active, the icon alternates
between the normal blue clock and a red ringing clock, and reports attention
status to the tray. It returns to normal when the sound ends or is stopped.

**Close tray and stop sound · Alarm stays on** closes only the tray process and
silences any current scheduled alarm or test. It preserves the future timer and
saved schedule. The tray is a D-Bus singleton, so an extra manual or autostart
launch exits without opening a second tray item.

Autostart is limited to KDE sessions. If the project is moved, run the command
below from its new location to rewrite the generated paths:

```sh
./finnish-alarm on
```

## Command reference

| Command | Result |
| --- | --- |
| `set HH:MM [days] [--duration SECONDS]` | Save, install, and enable an alarm. |
| `status` | Print saved schedule, Finnish current time, and timer state when available. |
| `on` | Enable the saved schedule and refresh generated integration files. |
| `off` | Disable future alarms but keep the saved schedule. |
| `test` | Start a four-second test sound in the background. |
| `stop` | Stop the scheduled alarm service and any active test sound. |
| `remove` | Disable the timer and delete saved alarm settings. |
| `uninstall` | Remove this app's generated integration files; keep settings. |

`test` may play audio. To test the setup without sound, use `status` instead.

## Files and runtime state

The repository contains source code and the two SVG tray icons. Personal state
is kept outside it using standard XDG locations:

| Location | Purpose |
| --- | --- |
| `${XDG_CONFIG_HOME:-$HOME/.config}/finnish-alarm-clock/alarm.json` | Saved schedule; written with owner-only permissions. |
| `${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/finnish-alarm.service` | Generated user service. |
| `${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/finnish-alarm.timer` | Generated user timer. |
| `${XDG_CONFIG_HOME:-$HOME/.config}/autostart/finnish-alarm-clock-tray.desktop` | KDE tray autostart entry. |
| `${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/64x64/apps/` | Installed app-owned tray icons. |
| `${XDG_RUNTIME_DIR:-/tmp/finnish-alarm-UID}/finnish-alarm-clock-test.json` | Private, short-lived state for stopping a sound test. |

`UID` above means the current numeric user ID. Generated files carry an app
marker; removal refuses to delete an unrecognized file at one of these paths.

## Failure and power behavior

Setup checks for required commands, the sound file, a supported project path,
and valid generated systemd units before enabling the timer. If installation
fails after saving a change, it attempts to restore the prior settings and
integration files. A failed rollback is reported as an error.

An alarm cannot play while the computer is fully powered off, before a
graphical/audio user session exists, or while audio services are unavailable.
During suspend, the timer can only wake and ring if the platform honors the
wake request. A missed alarm is delivered after the user manager returns; it
is not a guarantee of sound at the original wall-clock instant.

## Troubleshooting

**No sound.** Run `./finnish-alarm status` first. Confirm the Freedesktop alarm
file exists, then confirm either `paplay` or `pw-play` and the normal desktop
audio session work. `./finnish-alarm test` intentionally plays sound and can
confirm playback; use `./finnish-alarm stop` to silence it early.

**Icon is missing or does not blink.** This integration needs KDE Plasma's
StatusNotifier tray. Start `./finnish-alarm-tray` from the graphical session.
The icon blinks only while the scheduled service or app-started sound test is
actually active. If an alarm is already ringing, choose **Stop sound now** and
restart the tray.

**The tray was closed.** Start `./finnish-alarm-tray`, or log out and back in
to use KDE autostart. Closing the tray does not turn off future alarms.

**An alarm was missed.** Check `./finnish-alarm status`, the system clock, and
whether the user systemd manager and audio session were running. Resume and
power-off limitations are described above.

**The project was moved.** From its new path, run `./finnish-alarm on` to
refresh the systemd service and tray launcher. If that fails, check the path
restrictions in Install and first alarm.

**The config is corrupt.** `status`, `on`, and `off` report the invalid file.
Use `./finnish-alarm remove` to clear the saved schedule, then set a new alarm.
If you need to preserve the malformed JSON for diagnosis, copy it somewhere
safe before removing it.

## Uninstall and rollback

```sh
./finnish-alarm uninstall
```

This disables and removes only this app's marked user systemd units, KDE
autostart entry, and app-owned icons. It keeps the saved schedule so `on` can
restore the integration later. Use `remove` as well to delete the schedule.
After that, delete the project directory manually if desired.

To temporarily roll back without deleting settings, run `off`; use `on` to
restore future alarms.

## Privacy and security

The app has no telemetry, account, network listener, cloud sync, or browser
component. It stores only alarm settings and short-lived test-process metadata
under the current user's XDG directories. Generated settings and unit files are
owner-only; icons are readable so the desktop can load them. The service uses
systemd hardening appropriate to this small local process, including private
temporary storage and no new privileges.

See [the security report](security_best_practices_report.md) for the audit
record and residual-risk notes.

## Development and checks

This project uses a strict layered architecture (`core/`, `runtime/`, `ui/`) guarded by deterministic repo gates (`AGENTS.md`, `MAP.md`, `LAWS.md`, `WONTFIX.txt`, `laws.lock`). Run the full verification gate (zero audio playback):

```sh
python3 scripts/verify.py
./finnish-alarm --help
./finnish-alarm status --perf
```

Do not run `test` during automated checks unless audio playback is intended.
Test schedule changes with a disposable XDG configuration directory and a
working user systemd session; do not overwrite a live alarm accidentally.

## License

Licensed under the terms in [LICENSE](LICENSE).
