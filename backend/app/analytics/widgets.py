"""Turns a dashboard widget plus the viewer's choices into data.

The viewer only ever sends *choices* (a date range, the options ticked in a filter, the bar
that was clicked). Which fields those touch is read from the saved dashboard, so people with
a share link cannot query anything the owner did not put on the page.
"""

from __future__ import annotations

import csv
import io
from typing import Any

from app.analytics import sources
from app.analytics.engine import GRAINS, distinct_values, run_query
from app.analytics.types import AnalyticsError

CHARTS = {"scorecard", "gauge", "line", "area", "column", "bar", "donut", "treemap", "scatter", "table", "pivot"}
CONTROLS = {"ctl_date", "ctl_select", "ctl_search", "ctl_range"}
STATIC = {"text", "image", "divider"}
TYPES = CHARTS | CONTROLS | STATIC

_ONE_DIMENSION = {"line", "area", "column", "bar", "donut", "treemap", "scatter"}
_DEFAULT_LIMIT = {"line": 1500, "area": 1500, "column": 20, "bar": 12, "donut": 6, "treemap": 20, "scatter": 500,
                  "table": 200, "pivot": 50}


def _control_filters(widget: dict, page: list[dict], state: dict) -> tuple[list[dict], dict | None]:
    """Filters and date range that come from the controls and the clicked mark."""
    filters, date_range = [], None
    chosen = state.get("controls") or {}
    for c in page:
        value = chosen.get(c["id"])
        if c["type"] == "ctl_date":
            date_range = value or c.get("date_range") or date_range
            continue
        if c["type"] not in CONTROLS or c.get("source_id") != widget.get("source_id") or not c.get("control_field"):
            continue
        if value is None:
            value = c.get("default_value")
        if value in (None, "", []):
            continue
        if c["type"] == "ctl_select":
            filters.append({"field": c["control_field"], "op": "in", "value": value if isinstance(value, list) else [value]})
        elif c["type"] == "ctl_search":
            filters.append({"field": c["control_field"], "op": "contains", "value": str(value)})
        elif c["type"] == "ctl_range":
            filters.append({"field": c["control_field"], "op": "between", "value": value if isinstance(value, list) else []})

    cross = state.get("cross")
    if cross and cross.get("widget_id") != widget["id"]:
        origin = next((w for w in page if w["id"] == cross.get("widget_id")), None)
        if origin and origin.get("source_id") == widget.get("source_id") and origin.get("dimensions") and origin.get("cross_filter"):
            d = origin["dimensions"][0]
            value = cross.get("value")
            if not (value is None or isinstance(value, (str, int, float, bool))):
                raise AnalyticsError("Unknown filter value")
            filters.append({"field": d["field"], "grain": d.get("grain") if d.get("grain") in GRAINS else None,
                            "op": "eq", "value": value})
    return filters, date_range


def build_query(widget: dict, page: list[dict], state: dict, limit: int | None = None) -> dict:
    type_ = widget["type"]
    dimensions = list(widget.get("dimensions") or [])
    metrics = list(widget.get("metrics") or [])
    breakdown = widget.get("breakdown")
    series_limit = None

    if type_ in ("scorecard", "gauge"):
        dimensions = []
        if not metrics:
            raise AnalyticsError("Choose a metric")
    elif type_ in _ONE_DIMENSION:
        dimensions = dimensions[:1]
        if not dimensions or not metrics:
            raise AnalyticsError("Choose a dimension and a metric")
        if type_ == "scatter" and len(metrics) < 2:
            raise AnalyticsError("A scatter chart needs two metrics")
        if type_ in ("donut", "treemap"):
            metrics = metrics[:1]
        if breakdown and type_ in ("line", "area", "column", "bar"):
            dimensions.append(breakdown)
            metrics, series_limit = metrics[:1], 7
    elif type_ == "pivot":
        dimensions = dimensions[:1]
        if not dimensions or not breakdown or not metrics:
            raise AnalyticsError("A pivot table needs a row, a column and a metric")
        dimensions.append(breakdown)
        metrics, series_limit = metrics[:1], 20

    filters, date_range = _control_filters(widget, page, state)
    own_range = widget.get("date_range")
    return {
        "dimensions": dimensions,
        "metrics": metrics,
        "filters": list(widget.get("filters") or []) + filters,
        "date_field": widget.get("date_field"),
        "date_range": own_range if own_range and own_range.get("preset") else date_range,
        "compare": bool(widget.get("compare")),
        "sort": widget.get("sort"),
        "limit": limit or widget.get("limit") or _DEFAULT_LIMIT.get(type_, 200),
        "series_limit": series_limit,
        "fill_gaps": type_ in ("line", "area", "column"),
    }


