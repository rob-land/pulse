# monitor.py - the actual probes
#
# Checks run on a small thread pool; results come back to the main loop
# via GLib.idle_add. Two check kinds:
#
#   http  - GET the URL, compare status code (optional auth header from
#           libsecret, optional TLS verification bypass for self-signed
#           homelab certs)
#   tcp   - plain connect() to host:port
#
# No ICMP: raw sockets aren't available inside the Flatpak sandbox, and a
# TCP connect to the service you actually care about is a better liveness
# signal anyway.

import socket
import ssl
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from gi.repository import GLib

from . import secrets

TIMEOUT = 10  # seconds

_pool = ThreadPoolExecutor(max_workers=6, thread_name_prefix="pulse-check")


class CheckResult:
    __slots__ = ("ok", "latency_ms", "detail")

    def __init__(self, ok, latency_ms, detail):
        self.ok = ok
        self.latency_ms = latency_ms
        self.detail = detail


def _check_http(target, expected_status, ignore_tls, auth_header):
    ctx = ssl.create_default_context()
    if ignore_tls:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE

    req = urllib.request.Request(target, method="GET")
    req.add_header("User-Agent", "land.rob.Pulse")
    if auth_header and ":" in auth_header:
        k, v = auth_header.split(":", 1)
        req.add_header(k.strip(), v.strip())

    start = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT, context=ctx) as resp:
            ms = int((time.monotonic() - start) * 1000)
            ok = resp.status == expected_status
            detail = f"HTTP {resp.status}"
            return CheckResult(ok, ms, detail)
    except urllib.error.HTTPError as e:
        ms = int((time.monotonic() - start) * 1000)
        return CheckResult(e.code == expected_status, ms, f"HTTP {e.code}")
    except Exception as e:
        ms = int((time.monotonic() - start) * 1000)
        return CheckResult(False, ms, type(e).__name__)


def _check_tcp(host, port):
    start = time.monotonic()
    try:
        with socket.create_connection((host, port), timeout=TIMEOUT):
            ms = int((time.monotonic() - start) * 1000)
            return CheckResult(True, ms, f"tcp/{port} open")
    except Exception as e:
        ms = int((time.monotonic() - start) * 1000)
        return CheckResult(False, ms, type(e).__name__)


def _run(service_row, callback):
    kind = service_row["kind"]
    try:
        if kind == "http":
            auth = None
            if service_row["has_auth"]:
                auth = secrets.lookup(service_row["id"])
            result = _check_http(
                service_row["target"],
                service_row["expected_status"] or 200,
                bool(service_row["ignore_tls"]),
                auth,
            )
        else:
            result = _check_tcp(service_row["target"], service_row["port"] or 80)
    except Exception as e:  # belt and suspenders; never lose a callback
        result = CheckResult(False, None, type(e).__name__)
    GLib.idle_add(callback, service_row["id"], result)


def check_async(service_row, callback):
    """Probe one service off-thread; callback(service_id, CheckResult)
    runs on the main loop."""
    _pool.submit(_run, service_row, callback)
