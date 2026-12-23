"""Connector plug-in contract.

To add a data source, drop a module in this folder with a class like this; it is found and
listed in the app without any other change:

    @register
    class MyConnector(Connector):
        id = "my_service"
        name = "My service"
        category = "Web"
        description = "What it brings in"
        config_fields = [ConfigField("token", "API token", secret=True)]

        def fetch(self, config, ctx) -> Table:
            return Table(columns=["Date", "Visits"], rows=[["2026-01-01", 10]])

Everything else (type detection, storage, refresh, filters, blends, charts) is shared.
"""

from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass, field
from typing import Any, Callable
from urllib.parse import urljoin, urlparse

import httpx

from app.analytics.types import AnalyticsError, Table
from app.utils.security import _is_blocked

MAX_ROWS = 50_000
MAX_COLUMNS = 100
MAX_BYTES = 15 * 1024 * 1024
MAX_CELL = 2000


@dataclass
class ConfigField:
    key: str
    label: str
    type: str = "text"  # text | textarea | number | select | password
    required: bool = True
    secret: bool = False
    default: Any = ""
    help: str = ""
    options: list[dict] = field(default_factory=list)  # for select: {"value", "label"}
    lookup: bool = False  # the choices come from the connected account

    def view(self) -> dict:
        return {k: getattr(self, k) for k in
                ("key", "label", "type", "required", "secret", "default", "help", "options", "lookup")}


@dataclass
class Context:
    """Who is asking, and how to read the app's own data."""

    db: Any
    user_id: str
    load: Callable[[str], Any] | None = None  # source id -> Dataset (used by blends)


class Connector:
    id = ""
    name = ""
    category = "Other"
    description = ""
    live = False  # True: read at view time. False: imported, then refreshed on a schedule
    config_fields: list[ConfigField] = []

    def fields_for(self, ctx: Context) -> list[ConfigField]:
        """Override when choices depend on the user (for example, the list of websites)."""
        return self.config_fields

    def clean(self, config: dict, ctx: Context) -> dict:
        """Check the settings and keep only the known ones."""
        out = {}
        for f in self.fields_for(ctx):
            value = config.get(f.key, f.default)
            value = value.strip() if isinstance(value, str) else value
            if f.type == "number" and value not in ("", None):
                try:
                    value = int(value)
                except (TypeError, ValueError):
                    raise AnalyticsError(f"{f.label} must be a number")
            if f.required and value in ("", None):
                raise AnalyticsError(f"{f.label} is required")
            if f.type == "select" and value not in ("", None) and value not in [o["value"] for o in f.options]:
                raise AnalyticsError(f"Choose a valid {f.label.lower()}")
            if isinstance(value, str) and len(value) > 20_000:
                raise AnalyticsError(f"{f.label} is too long")
            out[f.key] = value
        return out

    def fetch(self, config: dict, ctx: Context) -> Table:
        raise NotImplementedError

    def view(self, ctx: Context) -> dict:
        return {
            "id": self.id, "name": self.name, "category": self.category, "description": self.description,
            "live": self.live, "fields": [f.view() for f in self.fields_for(ctx)],
        }


REGISTRY: dict[str, Connector] = {}


def register(cls: type[Connector]) -> type[Connector]:
    if not cls.id or cls.id in REGISTRY:
        raise RuntimeError(f"Connector id missing or used twice: {cls.id!r}")
    REGISTRY[cls.id] = cls()
    return cls


def get_connector(connector_id: str) -> Connector:
    if connector_id not in REGISTRY:
        raise AnalyticsError("This type of data source does not exist")
    return REGISTRY[connector_id]


# --------------------------------------------------------------------------- #
# Network safety: connectors take addresses from users, so nothing here may
# reach the server's own network. The checked IP address is also the one used
# for the connection, so a name cannot change its answer in between.
# --------------------------------------------------------------------------- #
def public_ip(host: str, port: int) -> str:
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise AnalyticsError(f"The address {host} was not found")
    addresses = [a[4][0].split("%")[0] for a in found]
    if not addresses or any(_is_blocked(ipaddress.ip_address(a)) for a in addresses):
        raise AnalyticsError("This address is not reachable from the internet, so it cannot be used")
    return addresses[0]


def safe_get(url: str, headers: dict | None = None, transport: httpx.BaseTransport | None = None) -> tuple[bytes, str]:
    """GET a public address. Returns (body, content type)."""
    origin = None
    with httpx.Client(timeout=httpx.Timeout(30, connect=10), follow_redirects=False, trust_env=False,
                      transport=transport) as client:
        for _ in range(6):
            parts = urlparse(url)
            if parts.scheme not in ("http", "https") or not parts.hostname:
                raise AnalyticsError("The address must start with http:// or https://")
            try:
                port = parts.port or (443 if parts.scheme == "https" else 80)
            except ValueError:
                raise AnalyticsError("The address has a wrong port number")
            host = parts.hostname
            ip = public_ip(host, port)
            here = (parts.scheme, host, port)
            origin = origin or here
            request_headers = {"User-Agent": "SEOPilot-Insights/1.0", "Accept": "*/*"}
            if here == origin:  # a redirect to another site never gets the user's key
                request_headers.update(headers or {})
            standard = port == (443 if parts.scheme == "https" else 80)
            request_headers["Host"] = host if standard else f"{host}:{port}"
            literal = f"[{ip}]" if ":" in ip else ip
            target = parts._replace(netloc=f"{literal}:{port}", fragment="").geturl()
            try:
                with client.stream("GET", target, headers=request_headers,
                                   extensions={"sni_hostname": host}) as response:
                    if response.status_code in (301, 302, 303, 307, 308) and response.headers.get("location"):
                        url = urljoin(url, response.headers["location"])
                        continue
                    if response.status_code >= 400:
                        raise AnalyticsError(f"The address answered with error {response.status_code}")
                    body = bytearray()
                    for chunk in response.iter_bytes():
                        body += chunk
                        if len(body) > MAX_BYTES:
                            raise AnalyticsError(f"The file is larger than {MAX_BYTES // 1024 // 1024} MB")
                    return bytes(body), response.headers.get("content-type", "")
            except httpx.HTTPError as error:
                raise AnalyticsError(f"Could not read the address ({type(error).__name__})")
    raise AnalyticsError("The address redirects too many times")
