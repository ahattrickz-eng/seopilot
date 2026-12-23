"""Field types, value conversion and type detection for imported data.

Values inside a dataset are always one of: None, bool, int/float, str, or an ISO date
string ("2026-01-31" or "2026-01-31T14:05:00"), so they sort and serialize as they are.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

FIELD_TYPES = ("text", "number", "date", "boolean")
AGGREGATIONS = ("sum", "avg", "min", "max", "count", "count_distinct", "median")

NULL_TOKENS = {"", "-", "n/a", "na", "null", "none", "nan", "#n/a"}
_NUMBER = re.compile(r"^[-+]?(\d{1,3}(,\d{3})+|\d+)?(\.\d+)?([eE][-+]?\d+)?$")
_CURRENCY = re.compile(r"^([-+]?)[$€£₹¥]\s?")
_ISO = re.compile(
    r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})"
    r"(?:[T ](\d{1,2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?\s*(Z|[+-]\d{2}:?\d{2})?)?$"
)
_SLASH = re.compile(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?$")
_TRUE, _FALSE = {"true", "yes"}, {"false", "no"}


class AnalyticsError(ValueError):
    """A problem the user can fix. The message is shown to them as it is."""


@dataclass
class Table:
    """What a connector returns: column names, rows in the same order, and optional hints."""

    columns: list[str]
    rows: list[list[Any]]
    types: dict[str, str] = field(default_factory=dict)  # column -> type, when the connector knows it
    aggs: dict[str, str] = field(default_factory=dict)  # column -> default aggregation
    calculated: list[dict] = field(default_factory=list)  # extra formula fields: name, formula
    truncated: bool = False


def is_null(value: Any) -> bool:
    return (
        value is None
        or (isinstance(value, str) and value.strip().lower() in NULL_TOKENS)
        or (isinstance(value, float) and not math.isfinite(value))
    )


def plain(value: Any) -> Any:
    """Any connector value -> something JSON can hold."""
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, Decimal):
        number = float(value)
        return number if math.isfinite(number) else None
    if isinstance(value, datetime):
        if value.tzinfo:
            value = value.astimezone(timezone.utc).replace(tzinfo=None)
        return value.isoformat(timespec="seconds")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray)):
        return bytes(value).decode("utf-8", "replace")
    return str(value)


def to_number(value: Any) -> float | int | None:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return value if not isinstance(value, float) or math.isfinite(value) else None
    if is_null(value):
        return None
    raw = _CURRENCY.sub(r"\1", str(value).strip())
    raw = raw[:-1].strip() if raw.endswith("%") else raw
    if not raw or not any(c.isdigit() for c in raw) or not _NUMBER.match(raw):
        return None
    raw = raw.replace(",", "")
    try:
        number = float(raw)
    except ValueError:
        return None
    if not math.isfinite(number):
        return None
    return int(raw) if re.fullmatch(r"[-+]?\d{1,15}", raw) else number


def to_date(value: Any, order: str = "dmy") -> str | None:
    """Return an ISO date (or date-time) string, or None when it is not a date."""
    if value is None or isinstance(value, (bool, int, float)):
        return None
    text = str(value).strip()
    m = _ISO.match(text)
    if m:
        y, mo, d, h, mi, s, zone = m.groups()
    else:
        m = _SLASH.match(text)
        if not m:
            return None
        a, b, y, h, mi, s = m.groups()
        d, mo = (a, b) if order == "dmy" else (b, a)
        zone = None
    try:
        if h is None:
            return date(int(y), int(mo), int(d)).isoformat()
        moment = datetime(int(y), int(mo), int(d), int(h), int(mi), int(s or 0))
        if zone and zone != "Z":
            moment = datetime.fromisoformat(f"{moment.isoformat()}{zone[:3]}:{zone[-2:]}")
            moment = moment.astimezone(timezone.utc).replace(tzinfo=None)
        return moment.isoformat(timespec="seconds")
    except (ValueError, OverflowError):
        return None


def to_boolean(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value or "").strip().lower()
    if text in _TRUE or text == "1":
        return True
    return False if text in _FALSE or text == "0" else None


def convert(value: Any, type_: str, order: str = "dmy") -> Any:
    if is_null(value):
        return None
    if type_ == "number":
        return to_number(value)
    if type_ == "date":
        return to_date(value, order)
    if type_ == "boolean":
        return to_boolean(value)
    return str(value) if not isinstance(value, bool) else ("true" if value else "false")


def detect(values: list[Any]) -> tuple[str, str]:
    """(type, day/month order) of a column. One value that does not fit makes it text."""
    filled = [v for v in values if not is_null(v)]
    if not filled:
        return "text", "dmy"
    if all(isinstance(v, bool) for v in filled):
        return "boolean", "dmy"
    # 007 or a very long id is a code, not an amount
    codes = any(isinstance(v, str) and re.fullmatch(r"0\d+|\d{16,}", v.strip()) for v in filled)
    if not codes and all(to_number(v) is not None for v in filled):
        return "number", "dmy"
    for order in ("dmy", "mdy"):
        if all(to_date(v, order) is not None for v in filled):
            return "date", order
    if all(isinstance(v, str) and v.strip().lower() in _TRUE | _FALSE for v in filled):
        return "boolean", "dmy"
    return "text", "dmy"


def slug(name: str, taken: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")[:40] or "field"
    candidate, n = base, 2
    while candidate in taken:
        candidate, n = f"{base}_{n}", n + 1
    taken.add(candidate)
    return candidate


def build_fields(table: Table, previous: list[dict] | None = None) -> list[dict]:
    """Field list of a table. On a refresh, the user's names, types and formulas are kept."""
    old = {f["column"]: f for f in previous or [] if f.get("column")}
    taken = {f["id"] for f in previous or []}
    fields = []
    for i, column in enumerate(table.columns):
        if column in old:
            fields.append(old[column])
            continue
        type_, order = detect([row[i] for row in table.rows])
        type_ = table.types.get(column, type_)
        fields.append({
            "id": slug(column, taken),
            "column": column,
            "name": column,
            "type": type_,
            "date_order": order,
            "agg": table.aggs.get(column, "sum" if type_ == "number" else "count"),
            "hidden": False,
        })
    if previous is not None:
        return fields + [f for f in previous if f.get("formula")]
    for calc in table.calculated:
        fields.append({
            "id": slug(calc["name"], taken),
            "name": calc["name"],
            "formula": calc["formula"],
            "type": calc.get("type", "number"),
            "agg": "auto",
            "hidden": False,
            "format": calc.get("format", ""),
        })
    return fields
