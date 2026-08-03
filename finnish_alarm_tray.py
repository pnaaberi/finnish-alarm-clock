#!/usr/bin/env python3
"""KDE StatusNotifier tray control for Finnish Alarm Clock."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
from pathlib import Path

import dbus
import dbus.mainloop.glib
import dbus.service
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk


ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "finnish-alarm"
README = ROOT / "README.md"
KDIALOG = "/usr/bin/kdialog"
APP_BUS = "io.github.finnishalarmclock.Tray"
SNI_IFACE = "org.kde.StatusNotifierItem"
PROPS_IFACE = "org.freedesktop.DBus.Properties"
MENU_IFACE = "com.canonical.dbusmenu"
WATCHER_BUS = "org.kde.StatusNotifierWatcher"
WATCHER_PATH = "/StatusNotifierWatcher"
SNI_PATH = "/StatusNotifierItem"
MENU_PATH = "/MenuBar"
ALARM_ICON = Path("/usr/share/icons/breeze/apps/48/kalarm.svg")
NORMAL_ICON_NAME = "finnish-alarm-clock"
RINGING_ICON_NAME = "finnish-alarm-clock-ringing"
ICON_THEME_PATH = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "icons"
BACKEND_PROGRAM = ROOT / "finnish_alarm.py"
ORDERED_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
WEEKDAYS = set(ORDERED_DAYS[:5])
WEEKENDS = set(ORDERED_DAYS[5:])
DAY_LABELS = {
    "Mon": "Monday", "Tue": "Tuesday", "Wed": "Wednesday", "Thu": "Thursday",
    "Fri": "Friday", "Sat": "Saturday", "Sun": "Sunday",
}


def config_path() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "finnish-alarm-clock" / "alarm.json"


def alarm_config() -> dict | None:
    try:
        config = json.loads(config_path().read_text(encoding="utf-8"))
        return config if isinstance(config, dict) else None
    except (OSError, ValueError, TypeError):
        return None


def process_start_ticks(pid: int) -> str | None:
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
        return stat.rsplit(") ", 1)[1].split()[19]
    except (IndexError, OSError):
        return None


def test_alarm_active() -> bool:
    """Accept only the short test process the backend itself started."""
    runtime_dir = Path(os.environ.get("XDG_RUNTIME_DIR", f"/tmp/finnish-alarm-{os.getuid()}"))
    state_file = runtime_dir / "finnish-alarm-clock-test.json"
    try:
        state = json.loads(state_file.read_text(encoding="utf-8"))
        pid = int(state["pid"])
        if state["start_ticks"] != process_start_ticks(pid):
            return False
        command = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
        return str(BACKEND_PROGRAM).encode() in command and b"ring" in command and b"--test" in command
    except (KeyError, TypeError, ValueError, OSError, json.JSONDecodeError):
        return False


def scheduled_alarm_active() -> bool:
    try:
        return subprocess.run(
            ["systemctl", "--user", "is-active", "--quiet", "finnish-alarm.service"],
            check=False,
        ).returncode == 0
    except OSError:
        return False


def icon_pixmap(name: str):
    """Return an SNI ARGB pixmap so Plasma does not depend on icon-name caching."""
    try:
        pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(ROOT / f"{name}.svg"), 64, 64, True)
        width, height = pixbuf.get_width(), pixbuf.get_height()
        channels, rowstride = pixbuf.get_n_channels(), pixbuf.get_rowstride()
        source = pixbuf.get_pixels()
        pixels = bytearray(width * height * 4)
        for row in range(height):
            for column in range(width):
                source_index = row * rowstride + column * channels
                target_index = (row * width + column) * 4
                red, green, blue = source[source_index:source_index + 3]
                alpha = source[source_index + 3] if channels == 4 else 255
                pixels[target_index:target_index + 4] = bytes((alpha, red, green, blue))
        return dbus.Array([
            dbus.Struct((dbus.Int32(width), dbus.Int32(height), dbus.ByteArray(bytes(pixels))), signature="iiay")
        ], signature="(iiay)")
    except (GLib.Error, OSError, ValueError):
        return dbus.Array([], signature="(iiay)")


NORMAL_ICON_PIXMAP = icon_pixmap(NORMAL_ICON_NAME)
RINGING_ICON_PIXMAP = icon_pixmap(RINGING_ICON_NAME)


def tooltip(title: str, body: str):
    return dbus.Struct(("", dbus.Array([], signature="(iiay)"), title, body), signature="sa(iiay)ss")


class AlarmMenu(dbus.service.Object):
    """Small dbusmenu exported for Plasma's native tray menu."""

    def __init__(self, app, bus_name):
        self.app = app
        super().__init__(bus_name, MENU_PATH)

    def items(self):
        config = self.app.config
        enabled = bool(config and config.get("enabled", True))
        rows = [
            (1, {"label": self.app.menu_state, "enabled": False}),
            (2, {"label": self.app.menu_schedule, "enabled": False}),
            (10, {"type": "separator"}),
            (3, {"label": "Change alarm…", "enabled": True}),
        ]
        if config:
            rows.append((4, {"label": "Turn alarm off…" if enabled else "Turn alarm on", "enabled": True}))
        rows.extend([
            (11, {"type": "separator"}),
            (5, {"label": "Test sound · 4 seconds", "enabled": True}),
            (6, {"label": "Stop sound now", "enabled": True}),
            (7, {"type": "separator"}),
            (8, {"label": "Help", "enabled": True}),
            (9, {"label": "Close tray and stop sound · Alarm stays on", "enabled": True}),
        ])
        return rows

    def layout(self):
        children = []
        for item_id, props in self.items():
            children.append(dbus.Struct((dbus.Int32(item_id), dbus.Dictionary(props, signature="sv"), dbus.Array([], signature="v")), signature="ia{sv}av"))
        return dbus.Struct((dbus.Int32(0), dbus.Dictionary({}, signature="sv"), dbus.Array(children, signature="(ia{sv}av)")), signature="ia{sv}av")

    @dbus.service.method(MENU_IFACE, in_signature="iias", out_signature="u(ia{sv}av)")
    def GetLayout(self, _parent, _depth, _properties):
        return dbus.UInt32(self.app.revision), self.layout()

    @dbus.service.method(MENU_IFACE, in_signature="ias", out_signature="a{sv}")
    def GetGroupProperties(self, ids, _properties):
        valid = {item_id: props for item_id, props in self.items()}
        return dbus.Dictionary({dbus.Int32(item_id): dbus.Dictionary(valid[item_id], signature="sv") for item_id in ids if item_id in valid}, signature="ia{sv}")

    @dbus.service.method(MENU_IFACE, in_signature="isvu", out_signature="b")
    def Event(self, item_id, event_id, _data, _timestamp):
        if event_id == "clicked":
            GLib.idle_add(self.app.menu_action, int(item_id))
        return True

    @dbus.service.method(MENU_IFACE, in_signature="i", out_signature="b")
    def AboutToShow(self, _item_id):
        self.app.refresh()
        return True

    @dbus.service.method(MENU_IFACE, in_signature="ai", out_signature="a{sv}")
    def AboutToShowGroup(self, _ids):
        return dbus.Dictionary({}, signature="sv")

    @dbus.service.signal(MENU_IFACE, signature="ui")
    def LayoutUpdated(self, _revision, _parent):
        return


