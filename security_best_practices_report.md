# Security and anti-doxxing audit

Date: 2026-08-03

## Executive summary

Result: **PASS for public release**.

The reviewed publish set is ten regular files: the README, license, two shell
launchers, two Python programs, two SVG icons, `.gitignore`, and this report.
No secret, credential, private key, email address, personal home path, hostname,
private IP address, runtime state, generated cache, or local log was detected in
the current tree or its final Git history.

The repository was prepared as one clean root commit with a GitHub noreply
identity. Earlier unpublished local refs, reflogs, and unreachable objects were
removed before publication. The final object database and reachable graph were
rescanned after pruning.

No critical, high, or medium security finding remains. Two low-scope trust
boundaries are documented below.

## Release gates

- `SCOPE_PASS`: **PASS** — the final index contains only the ten intended files;
  it has no symlink, submodule, generated cache, runtime state, or nested Git
  repository.
- `PRIVACY_PASS`: **PASS** — current-tree, commit-metadata, reachable-object,
  and post-prune object scans found no personal identity or local path.
- `SECURITY_PASS`: **PASS** — exploit-path review and hostile tests found no
  release-blocking issue.
- `QUALITY_PASS`: **PASS** — Python compilation, shell syntax, unit, systemd,
  desktop-entry, SVG, CLI, and whitespace checks passed.
- `REPRODUCIBILITY_PASS`: **PASS for source validation** — validation used only
  documented system tools and disposable directories. Host-specific live state
  was not included in the repository.
- `RELEASE_PASS`: **PASS**.

An external protocol referred to during the original review was not available
in this environment. It was not treated as a substitute for the local gates
above. This limit is recorded under Unrun checks.

## Scope and trust boundaries

- The command-line backend validates the schedule, writes user-owned XDG state,
  generates user-systemd units, and starts local audio playback.
- The KDE tray reads the same saved configuration and invokes the backend with
  fixed argument arrays.
- Generated units, settings, autostart data, installed icons, transient process
  state, and logs are outside the Git repository.
- The app has no network listener, HTTP client, telemetry, cloud account,
  browser component, or remote-control feature.
- The local user account and its session D-Bus are trusted boundaries. A process
  already running as that user can generally read or control the same desktop
  session.

## Exploit-path review

### Command and path handling

Backend commands use argument lists rather than a shell
([finnish_alarm.py](finnish_alarm.py#L60)). The tray does the same when calling
the backend ([finnish_alarm_tray.py](finnish_alarm_tray.py#L338)). User-entered
time and day values are validated before they reach generated files
([finnish_alarm.py](finnish_alarm.py#L164)). Generated systemd and desktop-entry
arguments use format-specific quoting, and unsupported project-path characters
are rejected ([finnish_alarm.py](finnish_alarm.py#L252),
[finnish_alarm.py](finnish_alarm.py#L277),
[finnish_alarm.py](finnish_alarm.py#L310)).

### Persistence and rollback

Settings and generated files use replace-based writes with explicit modes
([finnish_alarm.py](finnish_alarm.py#L70)). The app verifies that the shell and
the running user-systemd manager agree on the unit directory before changing
state ([finnish_alarm.py](finnish_alarm.py#L326)). A failed multi-file install
restores saved files and timer state, and reports incomplete rollback
([finnish_alarm.py](finnish_alarm.py#L387)).

Install and uninstall refuse to overwrite or remove unrecognized same-name
units, autostart files, or icons ([finnish_alarm.py](finnish_alarm.py#L299),
[finnish_alarm.py](finnish_alarm.py#L364),
[finnish_alarm.py](finnish_alarm.py#L437)). Saved settings and generated unit
files use mode `0600`; icons use `0644` so the desktop can render them.

### Process control

Test-sound state is stored in an owner-only runtime directory and file. Before
signalling a process group, the backend checks the process start time, command
line, expected internal arguments, and group leadership
([finnish_alarm.py](finnish_alarm.py#L104),
[finnish_alarm.py](finnish_alarm.py#L121),
[finnish_alarm.py](finnish_alarm.py#L142)). The audio child is terminated and
reaped on timeout or service termination ([finnish_alarm.py](finnish_alarm.py#L486)).

### Service boundary

The generated service uses `NoNewPrivileges=true`, `PrivateTmp=true`, an
owner-only umask, and control-group termination
([finnish_alarm.py](finnish_alarm.py#L233)). The app does not request elevated
privileges.

## Findings

### SEC-001 — PID validation and process-group signalling are not atomic — Low

Trigger: a same-user process exits after the final `/proc` and process-group
check but before `killpg`, and the operating system reuses both identifiers in
that narrow window.

Impact: in an unusually timed same-user race, another same-user process group
could receive `SIGTERM`. The start-time, command-line, internal-argument, and
group-leader checks make this difficult but cannot make separate kernel calls
atomic. A future Linux pidfd-based implementation could narrow this further.

### SEC-002 — session D-Bus permits same-user tray actions — Informational

Trigger: another process already connected to the same desktop session bus
invokes the exported tray menu or activation methods
([finnish_alarm_tray.py](finnish_alarm_tray.py#L159),
[finnish_alarm_tray.py](finnish_alarm_tray.py#L222)).

Impact: that process can open the editor or invoke alarm controls as the same
logged-in user. This is not cross-user or network access. Desktop sandbox policy
must restrict session-bus access when a stronger same-user boundary is needed.

## Validation performed

- Reviewed the complete source diff and the exact final index.
- Compiled both Python programs with `python3 -m py_compile`.
- Checked both shell launchers with `sh -n`.
- Ran eight focused unit tests covering validation, DST calendar generation,
  quoting, atomic file modes, legacy-setting migration, missing dependencies,
  hostile project/config paths, failed-install rollback, foreign-file refusal,
  PID-state rejection, icon ownership, and tray defaults.
- Validated generated service and timer files with `systemd-analyze verify
  --user` and parsed a generated calendar with `systemd-analyze calendar`.
- Validated the generated KDE autostart entry with `desktop-file-validate`.
- Parsed both SVG files with `xmllint`; checked that they contain no author,
  creator, editor, document, RDF, or source-path metadata.
- Checked CLI help without starting audio or changing a schedule.
- Scanned current files, commit metadata, reachable objects, and the complete
  post-prune object database for credential and anti-doxxing patterns.
- Ran `git diff --check`, `git fsck --full`, and a final clean-tree check.
- Rechecked that the pre-existing live timer and tray state were unchanged.

Hostile and regression paths were exercised only in disposable directories and
with mocked system control. No audible test was started.

## Unrun checks and residual limits

- The unavailable external anti-doxxing protocol and its independent evidence
  scripts could not run. The concrete local checks used instead are listed
  above.
- No real suspend/wake alarm, logout/login catch-up, power-loss recovery,
  second-host installation, or audible UI test ran during this release review.
- The full KDE visual appearance was not screenshot-tested.
- Commit signing was not configured; the release relies on the authenticated
  GitHub push and noreply commit metadata, not a cryptographic commit signature.

These limits affect environmental confidence, not the anti-doxxing result for
the published Git object graph.
