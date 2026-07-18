# edit_dialog.py - add/edit a service
#
# Adw.Dialog so it presents as a bottom sheet on Phosh and a centered
# dialog on desktop. UI built in code (no .ui files in this one; the
# form is small enough that Blueprint would be ceremony).

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from . import secrets

KINDS = ["http", "tcp"]


class EditDialog(Adw.Dialog):
    def __init__(self, store, service_row=None, on_saved=None, on_deleted=None):
        super().__init__()
        self._store = store
        self._row = service_row
        self._on_saved = on_saved
        self._on_deleted = on_deleted

        editing = service_row is not None
        self.set_title("Edit Service" if editing else "Add Service")
        self.set_content_width(420)

        tv = Adw.ToolbarView()
        header = Adw.HeaderBar()
        tv.add_top_bar(header)

        save = Gtk.Button(label="Save", css_classes=["suggested-action"])
        save.connect("clicked", self._save)
        header.pack_end(save)

        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup()
        page.add(group)

        self.name_row = Adw.EntryRow(title="Name")
        group.add(self.name_row)

        self.kind_row = Adw.ComboRow(
            title="Check type",
            model=Gtk.StringList.new(["HTTP(S)", "TCP port"]),
        )
        self.kind_row.connect("notify::selected", self._kind_changed)
        group.add(self.kind_row)

        self.target_row = Adw.EntryRow(title="URL")
        group.add(self.target_row)

        self.port_row = Adw.SpinRow.new_with_range(1, 65535, 1)
        self.port_row.set_title("Port")
        self.port_row.set_value(443)
        group.add(self.port_row)

        self.status_row = Adw.SpinRow.new_with_range(100, 599, 1)
        self.status_row.set_title("Expected status")
        self.status_row.set_value(200)
        group.add(self.status_row)

        self.tls_row = Adw.SwitchRow(
            title="Ignore TLS errors",
            subtitle="For self-signed certificates",
        )
        group.add(self.tls_row)

        self.auth_row = Adw.PasswordEntryRow(title="Auth header (optional)")
        self.auth_row.set_tooltip_text(
            "Full header line, e.g. Authorization: Bearer …"
        )
        group.add(self.auth_row)

        if editing:
            danger = Adw.PreferencesGroup()
            page.add(danger)
            delete = Gtk.Button(
                label="Remove Service",
                css_classes=["destructive-action"],
                halign=Gtk.Align.CENTER,
                margin_top=12,
            )
            delete.connect("clicked", self._delete)
            danger.add(delete)

        tv.set_content(page)
        self.set_child(tv)

        if editing:
            self.name_row.set_text(service_row["name"])
            self.kind_row.set_selected(KINDS.index(service_row["kind"]))
            self.target_row.set_text(service_row["target"])
            if service_row["port"]:
                self.port_row.set_value(service_row["port"])
            self.status_row.set_value(service_row["expected_status"] or 200)
            self.tls_row.set_active(bool(service_row["ignore_tls"]))
            if service_row["has_auth"]:
                existing = secrets.lookup(service_row["id"])
                if existing:
                    self.auth_row.set_text(existing)

        self._kind_changed(self.kind_row, None)

    def _kind_changed(self, row, _pspec):
        is_http = row.get_selected() == 0
        self.target_row.set_title("URL" if is_http else "Host")
        self.port_row.set_visible(not is_http)
        self.status_row.set_visible(is_http)
        self.tls_row.set_visible(is_http)
        self.auth_row.set_visible(is_http)

    def _save(self, _btn):
        name = self.name_row.get_text().strip()
        target = self.target_row.get_text().strip()
        if not name or not target:
            return

        kind = KINDS[self.kind_row.get_selected()]
        port = int(self.port_row.get_value()) if kind == "tcp" else None
        status = int(self.status_row.get_value()) if kind == "http" else None
        ignore_tls = self.tls_row.get_active() if kind == "http" else False
        auth = self.auth_row.get_text().strip() if kind == "http" else ""
        has_auth = bool(auth)

        if kind == "http" and not target.startswith(("http://", "https://")):
            target = "https://" + target

        if self._row is None:
            sid = self._store.add_service(
                name, kind, target, port, status, ignore_tls, has_auth
            )
        else:
            sid = self._row["id"]
            self._store.update_service(
                sid, name, kind, target, port, status, ignore_tls, has_auth
            )

        if has_auth:
            secrets.store(sid, auth)
        elif self._row is not None and self._row["has_auth"]:
            secrets.clear(sid)

        self.close()
        if self._on_saved:
            self._on_saved(sid)

    def _delete(self, _btn):
        sid = self._row["id"]
        if self._row["has_auth"]:
            secrets.clear(sid)
        self._store.delete_service(sid)
        self.close()
        if self._on_deleted:
            self._on_deleted(sid)
