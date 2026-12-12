"""The address of the tool's own PostgreSQL database, as the Chest gives it
to a server tool whose chest.json declares "capabilities": ["database"]:
postgres://<user>:<password>@127.0.0.1:<port>/<database>?sslmode=disable,
where the port is the tool's launcher, which relays each connection to the
Chest (the container has no network). Hand it to a PostgreSQL client; the
SDK carries none. PGHOST, PGPORT, PGUSER, PGPASSWORD and PGDATABASE say the
same for a client that reads them.

Its user is the tool's role (t_<tool>), or, in the preview of a draft
Perseus Code builds, the draft's (pb_<project>: its own empty database)."""

from __future__ import annotations

import os
import re
import urllib.parse

from .errors import CapabilityNotGranted

_ROLE = re.compile(r"t_[a-z][a-z0-9_]{0,47}|pb_[a-z2-7]{26}")


def database_url() -> str:
    """The address of the tool's database. Raises CapabilityNotGranted when
    the Chest gave none: the version does not declare it, or a DATABASE_URL
    of the tool's own is not the Chest's. The value is a secret: never log
    it, never send it to a browser."""
    value = os.environ.get("DATABASE_URL", "")
    if value == "" or len(value) > 1024:
        raise CapabilityNotGranted("database")
    try:
        url = urllib.parse.urlsplit(value)
        port = url.port
    except ValueError:
        raise CapabilityNotGranted("database") from None
    user = url.username or ""
    if url.scheme != "postgres" or url.hostname != "127.0.0.1" or port is None or port < 1 or not _ROLE.fullmatch(user) or url.path != "/" + user or not url.password or url.query != "sslmode=disable" or url.fragment != "":
        raise CapabilityNotGranted("database")
    return value
