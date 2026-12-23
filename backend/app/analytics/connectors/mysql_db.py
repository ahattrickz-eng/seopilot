"""MySQL / MariaDB databases, read only."""

from __future__ import annotations

import re
import ssl

import pymysql
import pymysql.cursors

from app.analytics.connectors.base import MAX_BYTES, MAX_CELL, MAX_COLUMNS, MAX_ROWS, ConfigField, Connector, Context, public_ip, register
from app.analytics.types import AnalyticsError, Table, plain
from app.config.settings import settings

_TABLE = re.compile(r"^[A-Za-z0-9_$]{1,64}(\.[A-Za-z0-9_$]{1,64})?$")


def build_sql(query: str) -> str:
    """A table name, or one SELECT statement."""
    query = query.strip().rstrip(";").strip()
    if _TABLE.match(query):
        return "SELECT * FROM " + ".".join(f"`{p}`" for p in query.split("."))
    if not re.match(r"^(select|with)\b", query, re.I):
        raise AnalyticsError("Write a table name or a SELECT query")
    if re.search(r"\binto\s+(outfile|dumpfile|@)|\bload_file\s*\(|\bfor\s+update\b", query, re.I):
        raise AnalyticsError("The query may only read data")
    return query


@register
class MySqlConnector(Connector):
    id = "mysql"
    name = "MySQL database"
    category = "Databases"
    description = "A table or SELECT query from a MySQL or MariaDB server. Read only."
    config_fields = [
        ConfigField("host", "Host", help="Must be reachable from the internet"),
        ConfigField("port", "Port", "number", default=3306),
        ConfigField("database", "Database"),
        ConfigField("username", "User name", help="Use an account that can only read"),
        ConfigField("password", "Password", "password", required=False, secret=True, help="Stored encrypted"),
        ConfigField("query", "Table name or SELECT query", "textarea"),
        ConfigField("encrypt", "Connection", "select", default="yes", options=[
            {"value": "yes", "label": "Encrypted (TLS)"}, {"value": "no", "label": "Not encrypted"}]),
    ]

    def clean(self, config: dict, ctx: Context) -> dict:
        out = super().clean(config, ctx)
        build_sql(out["query"])
        if not 1 <= int(out["port"]) <= 65535:
            raise AnalyticsError("The port must be between 1 and 65535")
        return out

    def fetch(self, config: dict, ctx: Context) -> Table:
        sql = build_sql(config["query"])
        host, port = config["host"], int(config["port"])
        address = host if settings.ANALYTICS_ALLOW_PRIVATE_DATABASES else public_ip(host, port)
        tls = None
        if config.get("encrypt") != "no":
            tls = ssl.create_default_context()
            tls.check_hostname = False  # most MySQL servers use a self-signed certificate
            tls.verify_mode = ssl.CERT_NONE
        try:
            connection = pymysql.connect(
                host=address, port=port, user=config["username"], password=config.get("password") or "",
                database=config["database"], charset="utf8mb4", connect_timeout=10, read_timeout=45, write_timeout=15,
                cursorclass=pymysql.cursors.SSCursor, ssl=tls, local_infile=False,
            )
        except (pymysql.MySQLError, OSError) as error:
            raise AnalyticsError(f"Could not connect: {self._reason(error)}")
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET SESSION TRANSACTION READ ONLY")
                cursor.execute("START TRANSACTION")
                cursor.execute(sql)
                columns = [d[0] for d in cursor.description or []][:MAX_COLUMNS]
                rows, size, truncated = [], 0, False
                while batch := cursor.fetchmany(1000):
                    for raw in batch:
                        row = [plain(v) for v in raw[:MAX_COLUMNS]]
                        row = [v[:MAX_CELL] if isinstance(v, str) else v for v in row]
                        size += sum(len(v) if isinstance(v, str) else 8 for v in row)
                        if len(rows) >= MAX_ROWS or size > MAX_BYTES:
                            truncated = True
                            break
                        rows.append(row)
                    if truncated:
                        break
        except (pymysql.MySQLError, OSError) as error:
            raise AnalyticsError(f"The query failed: {self._reason(error)}")
        finally:
            connection._force_close()  # do not read the rest of a huge result
        if not columns:
            raise AnalyticsError("The query returned no columns")
        if len(set(columns)) != len(columns):
            raise AnalyticsError("Two columns have the same name. Rename one with AS in the query")
        return Table(columns, rows, truncated=truncated)

    @staticmethod
    def _reason(error: Exception) -> str:
        args = getattr(error, "args", ())
        return str(args[1] if len(args) > 1 else error)[:300]
