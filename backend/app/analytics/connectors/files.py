"""Uploaded files and files on the web: CSV, TSV, JSON and Excel."""

from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from itertools import islice
from typing import Any

from app.analytics.connectors.base import (
    MAX_CELL, MAX_COLUMNS, MAX_ROWS, ConfigField, Connector, Context, register, safe_get,
)
from app.analytics.types import AnalyticsError, Table, plain

FORMATS = ("csv", "tsv", "json", "xlsx")


def _finish(header: list, rows: Any) -> Table:
    """Name the columns, level the row lengths and apply the limits."""
    columns, seen = [], set()
    for i, raw in enumerate(header[:MAX_COLUMNS]):
        base = str(raw if raw is not None else "").strip()[:100] or f"Column {i + 1}"
        name, n = base, 2
        while name.lower() in seen:
            name, n = f"{base} ({n})", n + 1
        seen.add(name.lower())
        columns.append(name)
    if not columns:
        raise AnalyticsError("No columns were found in the data")
    width, out, truncated = len(columns), [], False
    for row in rows:
        cells = [plain(c) for c in list(row)[:width]]
        cells = [c[:MAX_CELL] if isinstance(c, str) else c for c in cells]
        if all(c is None or c == "" for c in cells):
            continue
        if len(out) >= MAX_ROWS:
            truncated = True
            break
        out.append(cells + [None] * (width - len(cells)))
    return Table(columns, out, truncated=truncated)