class StatusNotifierItem(dbus.service.Object):
    def __init__(self, app, bus, bus_name):
        self.app, self.bus = app, bus
        super().__init__(bus_name, SNI_PATH)
        bus.add_signal_receiver(self._watcher_changed, signal_name="NameOwnerChanged", dbus_interface="org.freedesktop.DBus", bus_name="org.freedesktop.DBus", arg0=WATCHER_BUS)
        self.register()

    def register(self):
        try:
            watcher = self.bus.get_object(WATCHER_BUS, WATCHER_PATH)
            watcher.RegisterStatusNotifierItem(APP_BUS, dbus_interface=WATCHER_BUS)
            return False
        except dbus.exceptions.DBusException:
            return True

    def _watcher_changed(self, _name, _old, new):
        if new:
            GLib.timeout_add_seconds(1, self.register)

    def properties(self):
        attention_name = self.app.icon_name if self.app.ringing else ""
        attention_pixmap = self.app.icon_pixmap if self.app.ringing else dbus.Array([], signature="(iiay)")
        return {
            "Category": dbus.String("ApplicationStatus"), "Id": dbus.String("finnish-alarm-clock"),
            "Title": dbus.String("Finnish Alarm Clock"), "Status": dbus.String(self.app.indicator_status),
            "WindowId": dbus.UInt32(0), "IconName": dbus.String(self.app.icon_name),
            "IconPixmap": self.app.icon_pixmap, "IconThemePath": dbus.String(str(ICON_THEME_PATH)),
            "OverlayIconName": dbus.String(""),
            "OverlayIconPixmap": dbus.Array([], signature="(iiay)"),
            "AttentionIconName": dbus.String(attention_name), "AttentionIconPixmap": attention_pixmap,
            "AttentionMovieName": dbus.String(""),
            "ToolTip": self.app.tooltip, "ItemIsMenu": dbus.Boolean(True), "Menu": dbus.ObjectPath(MENU_PATH),
        }

    @dbus.service.method(PROPS_IFACE, in_signature="ss", out_signature="v")
    def Get(self, interface, name):
        properties = self.properties()
        if interface != SNI_IFACE or name not in properties:
            raise dbus.exceptions.DBusException("Unknown property")
        return properties[name]

    @dbus.service.method(PROPS_IFACE, in_signature="s", out_signature="a{sv}")
    def GetAll(self, interface):
        return dbus.Dictionary(self.properties() if interface == SNI_IFACE else {}, signature="sv")

    @dbus.service.method(PROPS_IFACE, in_signature="ssv", out_signature="")
    def Set(self, _interface, _name, _value):
        raise dbus.exceptions.DBusException("Properties are read-only")

    @dbus.service.method(SNI_IFACE, in_signature="ii", out_signature="")
    def Activate(self, _x, _y):
        GLib.idle_add(self.app.edit_alarm)

    @dbus.service.method(SNI_IFACE, in_signature="ii", out_signature="")
    def SecondaryActivate(self, _x, _y):
        GLib.idle_add(self.app.edit_alarm)

    @dbus.service.method(SNI_IFACE, in_signature="ii", out_signature="")
    def ContextMenu(self, _x, _y):
        return

    @dbus.service.method(SNI_IFACE, in_signature="ii", out_signature="")
    def Scroll(self, _delta, _orientation):
        return

    @dbus.service.signal(SNI_IFACE, signature="")
    def NewToolTip(self): return

    @dbus.service.signal(SNI_IFACE, signature="")
    def NewIcon(self): return

    @dbus.service.signal(SNI_IFACE, signature="")
    def NewAttentionIcon(self): return

    @dbus.service.signal(SNI_IFACE, signature="s")
    def NewStatus(self, _status): return