def _load(db, user_id: str, widget: dict):
    if not widget.get("source_id"):
        raise AnalyticsError("Choose a data source")
    return sources.load(db, user_id, sources.find_source(db, user_id, widget["source_id"]))


def run_widget(db, user_id: str, widget: dict, page: list[dict], state: dict) -> dict:
    type_ = widget["type"]
    if type_ in STATIC or type_ == "ctl_date":
        return {}
    data = _load(db, user_id, widget)
    if type_ in CONTROLS:
        if not widget.get("control_field"):
            raise AnalyticsError("Choose a field for this filter")
        target = data.field(widget["control_field"])
        out: dict[str, Any] = {"field": {"name": target["name"], "type": target["type"]}}
        if type_ == "ctl_select":
            out["options"] = distinct_values(data, target["id"], str(state.get("search") or ""))
        return out
    result = run_query(data, build_query(widget, page, state))
    if type_ in ("donut", "treemap") and result["truncated"]:
        _add_rest(data, widget, page, state, result)
    return result


def _add_rest(data, widget: dict, page: list[dict], state: dict, result: dict) -> None:
    """The parts of a whole must add up to the whole: put everything after the limit in 'Other'."""
    if result["columns"][1]["agg"] not in ("sum", "count") or result["columns"][1]["calc"]:
        return
    total = result["totals"]["m0"] or 0
    rest = total - sum(r["m0"] or 0 for r in result["rows"])
    if rest > 0:
        result["rows"].append({"d0": "Other", "m0": rest, "rest": True})


def safe_cell(value: Any) -> Any:
    """Spreadsheet programs run text that starts with = + - @ as a formula. Make it plain text."""
    if value is None:
        return ""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def export_table(db, user_id: str, widget: dict, page: list[dict], state: dict) -> tuple[list[str], list[list]]:
    """All rows behind a chart, not only the ones drawn."""
    if widget["type"] not in CHARTS:
        raise AnalyticsError("Only charts and tables can be exported")
    data = _load(db, user_id, widget)
    query = build_query(widget, page, state, limit=50_000)
    query.update(series_limit=None, fill_gaps=False)
    result = run_query(data, query)
    keys = [c["key"] for c in result["columns"]]
    return [c["name"] for c in result["columns"]], [[r[k] for k in keys] for r in result["rows"]]


def to_csv(header: list[str], rows: list[list]) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow([safe_cell(h) for h in header])
    writer.writerows([safe_cell(c) for c in row] for row in rows)
    return ("\ufeff" + out.getvalue()).encode("utf-8")  # the mark makes Excel read accents right


def to_xlsx(sheets: list[tuple[str, list[str], list[list]]]) -> bytes:
    import re

    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Font

    book, taken = Workbook(write_only=True), set()
    for title, header, rows in sheets:
        base = re.sub(r"[\[\]:*?/\\']", " ", title).strip()[:28] or "Data"
        name, n = base, 2
        while name.lower() in taken:
            name, n = f"{base[:25]} {n}", n + 1
        taken.add(name.lower())
        page = book.create_sheet(name)

        def cell(value, bold=False):
            if isinstance(value, str):
                value = ILLEGAL_CHARACTERS_RE.sub("", value)
            c = WriteOnlyCell(page, value=value)
            if isinstance(value, str):
                c.data_type = "s"  # text stays text, never a formula
            if bold:
                c.font = Font(bold=True)
            return c

        page.append([cell(h, True) for h in header])
        for row in rows:
            page.append([cell(v) for v in row])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
