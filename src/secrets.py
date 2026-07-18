# secrets.py - optional auth headers, kept in the keyring via libsecret
#
# One secret per service, keyed by service id. The stored value is a full
# header line, e.g. "Authorization: Bearer <token>" or "X-Api-Key: <key>",
# so it works with Jellyfin, Paperless-ngx, Miniflux, whatever.

import gi

gi.require_version("Secret", "1")
from gi.repository import Secret

SCHEMA = Secret.Schema.new(
    "land.rob.Pulse",
    Secret.SchemaFlags.NONE,
    {"service-id": Secret.SchemaAttributeType.INTEGER},
)


def store(service_id, header_line):
    Secret.password_store_sync(
        SCHEMA,
        {"service-id": service_id},
        Secret.COLLECTION_DEFAULT,
        f"Pulse auth header (service {service_id})",
        header_line,
        None,
    )


def lookup(service_id):
    return Secret.password_lookup_sync(SCHEMA, {"service-id": service_id}, None)


def clear(service_id):
    Secret.password_clear_sync(SCHEMA, {"service-id": service_id}, None)
