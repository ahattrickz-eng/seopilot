"""Query engine: filter, group, aggregate, compare and sort one dataset.

It does not know where the rows came from, so every connector and blend gets
the same features. ``run_query`` takes a plain dict built by ``widgets.py``.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any

from app.analytics.formula import aggregate, compile_formula, evaluate, uses_aggregation
from app.analytics.types import AGGREGATIONS, AnalyticsError, to_date, to_number

GRAINS = ("hour", "day", "week", "month", "quarter", "year", "weekday")
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
OTHER = "Other"
RECORDS = "*"  # the built-in "Record count" metric
MAX_LIMIT = 50_000
MAX_GAP_POINTS = 1500


@dataclass
class Dataset:
    fields: list[dict]
    rows: list[dict]
    _compiled: dict[str, tuple] = field(default_factory=dict)

    def field(self, field_id: str) -> dict:
        for f in self.fields:
            if f["id"] == field_id:
                return f
        raise AnalyticsError("A field used here is no longer in the data source")

    def node(self, f: dict) -> tuple:
        if f["id"] not in self._compiled:
            self._compiled[f["id"]] = (
                compile_formula(f["formula"], self.fields, (f["id"],)) if f.get("formula")
                else ("field", f["id"], f["name"], f["type"])
            )
        return self._compiled[f["id"]]

    def is_aggregate(self, f: dict) -> bool:
        return bool(f.get("formula")) and uses_aggregation(self.node(f))

    def value(self, f: dict, row: dict) -> Any:
        return evaluate(self.node(f), row) if f.get("formula") else row.get(f["id"])


# --------------------------------------------------------------------------- #
# Dates
# --------------------------------------------------------------------------- #
def _add_months(day: date, months: int) -> date:
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def _quarter_start(day: date) -> date:
    return date(day.year, 3 * ((day.month - 1) // 3) + 1, 1)


def resolve_range(spec: dict | None, today: date | None = None) -> tuple[date, date] | None:
    """A preset or custom range -> first and last day (both included). None = all time."""
    preset = (spec or {}).get("preset") or "all"
    if preset == "all":
        return None
    today = today or datetime.now(timezone.utc).date()
    if preset == "custom":
        start, end = to_date(spec.get("start")), to_date(spec.get("end"))
        if not start or not end:
            return None
        a, b = date.fromisoformat(start[:10]), date.fromisoformat(end[:10])
        return (a, b) if a <= b else (b, a)
    if preset == "today":
        return today, today
    if preset == "yesterday":
        return today - timedelta(days=1), today - timedelta(days=1)
    days = {"last_7": 7, "last_14": 14, "last_28": 28, "last_30": 30, "last_90": 90, "last_365": 365}.get(preset)
    if days:
        return today - timedelta(days=days - 1), today
    first = today.replace(day=1)
    if preset == "this_month":
        return first, today
    if preset == "last_month":
        end = first - timedelta(days=1)
        return end.replace(day=1), end
    if preset == "this_quarter":
        return _quarter_start(today), today
    if preset == "this_year":
        return date(today.year, 1, 1), today
    if preset == "last_12_months":
        return _add_months(first, -11), today
    raise AnalyticsError("Unknown date range")


def previous_range(current: tuple[date, date]) -> tuple[date, date]:
    """The period of the same length right before."""
    length = (current[1] - current[0]).days + 1
    end = current[0] - timedelta(days=1)
    return end - timedelta(days=length - 1), end


def truncate(value: Any, grain: str | None) -> Any:
    """Start of the hour/day/week/month... a date falls in, as an ISO string."""
    iso = to_date(value)
    if not iso or not grain:
        return iso
    if grain == "hour":
        return (iso if len(iso) > 10 else iso + "T00:00:00")[:13] + ":00:00"
    day = date.fromisoformat(iso[:10])
    if grain == "weekday":
        return WEEKDAYS[day.weekday()]
    if grain == "week":
        day -= timedelta(days=day.weekday())
    elif grain == "month":
        day = day.replace(day=1)
    elif grain == "quarter":
        day = _quarter_start(day)
    elif grain == "year":
        day = date(day.year, 1, 1)
    elif grain != "day":
        raise AnalyticsError("Unknown date grouping")
    return day.isoformat()


def _next(value: str, grain: str) -> str:
    if grain == "hour":
        return (datetime.fromisoformat(value) + timedelta(hours=1)).isoformat(timespec="seconds")
    day = date.fromisoformat(value)
    if grain in ("day", "week"):
        return (day + timedelta(days=1 if grain == "day" else 7)).isoformat()
    return _add_months(day, {"month": 1, "quarter": 3, "year": 12}[grain]).isoformat()


# --------------------------------------------------------------------------- #
# Filters
# --------------------------------------------------------------------------- #
def _same(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return str(a).lower() == str(b).lower()
    if isinstance(a, (int, float)):
        return a == to_number(b)
    return str(a) == str(b)


def _ordered(type_: str, value: Any, limit: Any, op: str) -> bool:
    if value is None or limit in (None, ""):
        return False
    if type_ == "number":
        a, b = to_number(value), to_number(limit)
    elif type_ == "date":
        a, b = to_date(value), to_date(limit)
        if a and b:
            a = a[:len(b)]  # "until 5 May" covers that whole day
    else:
        a, b = str(value), str(limit)
    if a is None or b is None:
        return False
    return {"gt": a > b, "gte": a >= b, "lt": a < b, "lte": a <= b}[op]


def matches_filter(type_: str, value: Any, f: dict) -> bool:
    op, want = f.get("op"), f.get("value")
    empty = value is None or value == ""
    if op == "is_null":
        return empty
    if op == "not_null":
        return not empty
    if op in ("eq", "neq", "in", "not_in"):
        options = want if isinstance(want, list) else [want]
        hit = any(empty if o is None else not empty and _same(value, o) for o in options)
        return hit if op in ("eq", "in") else not hit
    if op in ("contains", "not_contains", "starts_with"):
        text, part = str("" if value is None else value).lower(), str(want or "").lower()
        if op == "starts_with":
            return text.startswith(part)
        return (part in text) == (op == "contains")
    if op == "between":
        low, high = (list(want) + [None, None])[:2] if isinstance(want, list) else (None, None)
        if low in (None, "") and high in (None, ""):
            return True
        return (low in (None, "") or _ordered(type_, value, low, "gte")) and (
            high in (None, "") or _ordered(type_, value, high, "lte"))
    if op in ("gt", "gte", "lt", "lte"):
        return _ordered(type_, value, want, op)
    raise AnalyticsError("Unknown filter")


def apply_filters(data: Dataset, rows: list[dict], filters: list[dict] | None) -> list[dict]:
    for f in filters or []:
        target = data.field(f["field"])
        if data.is_aggregate(target):
            raise AnalyticsError(f"'{target['name']}' is a total, so rows cannot be filtered by it")
        grain = f.get("grain")
        kept = []
        for r in rows:
            value = data.value(target, r)
            if matches_filter(target["type"], truncate(value, grain) if grain else value, f):
                kept.append(r)
        rows = kept
    return rows


def _in_range(data: Dataset, rows: list[dict], date_field: str | None, span: tuple[date, date] | None) -> list[dict]:
    if not span or not date_field:
        return rows
    target = data.field(date_field)
    start, end = span[0].isoformat(), span[1].isoformat()
    kept = []
    for r in rows:
        value = to_date(data.value(target, r))
        if value and start <= value[:10] <= end:
            kept.append(r)
    return kept


# --------------------------------------------------------------------------- #
# Query
# --------------------------------------------------------------------------- #
class _Metric:
    def __init__(self, data: Dataset, spec: dict):
        self.calc = spec.get("calc") or ""
        self.data = data
        if spec["field"] == RECORDS:
            self.field, self.agg = None, "count"
            self.name, self.type, self.format = spec.get("label") or "Record count", "number", ""
            return
        self.field = data.field(spec["field"])
        self.format = self.field.get("format") or ""
        self.name = spec.get("label") or self.field["name"]
        if data.is_aggregate(self.field):
            self.agg = "auto"
        else:
            numeric = self.field["type"] == "number"
            agg = spec.get("agg") or self.field.get("agg")
            self.agg = agg if agg in AGGREGATIONS else ("sum" if numeric else "count")
            if not numeric and self.agg in ("sum", "avg", "median"):
                self.agg = "count"
        self.type = self.field["type"] if self.agg in ("min", "max", "auto") else "number"

    def of(self, rows: list[dict]) -> Any:
        if self.field is None:
            return len(rows)
        if self.agg == "auto":
            return evaluate(self.data.node(self.field), None, rows)
        return aggregate(self.agg, [self.data.value(self.field, r) for r in rows])


def _sort_key(value: Any) -> tuple:
    if isinstance(value, (int, float)):
        return (0, value, "")
    if value in WEEKDAYS:
        return (0, WEEKDAYS.index(value), "")
    return (1, 0, str(value).lower())


def _sorted(rows: list[dict], key: str, descending: bool) -> list[dict]:
    """Empty values always come last, in either direction."""
    filled = sorted((r for r in rows if r[key] is not None), key=lambda r: _sort_key(r[key]), reverse=descending)
    return filled + [r for r in rows if r[key] is None]


def _fill_gaps(rows: list[dict], grain: str, metrics: int) -> list[dict]:
    """Add the missing days/weeks/months, so the time axis keeps real distances."""
    have = {r["d0"]: r for r in rows if r["d0"]}
    if len(have) < 2:
        return rows
    out, current, last = [], min(have), max(have)
    while current <= last:
        if len(out) >= MAX_GAP_POINTS:
            return rows
        out.append(have.get(current) or {"d0": current, **{f"m{i}": None for i in range(metrics)}})
        current = _next(current, grain)
    return out


def _group(keys: list, rows: list[dict]) -> dict:
    groups: dict[Any, list[dict]] = {}
    for k, r in zip(keys, rows):
        groups.setdefault(k, []).append(r)
    return groups


def run_query(data: Dataset, spec: dict, today: date | None = None) -> dict:
    """Run one chart's query.

    Result: ``columns`` (key d0.. for dimensions, m0.. for metrics), ``rows``, ``totals``
    over every matching row, and ``previous`` totals when a comparison was asked for.
    """
    metrics = [_Metric(data, m) for m in spec.get("metrics") or []]
    dims: list[tuple[dict, str | None]] = []
    for d in spec.get("dimensions") or []:
        f = data.field(d["field"])
        if data.is_aggregate(f):
            raise AnalyticsError(f"'{f['name']}' is a total. Use it as a metric, not as a dimension")
        grain = d.get("grain") if f["type"] == "date" else None
        dims.append((f, grain if grain in GRAINS else None))
    if not dims and not metrics:
        raise AnalyticsError("Choose at least one field to show")

    span = resolve_range(spec.get("date_range"), today)
    date_field = spec.get("date_field")
    filtered = apply_filters(data, data.rows, spec.get("filters"))
    rows = _in_range(data, filtered, date_field, span)

    def key_of(row: dict, f: dict, grain: str | None) -> Any:
        value = data.value(f, row)
        if f["type"] == "date":
            value = truncate(value, grain)
        return None if value == "" else value

    columns = [
        {"key": f"d{i}", "name": f["name"], "type": f["type"], "role": "dimension", "grain": grain, "field": f["id"]}
        for i, (f, grain) in enumerate(dims)
    ] + [
        {"key": f"m{i}", "name": m.name, "type": m.type, "role": "metric", "agg": m.agg, "calc": m.calc,
         "format": "percent" if m.calc == "percent" else m.format}
        for i, m in enumerate(metrics)
    ]

    keys = [tuple(key_of(r, f, g) for f, g in dims) for r in rows]
    stacked = bool(spec.get("series_limit")) and len(dims) == 2

    # A chart can only tell about eight colors apart: smaller series are added up as "Other"
    series: list[Any] = []
    if stacked:
        groups = _group([k[1] for k in keys], rows)
        size = {k: to_number(metrics[0].of(g) if metrics else len(g)) or 0 for k, g in groups.items()}
        series = sorted(groups, key=lambda k: (-size[k], str(k)))
        if len(series) > spec["series_limit"]:
            top = series[:spec["series_limit"]]
            keys = [(a, b if b in top else OTHER) for a, b in keys]
            series = [t for t in top if t != OTHER] + [OTHER]

    grouped = _group(keys, rows) if dims else {(): rows}
    out = []
    for k, group in grouped.items():
        row = {f"d{i}": v for i, v in enumerate(k)}
        row.update({f"m{i}": m.of(group) for i, m in enumerate(metrics)})
        out.append(row)

    totals = {f"m{i}": m.of(rows) for i, m in enumerate(metrics)}
    total_rows = len({r["d0"] for r in out}) if stacked else len(out)
    limit = max(1, min(int(spec.get("limit") or 1000), MAX_LIMIT))

    if dims:
        sort = spec.get("sort") or {}
        by = sort.get("by")
        if by not in {c["key"] for c in columns}:
            by = "d0" if dims[0][1] or not metrics else "m0"
        descending = sort["dir"] == "desc" if sort.get("dir") in ("asc", "desc") else by.startswith("m")
        if stacked:
            # Order and limit whole categories (bars), not single segments
            members = _group([k[0] for k in keys], rows)
            metric = metrics[int(by[1:])] if by.startswith("m") else None
            heads = [{"k": k, "v": metric.of(g) if metric else k} for k, g in members.items()]
            order = {h["k"]: i for i, h in enumerate(_sorted(heads, "v", descending)[:limit])}
            out = sorted((r for r in out if r["d0"] in order),
                         key=lambda r: (order[r["d0"]], series.index(r["d1"])))
        else:
            out = _sorted(out, by, descending)[:limit]
            grain = dims[0][1]
            if spec.get("fill_gaps") and len(dims) == 1 and by == "d0" and grain and grain != "weekday":
                filled = _fill_gaps(out, grain, len(metrics))
                out = filled[::-1] if descending and filled is not out else filled

    for i, m in enumerate(metrics):
        key = f"m{i}"
        if m.calc == "percent":
            whole = to_number(totals[key])
            for r in out:
                value = to_number(r[key])
                r[key] = value / whole if whole and value is not None else None
            totals[key] = 1 if whole else None
        elif m.calc == "running":
            running = 0
            for r in out:
                running += to_number(r[key]) or 0
                r[key] = running

    result = {
        "columns": columns,
        "rows": out,
        "totals": totals,
        "series": series,
        "total_rows": total_rows,
        "truncated": total_rows > limit,
        "matched_records": len(rows),
        "date_range": [span[0].isoformat(), span[1].isoformat()] if span else None,
    }
    if spec.get("compare") and span and date_field:
        before = previous_range(span)
        old = _in_range(data, filtered, date_field, before)
        result["previous"] = {
            "totals": {f"m{i}": m.of(old) for i, m in enumerate(metrics)},
            "date_range": [before[0].isoformat(), before[1].isoformat()],
            "records": len(old),
        }
    return result


def distinct_values(data: Dataset, field_id: str, search: str = "", limit: int = 200) -> list[dict]:
    """Choices of a drop-down control, most frequent first."""
    target = data.field(field_id)
    if data.is_aggregate(target):
        raise AnalyticsError("A total cannot be used in a drop-down")
    counts: dict[Any, int] = {}
    for r in data.rows:
        value = data.value(target, r)
        if search and search.lower() not in str(value or "").lower():
            continue
        counts[value] = counts.get(value, 0) + 1
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], str(kv[0])))[:limit]
    return [{"value": v, "count": n} for v, n in ranked]
