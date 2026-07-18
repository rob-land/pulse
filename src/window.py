# window.py - the one window
#
# A ToolbarView + ListBox of ActionRows, sized to work on Phosh without
# any special casing (single column, boxed list, everything reachable
# with a thumb). Status dot on the left, latency + uptime in the
# subtitle, tap a row to edit.

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk

from . import monitor
from .edit_dialog import EditDialog

CSS = """
.pulse-dot { font-size: 18px; }
.pulse-up { color: @success_color; }
.pulse-down { color: @error_color; }
.pulse-unknown { color: alpha(@window_fg_color, 0.4); }
"""


class PulseWindow(Adw.ApplicationWindow):
    def __init__(self, app, store):
        super().__init__(application=app, title="Pulse")
        self.set_default_size(420, 640)
        self._store = store
        self._rows = {}       # service_id -> Adw.ActionRow
        self._dots = {}       # service_id -> Gtk.Label
        self._last_ok = {}    # service_id -> bool|None (for transitions)
        self._timer_id = None

        provider = Gtk.CssProvider()
        provider.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(
            self.get_display(), provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

        self._settings = Gio.Settings.new("land.rob.Pulse")

        tv = Adw.ToolbarView()
        header = Adw.HeaderBar()
        tv.add_top_bar(header)

        add_btn = Gtk.Button(icon_name="list-add-symbolic",
                             tooltip_text="Add service")
        add_btn.connect("clicked", lambda *_: self._open_editor(None))
        header.pack_start(add_btn)

        refresh_btn = Gtk.Button(icon_name="view-refresh-symbolic",
                                 tooltip_text="Check now")
        refresh_btn.connect("clicked", lambda *_: self.refresh_all())
        header.pack_end(refresh_btn)

        menu = Gio.Menu()
        menu.append("About Pulse", "app.about")
        menu_btn = Gtk.MenuButton(icon_name="open-menu-symbolic",
                                  menu_model=menu)
        header.pack_end(menu_btn)

        self._stack = Gtk.Stack()

        self._empty = Adw.StatusPage(
            icon_name="network-transmit-receive-symbolic",
            title="No Services Yet",
            description="Add the things you self-host and Pulse will "
                        "keep an eye on them.",
        )
        empty_btn = Gtk.Button(label="Add a Service",
                               css_classes=["suggested-action", "pill"],
                               halign=Gtk.Align.CENTER)
        empty_btn.connect("clicked", lambda *_: self._open_editor(None))
        self._empty.set_child(empty_btn)
        self._stack.add_named(self._empty, "empty")

        self._list = Gtk.ListBox(css_classes=["boxed-list"],
                                 selection_mode=Gtk.SelectionMode.NONE,
                                 valign=Gtk.Align.START)
        self._list.connect("row-activated", self._row_activated)
        clamp = Adw.Clamp(child=self._list, maximum_size=560,
                          margin_top=18, margin_bottom=18,
                          margin_start=12, margin_end=12)
        scroller = Gtk.ScrolledWindow(child=clamp,
                                      hscrollbar_policy=Gtk.PolicyType.NEVER)
        self._stack.add_named(scroller, "list")

        tv.set_content(self._stack)
        self.set_content(tv)

        self.rebuild()
        self.refresh_all()
        self._arm_timer()
        self._settings.connect("changed::refresh-interval",
                               lambda *_: self._arm_timer())

    # -- list construction ------------------------------------------------

    def rebuild(self):
        self._list.remove_all()
        self._rows.clear()
        self._dots.clear()
        services = self._store.services()
        self._stack.set_visible_child_name("list" if services else "empty")
        for svc in services:
            self._add_row(svc)

    def _add_row(self, svc):
        row = Adw.ActionRow(title=svc["name"], activatable=True)
        row.service_id = svc["id"]

        dot = Gtk.Label(label="\u25cf",
                        css_classes=["pulse-dot", "pulse-unknown"])
        row.add_prefix(dot)
        row.add_suffix(Gtk.Image(icon_name="go-next-symbolic",
                                 css_classes=["dim-label"]))

        last = self._store.last_result(svc["id"])
        if last is not None:
            self._last_ok[svc["id"]] = bool(last["ok"])
            self._style_row(svc["id"], bool(last["ok"]),
                            last["latency_ms"], last["detail"],
                            row=row, dot=dot)
        else:
            row.set_subtitle("never checked")

        self._rows[svc["id"]] = row
        self._dots[svc["id"]] = dot
        self._list.append(row)

    def _style_row(self, sid, ok, latency_ms, detail, row=None, dot=None):
        row = row or self._rows.get(sid)
        dot = dot or self._dots.get(sid)
        if row is None or dot is None:
            return
        for c in ("pulse-up", "pulse-down", "pulse-unknown"):
            dot.remove_css_class(c)
        dot.add_css_class("pulse-up" if ok else "pulse-down")

        bits = []
        if ok and latency_ms is not None:
            bits.append(f"{latency_ms} ms")
        if not ok and detail:
            bits.append(detail)
        pct = self._store.uptime_pct(sid)
        if pct is not None:
            bits.append(f"{pct:.0f}% uptime")
        row.set_subtitle(" · ".join(bits))

    # -- checking ---------------------------------------------------------

    def refresh_all(self):
        for svc in self._store.services():
            monitor.check_async(svc, self._on_result)

    def _on_result(self, sid, result):
        self._store.record_result(sid, result.ok, result.latency_ms,
                                  result.detail)
        self._style_row(sid, result.ok, result.latency_ms, result.detail)

        prev = self._last_ok.get(sid)
        if (self._settings.get_boolean("notify-on-down")
                and prev is True and not result.ok):
            svc = self._store.get_service(sid)
            if svc is not None:
                note = Gio.Notification.new(f"{svc['name']} is down")
                note.set_body(result.detail or "Check failed")
                self.get_application().send_notification(f"down-{sid}", note)
        self._last_ok[sid] = result.ok
        return GLib.SOURCE_REMOVE

    def _arm_timer(self):
        if self._timer_id is not None:
            GLib.source_remove(self._timer_id)
        interval = max(30, self._settings.get_uint("refresh-interval"))
        self._timer_id = GLib.timeout_add_seconds(interval, self._tick)

    def _tick(self):
        self.refresh_all()
        return GLib.SOURCE_CONTINUE

    # -- editing ----------------------------------------------------------

    def _row_activated(self, _list, row):
        svc = self._store.get_service(row.service_id)
        if svc is not None:
            self._open_editor(svc)

    def _open_editor(self, svc):
        dlg = EditDialog(
            self._store, svc,
            on_saved=lambda sid: (self.rebuild(), self.refresh_all()),
            on_deleted=lambda sid: self.rebuild(),
        )
        dlg.present(self)
