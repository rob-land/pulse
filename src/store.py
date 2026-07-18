# store.py - SQLite persistence for Pulse
#
# Services + a pruned ring of check results per service, kept in
# $XDG_DATA_HOME/pulse/pulse.db. No ORM, no ceremony.

import os
import sqlite3
import time

from gi.repository import GLib

RESULTS_KEPT = 200  # per service


def _db_path():
    d = os.path.join(GLib.get_user_data_dir(), "pulse")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "pulse.db")


class Store:
    def __init__(self):
        self._con = sqlite3.connect(_db_path())
        self._con.row_factory = sqlite3.Row
        self._con.executescript(
            """
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS services (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'http',   -- 'http' | 'tcp'
                target TEXT NOT NULL,                -- URL for http, host for tcp
                port INTEGER,                        -- tcp only
                expected_status INTEGER DEFAULT 200, -- http only
                ignore_tls INTEGER DEFAULT 0,        -- http only
                has_auth INTEGER DEFAULT 0,          -- header stored in libsecret
                position INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS results (
                service_id INTEGER NOT NULL REFERENCES services(id) ON DELETE CASCADE,
                ts INTEGER NOT NULL,
                ok INTEGER NOT NULL,
                latency_ms INTEGER,
                detail TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_results_svc ON results(service_id, ts);
            """
        )
        self._con.execute("PRAGMA foreign_keys=ON")
        self._con.commit()

    # -- services ---------------------------------------------------------

    def services(self):
        return self._con.execute(
            "SELECT * FROM services ORDER BY position, id"
        ).fetchall()

    def get_service(self, service_id):
        return self._con.execute(
            "SELECT * FROM services WHERE id=?", (service_id,)
        ).fetchone()

    def add_service(self, name, kind, target, port, expected_status,
                    ignore_tls, has_auth):
        cur = self._con.execute(
            """INSERT INTO services
               (name, kind, target, port, expected_status, ignore_tls,
                has_auth, position)
               VALUES (?,?,?,?,?,?,?,
                       COALESCE((SELECT MAX(position)+1 FROM services), 0))""",
            (name, kind, target, port, expected_status,
             int(ignore_tls), int(has_auth)),
        )
        self._con.commit()
        return cur.lastrowid

    def update_service(self, service_id, name, kind, target, port,
                       expected_status, ignore_tls, has_auth):
        self._con.execute(
            """UPDATE services SET name=?, kind=?, target=?, port=?,
               expected_status=?, ignore_tls=?, has_auth=? WHERE id=?""",
            (name, kind, target, port, expected_status,
             int(ignore_tls), int(has_auth), service_id),
        )
        self._con.commit()

    def delete_service(self, service_id):
        self._con.execute("DELETE FROM results WHERE service_id=?", (service_id,))
        self._con.execute("DELETE FROM services WHERE id=?", (service_id,))
        self._con.commit()

    # -- results ----------------------------------------------------------

    def record_result(self, service_id, ok, latency_ms, detail):
        self._con.execute(
            "INSERT INTO results (service_id, ts, ok, latency_ms, detail) "
            "VALUES (?,?,?,?,?)",
            (service_id, int(time.time()), int(ok), latency_ms, detail),
        )
        self._con.execute(
            """DELETE FROM results WHERE service_id=? AND ts NOT IN
               (SELECT ts FROM results WHERE service_id=?
                ORDER BY ts DESC LIMIT ?)""",
            (service_id, service_id, RESULTS_KEPT),
        )
        self._con.commit()

    def last_result(self, service_id):
        return self._con.execute(
            "SELECT * FROM results WHERE service_id=? ORDER BY ts DESC LIMIT 1",
            (service_id,),
        ).fetchone()

    def uptime_pct(self, service_id):
        row = self._con.execute(
            "SELECT COUNT(*) AS n, SUM(ok) AS up FROM results WHERE service_id=?",
            (service_id,),
        ).fetchone()
        if not row or not row["n"]:
            return None
        return 100.0 * (row["up"] or 0) / row["n"]
