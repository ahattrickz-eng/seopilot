"""Blends: up to five data sources joined on shared fields.

Every source is grouped by its join fields first and joined after, so a source with many
rows per key does not multiply the numbers of another one.
"""

from __future__ import annotations

from itertools import product

from app.analytics.connectors.base import MAX_ROWS, Connector, Context, register
from app.analytics.engine import GRAINS, run_query
from app.analytics.types import AGGREGATIONS, AnalyticsError, Table

JOINS = ("left", "inner", "full")


@register
class BlendConnector(Connector):
    id = "blend"
    name = "Blend"
    category = "Combine"
    description = "Join two or more of your data sources on a shared field, such as the date or the page."
    live = True

    def clean(self, config: dict, ctx: Context) -> dict:
        join = config.get("join") or "left"
        if join not in JOINS:
            raise AnalyticsError("Choose a valid way to join")
        tables = config.get("tables")
        if not isinstance(tables, list) or not 2 <= len(tables) <= 5:
            raise AnalyticsError("A blend needs two to five data sources")
        out = []
        for t in tables:
            if not isinstance(t, dict) or not t.get("source_id"):
                raise AnalyticsError("Choose a data source for every table")
            source = ctx.db.insight_sources.find_one({"_id": _object_id(t["source_id"]), "user_id": ctx.user_id})
            if not source:
                raise AnalyticsError("A data source of this blend no longer exists")
            if source["connector"] == self.id:
                raise AnalyticsError("A blend cannot contain another blend")
            known = {f["id"] for f in source["fields"]}
            keys = [{"field": k.get("field"), "grain": k.get("grain") if k.get("grain") in GRAINS else None}
                    for k in t.get("keys") or []]
            dimensions = [d for d in t.get("dimensions") or []]
            metrics = [{"field": m.get("field"), "agg": m.get("agg") if m.get("agg") in AGGREGATIONS else None}
                       for m in t.get("metrics") or []]
            if not keys:
                raise AnalyticsError("Choose at least one field to join on")
            used = [k["field"] for k in keys] + dimensions + [m["field"] for m in metrics]
            if any(u != "*" and u not in known for u in used):
                raise AnalyticsError(f"A field chosen for '{source['name']}' no longer exists")
            if len(keys) + len(dimensions) + len(metrics) > 30:
                raise AnalyticsError("Use at most 30 fields per data source")
            out.append({"source_id": str(t["source_id"]), "keys": keys, "dimensions": dimensions, "metrics": metrics})
        if len({len(t["keys"]) for t in out}) != 1:
            raise AnalyticsError("Every data source needs the same number of join fields")
        return {"join": join, "tables": out}

    def fetch(self, config: dict, ctx: Context) -> Table:
        join, width = config["join"], len(config["tables"][0]["keys"])
        columns: list[str] = []
        types: dict[str, str] = {}
        aggs: dict[str, str] = {}
        sides = []
        for n, t in enumerate(config["tables"]):
            data, name = ctx.load(t["source_id"])
            result = run_query(data, {
                "dimensions": t["keys"] + [{"field": d} for d in t["dimensions"]],
                "metrics": t["metrics"], "limit": MAX_ROWS, "sort": {"by": "d0", "dir": "asc"},
            })
            shown = [c for c in result["columns"] if n == 0 or c["role"] == "metric" or int(c["key"][1:]) >= width]
            for c in shown:
                label = c["name"] if c["name"] not in columns else f"{c['name']} ({name})"
                base, i = label, 2
                while label in columns:
                    label, i = f"{base} {i}", i + 1
                columns.append(label)
                types[label] = "text" if c.get("grain") == "weekday" else c["type"]
                if c["role"] == "metric":
                    # counts of groups are added up later; averages stay averages
                    aggs[label] = {"avg": "avg", "median": "avg", "auto": "avg", "min": "min", "max": "max"}.get(c["agg"], "sum")
            index: dict[tuple, list[list]] = {}
            for r in result["rows"]:
                key = tuple(None if r[f"d{i}"] is None else str(r[f"d{i}"]).strip().lower() for i in range(width))
                index.setdefault(key, []).append([r[c["key"]] for c in shown])
            sides.append((index, len(shown), [r for r in result["rows"]]))

        keys = list(sides[0][0])
        if join == "full":
            keys = list(dict.fromkeys(k for index, _, _ in sides for k in index if None not in k or index is sides[0][0]))
        elif join == "inner":
            keys = [k for k in keys if None not in k and all(k in index for index, _, _ in sides)]

        originals = {}  # key text -> value as first seen, for rows missing on the left side
        for _, _, raw in sides:
            for r in raw:
                values = [r[f"d{i}"] for i in range(width)]
                originals.setdefault(tuple(None if v is None else str(v).strip().lower() for v in values), values)

        rows: list[list] = []
        truncated = False
        for key in keys:
            options = []
            for n, (index, size, _) in enumerate(sides):
                found = index.get(key) if None not in key or n == 0 else None  # empty never matches empty
                if not found:
                    blank = [None] * size
                    if n == 0:
                        blank[:width] = originals[key]
                    found = [blank]
                options.append(found)
            for combination in product(*options):
                if len(rows) >= MAX_ROWS:
                    truncated = True
                    break
                rows.append([cell for part in combination for cell in part])
            if truncated:
                break
        return Table(columns, rows, types=types, aggs=aggs, truncated=truncated)


def _object_id(value: str):
    from app.database.ids import InvalidId, ObjectId

    try:
        return ObjectId(value)
    except (InvalidId, TypeError):
        raise AnalyticsError("A data source of this blend no longer exists")
