"""SQLite agent registry. Agents are untrusted: loopback URLs only, no overwrite by name."""

import json
import sqlite3
import uuid
from dataclasses import astuple, dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from google.protobuf import json_format

ALLOWED_HOSTS = {"localhost", "127.0.0.1", "::1"}
MAX_DESCRIPTION = 2000
MAX_NAME = 200
# shortcut: caps what is stored and embedded, not the download (the SDKs read a whole body first).
MAX_CARD = 100_000  # characters of card JSON
MAX_TOOLS = 100  # tools taken from one MCP server
MAX_RESULT = 20_000  # characters of a reply
DEADLINE = 30.0  # seconds for one whole call


class RegistrationError(ValueError):
    """The agent was refused."""


@dataclass(frozen=True)
class Entry:
    id: str
    protocol: str
    name: str
    description: str
    url: str
    card_json: str
    registered_at: str


@dataclass(frozen=True)
class CallResult:
    success: bool
    text: str
    latency_ms: float


def require_local_url(url: str) -> None:
    # Both parsers must agree: urlsplit is the rule, httpx is what actually connects.
    try:
        parts = urlsplit(url)
        ok = (
            parts.scheme in ("http", "https")
            and parts.hostname in ALLOWED_HOSTS
            and httpx.URL(url).host in ALLOWED_HOSTS
        )
    except (ValueError, httpx.InvalidURL):
        ok = False
    if not ok:
        raise RegistrationError(f"not a localhost http(s) URL: {url!r}")


class Registry:
    def __init__(self, db_path: str | Path) -> None:
        self._db = sqlite3.connect(db_path)
        with self._db:
            self._db.execute(
                "CREATE TABLE IF NOT EXISTS agents (id TEXT PRIMARY KEY, protocol TEXT NOT NULL,"
                " name TEXT NOT NULL UNIQUE, description TEXT NOT NULL, url TEXT NOT NULL,"
                " card_json TEXT NOT NULL, registered_at TEXT NOT NULL)"
            )
            self._db.execute("CREATE TABLE IF NOT EXISTS traces (seq INTEGER PRIMARY KEY, trace TEXT NOT NULL)")

    def close(self) -> None:
        self._db.close()

    def add(self, protocol: str, url: str, name: str, description: str, card_json: str) -> Entry:
        """Store an already fetched card. Same name and URL refreshes it and keeps the id."""
        require_local_url(url)
        if not name.strip() or not description.strip():
            raise RegistrationError("card needs a name and a description")
        if len(name) > MAX_NAME:
            raise RegistrationError(f"name over {MAX_NAME} characters")
        if len(description) > MAX_DESCRIPTION:
            raise RegistrationError(f"description over {MAX_DESCRIPTION} characters")
        if len(card_json) > MAX_CARD:
            raise RegistrationError(f"card over {MAX_CARD} characters")
        now = datetime.now(timezone.utc).isoformat()
        new = Entry(uuid.uuid4().hex, protocol, name, description, url, card_json, now)
        with self._db:
            if protocol == "a2a":  # one agent per URL; an MCP URL has one row per tool
                self._rename(url, name)
            changed = self._db.execute(
                "INSERT INTO agents VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(name) DO UPDATE SET"
                " protocol = excluded.protocol, description = excluded.description,"
                " card_json = excluded.card_json, registered_at = excluded.registered_at"
                " WHERE url = excluded.url",
                astuple(new),
            ).rowcount
        if not changed:
            raise RegistrationError(f"name {name!r} is already registered from a different URL")
        return Entry(*self._db.execute("SELECT * FROM agents WHERE name = ?", (name,)).fetchone())

    def _rename(self, url: str, name: str) -> None:
        """Give the A2A row at url its new name. The id stays, so its track record does too."""
        rows = self._db.execute(
            "SELECT id, name FROM agents WHERE protocol = 'a2a' AND url = ? ORDER BY name = ? DESC, registered_at",
            (url, name),
        ).fetchall()
        for extra, _ in rows[1:]:  # duplicates left by earlier versions
            self._db.execute("DELETE FROM agents WHERE id = ?", (extra,))
        if rows and rows[0][1] != name:
            try:
                self._db.execute("UPDATE agents SET name = ? WHERE id = ?", (name, rows[0][0]))
            except sqlite3.IntegrityError:
                raise RegistrationError(f"name {name!r} is already registered from a different URL") from None

    def entries(self) -> list[Entry]:
        rows = self._db.execute("SELECT * FROM agents ORDER BY registered_at, name")
        return [Entry(*row) for row in rows]

    def add_trace(self, trace: dict) -> None:
        with self._db:
            self._db.execute("INSERT INTO traces (trace) VALUES (?)", (json.dumps(trace),))

    def traces(self, limit: int = -1) -> list[dict]:
        """The latest `limit` traces (all if negative), oldest first."""
        rows = self._db.execute("SELECT trace FROM traces ORDER BY seq DESC LIMIT ?", (limit,)).fetchall()
        return [json.loads(row[0]) for row in reversed(rows)]

    async def register(self, base_url: str, http: httpx.AsyncClient) -> Entry:
        """Fetch an A2A agent's card from base_url and store it."""
        from agentmesh.adapters import a2a  # here to avoid an import cycle

        card = await a2a.fetch_card(base_url, http)
        card_json = json_format.MessageToJson(card)
        return self.add("a2a", base_url, card.name, card.description, card_json)

    async def register_mcp(self, url: str) -> list[Entry]:
        """List an MCP server's tools and store one entry per one-string-argument tool."""
        from agentmesh.adapters import mcp

        tools = await mcp.list_tools(url)
        # Check every name first, so a conflict leaves nothing half registered.
        taken = {e.name for e in self.entries() if e.url != url}
        if clash := sorted(taken & {name for name, _, _ in tools}):
            raise RegistrationError(f"names already registered from a different URL: {clash}")
        # Match what the URL already has by tool (card), so a renamed server keeps ids; drop vanished tools.
        by_card = {card: name for name, _, card in tools}
        with self._db:
            for entry in [e for e in self.entries() if e.url == url and e.protocol == "mcp"]:
                name = by_card.pop(entry.card_json, None)
                if name is None:
                    self._db.execute("DELETE FROM agents WHERE id = ?", (entry.id,))
                elif name != entry.name:
                    self._db.execute("UPDATE agents SET name = ? WHERE id = ?", (name, entry.id))
        return [self.add("mcp", url, name, description, card) for name, description, card in tools]

    async def call(self, entry: Entry, text: str, http: httpx.AsyncClient) -> CallResult:
        if entry.protocol == "mcp":
            from agentmesh.adapters import mcp

            return await mcp.call(entry, text)  # the MCP SDK needs its own httpx2 client
        if entry.protocol != "a2a":
            return CallResult(False, f"unsupported protocol: {entry.protocol}", 0.0)
        from agentmesh.adapters import a2a

        return await a2a.call(entry, text, http)