class TrayApp:
    def __init__(self, bus, bus_name):
        self.revision = 1
        self.config = None
        self.quit_requested = False
        self.ringing = False
        self.blink_red = False
        self.icon_name = NORMAL_ICON_NAME
        self.icon_pixmap = NORMAL_ICON_PIXMAP
        self.indicator_status = "Active"
        self._shutting_down = False
        self.status_text = "Loading alarm…"
        self.menu_state = self.status_text
        self.menu_schedule = ""
        self.tooltip = tooltip("Finnish Alarm Clock", self.status_text)
        self.menu = AlarmMenu(self, bus_name)
        self.item = StatusNotifierItem(self, bus, bus_name)
        self.refresh()
        GLib.timeout_add(600, self.refresh_ring_indicator)

    def refresh_ring_indicator(self):
        ringing = scheduled_alarm_active() or test_alarm_active()
        changed_state = ringing != self.ringing
        self.ringing = ringing
        next_red = (not self.blink_red) if ringing else False
        changed_icon = next_red != self.blink_red
        self.blink_red = next_red
        next_icon = RINGING_ICON_NAME if self.blink_red else NORMAL_ICON_NAME
        if next_icon != self.icon_name:
            self.icon_name = next_icon
            self.icon_pixmap = RINGING_ICON_PIXMAP if self.blink_red else NORMAL_ICON_PIXMAP
            changed_icon = True
        next_status = "NeedsAttention" if ringing else "Active"
        if next_status != self.indicator_status:
            self.indicator_status = next_status
            self.item.NewStatus(self.indicator_status)
        if changed_icon:
            self.item.NewIcon()
            self.item.NewAttentionIcon()
        return True

    def refresh(self):
        self.config = alarm_config()
        if not self.config:
            self.status_text = "No alarm configured"
            self.menu_state = "No alarm set"
            self.menu_schedule = "Choose a time in Change alarm…"
            body = "Set an alarm in Europe/Helsinki time."
        else:
            state = "On" if self.config.get("enabled", True) else "Off"
            raw_days = self.config.get("days", [])
            days = raw_days if isinstance(raw_days, (list, tuple)) else []
            day_names = [DAY_LABELS.get(day, day) for day in days]
            if len(day_names) <= 1:
                day_text = day_names[0] if day_names else "No days selected"
            elif len(day_names) == 2:
                day_text = " and ".join(day_names)
            else:
                day_text = ", ".join(day_names[:-1]) + f", and {day_names[-1]}"
            duration = self._duration_text(self.config.get("duration_seconds", 300))
            self.menu_state = f"Alarm {state.lower()}"
            self.menu_schedule = f"{day_text} at {self.config.get('time', '?')} · Rings for {duration}"
            if state == "Off":
                self.menu_schedule += " · Will not ring"
            self.status_text = f"Alarm {state}: {self.config.get('time', '?')} ({day_text}; {duration})"
            body = self.status_text + "\nFinnish time (Europe/Helsinki)"
        self.tooltip = tooltip("Finnish Alarm Clock", body)
        self.revision += 1
        self.item.NewToolTip()
        self.menu.LayoutUpdated(dbus.UInt32(self.revision), dbus.Int32(0))
        return True

    def command(self, *args, wait=True):
        try:
            process = subprocess.Popen([str(BACKEND), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            if not wait:
                return True, ""
            out, err = process.communicate()
            return process.returncode == 0, (out or err).strip()
        except OSError as error:
            return False, str(error)

    def shutdown(self):
        """Silence an active alarm/test without changing the future schedule."""
        if self._shutting_down:
            return
        self._shutting_down = True
        if self.ringing or scheduled_alarm_active() or test_alarm_active():
            self.command("stop")

    def quit(self):
        self.quit_requested = True
        self.shutdown()
        Gtk.main_quit()

    def dialog(self, *args):
        return subprocess.run([KDIALOG, *args], text=True, capture_output=True, check=False)

    @staticmethod
    def _config_values(config):
        """Return safe editor defaults even if an old config was hand-edited."""
        config = config or {}
        try:
            hour, minute = str(config.get("time", "07:00")).split(":", 1)
            hour, minute = int(hour), int(minute)
            if not 0 <= hour <= 23 or not 0 <= minute <= 59:
                raise ValueError
        except (TypeError, ValueError):
            hour, minute = 7, 0
        raw_days = config.get("days", [])
        days = {day for day in raw_days if day in ORDERED_DAYS} if isinstance(raw_days, (list, tuple, set)) else set()
        if not days:
            days = set(ORDERED_DAYS)
        try:
            duration = int(config.get("duration_seconds", 300))
        except (TypeError, ValueError):
            duration = 300
        return hour, minute, days, max(10, min(3600, duration)), bool(config.get("enabled", True))

    @staticmethod
    def _set_days(day_buttons, selected):
        for day, button in day_buttons.items():
            button.set_active(day in selected)

    @staticmethod
    def _duration_text(value):
        try:
            seconds = int(value)
        except (TypeError, ValueError):
            return "5 min"
        return f"{seconds // 60} min" if seconds % 60 == 0 else f"{seconds} sec"

    @staticmethod
    def _output_two_digits(spin):
        """Keep the time fields unambiguous, including values below ten."""
        spin.set_text(f"{spin.get_value_as_int():02d}")
        return True

    @staticmethod
    def _set_day_style(button):
        context = button.get_style_context()
        if button.get_active():
            context.add_class("selected-day")
        else:
            context.remove_class("selected-day")

    @staticmethod
    def _install_editor_css():
        """Local visual hierarchy for the alarm editor, without global theme changes."""
        provider = Gtk.CssProvider()
        provider.load_from_data(b"""
            .alarm-subtitle { font-size: 14px; opacity: .8; }
            .section-title { font-weight: bold; font-size: 15px; }
            .alarm-time entry { font-size: 30px; font-weight: bold; padding: 8px 12px; }
            .time-separator { font-size: 30px; font-weight: bold; }
            .touch-button { min-height: 44px; padding: 8px 12px; }
            .touch-spin { min-height: 52px; }
            .touch-spin button { min-width: 48px; min-height: 48px; padding: 0; }
            .touch-spin entry { min-height: 48px; }
            switch.touch-switch { min-width: 72px; min-height: 44px; }
            switch.touch-switch slider { min-width: 36px; min-height: 36px; }
            .day-toggle { min-width: 56px; min-height: 44px; padding: 8px 10px; }
            .selected-day { background-image: none; background-color: #1976d2; color: #ffffff; font-weight: bold; }
            .selected-day label { color: #ffffff; }
            button.primary-action { background-image: none; background-color: #1976d2; color: #ffffff; font-weight: bold; min-height: 44px; padding: 8px 16px; }
            button.primary-action label { color: #ffffff; }
            button.danger-action { background-image: none; background-color: #b3261e; color: #ffffff; font-weight: bold; }
            button.danger-action label { color: #ffffff; }
            .sound-action { min-height: 44px; padding: 8px 14px; }
            .enabled-state { font-size: 16px; font-weight: bold; }
            .editor-feedback { min-height: 20px; }
        """)
        screen = Gdk.Screen.get_default()
        if screen:
            Gtk.StyleContext.add_provider_for_screen(screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def edit_alarm(self):
        """Open a plain-language, mouse-and-keyboard friendly alarm editor."""
        hour, minute, selected_days, duration, enabled = self._config_values(self.config)
        self._install_editor_css()
        dialog = Gtk.Dialog(title="Finnish Alarm Clock", flags=Gtk.DialogFlags.MODAL)
        if ALARM_ICON.is_file():
            dialog.set_icon_from_file(str(ALARM_ICON))
        else:
            dialog.set_icon_name("kalarm")
        dialog.set_resizable(False)
        dialog.set_default_size(680, 560)
        dialog.set_border_width(12)
        cancel_button = dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        cancel_button.get_style_context().add_class("touch-button")
        save_button = dialog.add_button("Save alarm", Gtk.ResponseType.OK)
        save_button.get_style_context().add_class("suggested-action")
        save_button.get_style_context().add_class("primary-action")
        dialog.set_default_response(Gtk.ResponseType.OK)

        content = dialog.get_content_area()
        content.set_spacing(14)

        subtitle = Gtk.Label(label="Set a time in Finland time.", xalign=0)
        subtitle.set_tooltip_text("All alarm times use the Europe/Helsinki timezone.")
        subtitle.get_style_context().add_class("alarm-subtitle")
        content.pack_start(subtitle, False, False, 0)

        time_label = Gtk.Label(label="What time?", xalign=0)
        time_label.get_style_context().add_class("section-title")
        content.pack_start(time_label, False, False, 0)
        time_box = Gtk.Box(spacing=10, halign=Gtk.Align.CENTER)
        time_box.get_style_context().add_class("alarm-time")
        hour_spin = Gtk.SpinButton.new_with_range(0, 23, 1)
        hour_spin.get_style_context().add_class("touch-spin")
        hour_spin.set_value(hour)
        hour_spin.set_numeric(True)
        hour_spin.set_width_chars(2)
        hour_spin.connect("output", self._output_two_digits)
        self._output_two_digits(hour_spin)
        minute_spin = Gtk.SpinButton.new_with_range(0, 59, 1)
        minute_spin.get_style_context().add_class("touch-spin")
        minute_spin.set_value(minute)
        minute_spin.set_numeric(True)
        minute_spin.set_width_chars(2)
        minute_spin.connect("output", self._output_two_digits)
        self._output_two_digits(minute_spin)
        separator = Gtk.Label(label=":")
        separator.get_style_context().add_class("time-separator")
        time_box.pack_start(hour_spin, False, False, 0)
        time_box.pack_start(separator, False, False, 0)
        time_box.pack_start(minute_spin, False, False, 0)
        content.pack_start(time_box, False, False, 0)

        state_box = Gtk.Box(spacing=10)
        enabled_switch = Gtk.Switch()
        enabled_switch.get_style_context().add_class("touch-switch")
        enabled_switch.set_size_request(72, 44)
        enabled_switch.set_active(enabled)
        enabled_switch.set_tooltip_text("Turn the alarm on or off")
        enabled_state = Gtk.Label(xalign=0)
        enabled_state.get_style_context().add_class("enabled-state")

        def update_enabled_state(switch, *_args):
            enabled_state.set_text("ON — Alarm will ring" if switch.get_active() else "OFF — Alarm will not ring")

        enabled_switch.connect("notify::active", update_enabled_state)
        update_enabled_state(enabled_switch)
        state_box.pack_start(enabled_switch, False, False, 0)
        state_box.pack_start(enabled_state, False, False, 0)
        content.pack_start(state_box, False, False, 0)

        days_label = Gtk.Label(label="Which days?", xalign=0)
        days_label.get_style_context().add_class("section-title")
        content.pack_start(days_label, False, False, 0)
        presets = Gtk.Box(spacing=6)
        content.pack_start(presets, False, False, 0)
        days_box = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER)
        content.pack_start(days_box, False, False, 0)
        day_buttons = {}
        for day in ORDERED_DAYS:
            button = Gtk.ToggleButton(label=day)
            button.get_style_context().add_class("day-toggle")
            button.set_active(day in selected_days)
            button.set_tooltip_text(f"Ring every {day}")
            button.connect("toggled", lambda changed: self._set_day_style(changed))
            self._set_day_style(button)
            day_buttons[day] = button
            days_box.pack_start(button, False, False, 0)
        for label, day_set in (("Every day", set(ORDERED_DAYS)), ("Weekdays", WEEKDAYS), ("Weekends", WEEKENDS)):
            button = Gtk.Button(label=label)
            button.get_style_context().add_class("touch-button")
            button.connect("clicked", lambda _button, days=day_set: self._set_days(day_buttons, days))
            presets.pack_start(button, True, True, 0)

        duration_box = Gtk.Box(spacing=10)
        duration_label = Gtk.Label(label="How long?", xalign=0)
        duration_label.get_style_context().add_class("section-title")
        duration_spin = Gtk.SpinButton.new_with_range(1, 60, 1)
        duration_spin.get_style_context().add_class("touch-spin")
        duration_spin.set_value(max(1, min(60, round(duration / 60))))
        duration_spin.set_numeric(True)
        duration_box.pack_start(duration_label, False, False, 0)
        duration_box.pack_start(duration_spin, False, False, 0)
        duration_box.pack_start(Gtk.Label(label="minutes", xalign=0), False, False, 0)
        content.pack_start(duration_box, False, False, 0)

        sound_box = Gtk.Box(spacing=8)
        test_button = Gtk.Button(label="Test sound — 4 seconds")
        test_button.set_tooltip_text("Play a short test sound")
        test_button.get_style_context().add_class("sound-action")
        stop_button = Gtk.Button(label="Stop sound")
        stop_button.set_tooltip_text("Stop an alarm or test sound now")
        stop_button.get_style_context().add_class("sound-action")
        stop_button.get_style_context().add_class("danger-action")
        feedback = Gtk.Label(xalign=0)
        feedback.get_style_context().add_class("editor-feedback")

        def run_test(_button):
            ok, output = self.command("test")
            feedback.set_text("Test sound is playing. Press Stop sound to end it." if ok else output or "Could not start the test sound.")

        def stop_sound(_button):
            ok, output = self.command("stop")
            feedback.set_text("Sound stopped." if ok else output or "Could not stop the sound.")

        test_button.connect("clicked", run_test)
        stop_button.connect("clicked", stop_sound)
        sound_box.pack_start(test_button, False, False, 0)
        sound_box.pack_start(stop_button, False, False, 0)
        sound_box.pack_start(feedback, True, True, 0)
        content.pack_start(sound_box, False, False, 0)
        dialog.show_all()
        response = dialog.run()
        if self.quit_requested:
            dialog.destroy()
            self.shutdown()
            # `Dialog.run()` owns a nested GTK loop.  Quit that loop first,
            # then quit the tray's outer loop once this callback unwinds.
            GLib.idle_add(Gtk.main_quit)
            return False
        if response == Gtk.ResponseType.OK:
            days = [day for day in ORDERED_DAYS if day_buttons[day].get_active()]
            if not days:
                dialog.destroy()
                self.dialog("--error", "Select at least one day.", "--title", "Finnish Alarm Clock")
                return False
            time_value = f"{hour_spin.get_value_as_int():02d}:{minute_spin.get_value_as_int():02d}"
            duration_seconds = duration_spin.get_value_as_int() * 60
            ok, output = self.command("set", time_value, ",".join(days), "--duration", str(duration_seconds))
            if ok and not enabled_switch.get_active():
                ok, output = self.command("off")
            dialog.destroy()
            self.refresh()
            self.dialog("--msgbox" if ok else "--error", output or ("Alarm updated." if ok else "Could not update alarm."), "--title", "Finnish Alarm Clock")
        else:
            dialog.destroy()
        return False

    def menu_action(self, item_id):
        if item_id == 3: return self.edit_alarm()
        if item_id == 4:
            if self.config and self.config.get("enabled", True):
                confirmation = self.dialog(
                    "--warningyesno",
                    "Turn alarm off?\n\nNo future alarms will ring until you turn it on again.",
                    "--title", "Finnish Alarm Clock",
                )
                if confirmation.returncode:
                    return False
            ok, output = self.command("off" if self.config and self.config.get("enabled", True) else "on")
            self.refresh()
            if not ok: self.dialog("--error", output, "--title", "Finnish Alarm Clock")
        elif item_id == 5:
            ok, output = self.command("test")
            if not ok: self.dialog("--error", output, "--title", "Finnish Alarm Clock")
        elif item_id == 6:
            self.command("stop")
        elif item_id == 8:
            self.dialog("--textbox", str(README), "--title", "Finnish Alarm Clock help")
        elif item_id == 9:
            self.quit()
        return False


def main() -> int:
    if ALARM_ICON.is_file():
        Gtk.Window.set_default_icon_from_file(str(ALARM_ICON))
    else:
        Gtk.Window.set_default_icon_name("kalarm")
    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
    bus = dbus.SessionBus()
    try:
        bus_name = dbus.service.BusName(APP_BUS, bus=bus, do_not_queue=True)
    except dbus.exceptions.NameExistsException:
        return 0
    app = TrayApp(bus, bus_name)
    previous_signals = {signal.SIGINT: signal.getsignal(signal.SIGINT), signal.SIGTERM: signal.getsignal(signal.SIGTERM)}

    def quit_from_signal(_signum, _frame):
        GLib.idle_add(app.quit)

    signal.signal(signal.SIGINT, quit_from_signal)
    signal.signal(signal.SIGTERM, quit_from_signal)
    try:
        Gtk.main()
    finally:
        app.shutdown()
        for signum, previous in previous_signals.items():
            signal.signal(signum, previous)
        del app
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