def _decode(body: bytes) -> str:
    for encoding in ("utf-16", "utf-8-sig", "cp1252") if body[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1252"):
        try:
            return body.decode(encoding)
        except UnicodeDecodeError:
            continue
    return body.decode("latin-1")


def parse_csv(body: bytes, delimiter: str | None = None) -> Table:
    text = _decode(body)
    if not text.strip():
        raise AnalyticsError("The file is empty")
    if delimiter is None:
        first = text.lstrip().splitlines()[0]
        delimiter = max(",;\t|", key=first.count) if any(d in first for d in ",;\t|") else ","
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    try:
        header = next((r for r in reader if any(c.strip() for c in r)), None)
        if header is None:
            raise AnalyticsError("The file is empty")
        return _finish(header, reader)
    except csv.Error as error:
        raise AnalyticsError(f"The file is not valid CSV: {error}")


def parse_json(body: bytes, path: str = "") -> Table:
    """A list of objects. ``path`` says where the list is, for example ``data.items``."""
    try:
        data = json.loads(_decode(body))
    except (ValueError, RecursionError):
        raise AnalyticsError("The data is not valid JSON")
    for part in filter(None, (path or "").split(".")):
        if isinstance(data, list) and part.isdigit() and int(part) < len(data):
            data = data[int(part)]
        elif isinstance(data, dict) and part in data:
            data = data[part]
        else:
            raise AnalyticsError(f"'{part}' was not found in the JSON")
    if isinstance(data, dict):
        # No path given: use the only list in the object, when there is exactly one
        lists = [v for v in data.values() if isinstance(v, list)]
        data = lists[0] if not path and len(lists) == 1 else [data]
    if not isinstance(data, list) or not data:
        raise AnalyticsError("No list of records was found in the JSON")

    def flat(item: Any) -> dict:
        if not isinstance(item, dict):
            return {"Value": item if not isinstance(item, list) else json.dumps(item)}
        out: dict[str, Any] = {}
        for key, value in item.items():
            if isinstance(value, dict):  # one level: {"user": {"city": ..}} -> "user.city"
                for inner, v in value.items():
                    out[f"{key}.{inner}"] = json.dumps(v) if isinstance(v, (dict, list)) else v
            else:
                out[key] = json.dumps(value) if isinstance(value, list) else value
        return out

    records = [flat(item) for item in data[:MAX_ROWS + 1]]
    header = list(dict.fromkeys(k for r in records for k in r))[:MAX_COLUMNS]
    return _finish(header, ([r.get(k) for k in header] for r in records))


def parse_xlsx(body: bytes, sheet: str = "") -> Table:
    from openpyxl import load_workbook

    try:
        with zipfile.ZipFile(io.BytesIO(body)) as z:
            if sum(i.file_size for i in z.infolist()) > 200 * 1024 * 1024:
                raise AnalyticsError("The Excel file is too large when unpacked")
        book = load_workbook(io.BytesIO(body), read_only=True, data_only=True)
    except AnalyticsError:
        raise
    except Exception:
        raise AnalyticsError("The file is not a valid .xlsx workbook")
    try:
        if sheet and sheet not in book.sheetnames:
            raise AnalyticsError(f"There is no sheet called '{sheet}'. Sheets: {', '.join(book.sheetnames[:20])}")
        page = book[sheet] if sheet else book[book.sheetnames[0]]
        rows = page.iter_rows(values_only=True, max_col=MAX_COLUMNS)
        header = next((r for r in islice(rows, 100) if any(c not in (None, "") for c in r)), None)
        if header is None:
            raise AnalyticsError("The sheet is empty")
        while header and header[-1] in (None, ""):
            header = header[:-1]
        return _finish(list(header), rows)
    finally:
        book.close()


def parse_file(body: bytes, kind: str, option: str = "") -> Table:
    if kind == "csv":
        return parse_csv(body)
    if kind == "tsv":
        return parse_csv(body, "\t")
    if kind == "json":
        return parse_json(body, option)
    if kind == "xlsx":
        return parse_xlsx(body, option)
    raise AnalyticsError("Use a .csv, .tsv, .json or .xlsx file")


def kind_of(filename: str, content_type: str = "", body: bytes = b"") -> str:
    ending = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ending in FORMATS:
        return ending
    if "json" in content_type or body.lstrip()[:1] in (b"{", b"["):
        return "json"
    if "spreadsheetml" in content_type or body[:4] == b"PK\x03\x04":
        return "xlsx"
    return "tsv" if "tab-separated" in content_type else "csv"


@register
class FileUploadConnector(Connector):
    id = "file"
    name = "File upload"
    category = "Files"
    description = "A CSV, TSV, JSON or Excel file from your computer, up to 15 MB and 50,000 rows."

    def fetch(self, config: dict, ctx: Context) -> Table:
        raise AnalyticsError("Upload the new file to update this data source")


@register
class WebFileConnector(Connector):
    id = "web"
    name = "Web address or API"
    category = "Web"
    description = "CSV, JSON or Excel data from any public address, including REST APIs with a key."
    config_fields = [
        ConfigField("url", "Address", help="Must be reachable from the internet, for example https://example.com/data.csv"),
        ConfigField("format", "Format", "select", default="auto", options=[
            {"value": "auto", "label": "Find out automatically"}, {"value": "csv", "label": "CSV"},
            {"value": "json", "label": "JSON"}, {"value": "xlsx", "label": "Excel (.xlsx)"}]),
        ConfigField("path", "Where the list is (JSON), or sheet name (Excel)", required=False,
                    help="Example: data.items. Leave empty when the data is the list itself."),
        ConfigField("header_name", "Key header name", required=False, help="Example: Authorization or X-API-Key"),
        ConfigField("header_value", "Key header value", "password", required=False, secret=True,
                    help="Stored encrypted and only sent to this address. Example: Bearer abc123"),
    ]

    def clean(self, config: dict, ctx: Context) -> dict:
        out = super().clean(config, ctx)
        name = out["header_name"]
        if name and (not re.fullmatch(r"[A-Za-z0-9-]{1,64}", name) or name.lower() in ("host", "content-length", "connection")):
            raise AnalyticsError("The key header name is not valid")
        if any(c in out["header_value"] for c in "\r\n"):
            raise AnalyticsError("The key header value must be one line")
        return out

    def fetch(self, config: dict, ctx: Context) -> Table:
        headers = {config["header_name"]: config["header_value"]} if config.get("header_name") else {}
        body, content_type = safe_get(config["url"], headers)
        kind = config.get("format") or "auto"
        if kind == "auto":
            kind = kind_of(config["url"].split("?")[0].rsplit("/", 1)[-1], content_type, body)
        if kind == "csv" and body.lstrip()[:15].lower().startswith((b"<!doctype", b"<html")):
            raise AnalyticsError("The address opens a web page, not a data file")
        return parse_file(body, kind, config.get("path") or "")


@register
class GoogleSheetConnector(Connector):
    id = "google_sheet"
    name = "Google Sheets"
    category = "Google"
    description = "A spreadsheet shared as 'Anyone with the link can view'."
    config_fields = [ConfigField("url", "Link to the sheet", help="Copy it from the address bar while the right tab is open.")]

    def clean(self, config: dict, ctx: Context) -> dict:
        out = super().clean(config, ctx)
        self._export_url(out["url"])
        return out

    @staticmethod
    def _export_url(link: str) -> str:
        m = re.match(r"^https://docs\.google\.com/spreadsheets/d/([A-Za-z0-9_-]{20,})", link)
        if not m:
            raise AnalyticsError("This is not a Google Sheets link")
        gid = re.search(r"[#&?]gid=(\d+)", link)
        return f"https://docs.google.com/spreadsheets/d/{m.group(1)}/export?format=csv&gid={gid.group(1) if gid else 0}"

    def fetch(self, config: dict, ctx: Context) -> Table:
        body, content_type = safe_get(self._export_url(config["url"]))
        if "html" in content_type:
            raise AnalyticsError("The sheet is private. In Google Sheets, choose Share > Anyone with the link > Viewer")
        return parse_csv(body)
