"""Ready-made dashboards. They use the customer's own SEO data, never sample numbers."""

from __future__ import annotations

import uuid

from app.analytics import sources
from app.analytics.types import AnalyticsError

TEMPLATES = [
    {"id": "seo_overview", "name": "SEO overview", "description": "Score, issues and speed over time, by website and area."},
    {"id": "page_health", "name": "Page health", "description": "Every page of the latest audit: score, content and speed."},
    {"id": "issue_tracker", "name": "Issue tracker", "description": "What to fix first: issues by severity, category and page."},
]


class _Source:
    """Looks fields up by name, so templates read like the dashboard itself."""

    def __init__(self, db, user_id: str, name: str, config: dict):
        wanted = {"dataset": config["dataset"], "website_id": "", "audits": config.get("audits", "all")}
        doc = next((s for s in db.insight_sources.find({"user_id": user_id, "connector": "seo_data"})
                    if s["config"] == wanted), None)
        if not doc:
            clean, table = sources.read_table(db, user_id, "seo_data", wanted)
            doc = sources.create(db, user_id, name, "seo_data", clean, table)
        self.id = str(doc["_id"])
        self.fields = {f.get("column"): f["id"] for f in doc["fields"]}

    def widget(self, type_: str, title: str, box: tuple, dims=(), metrics=(), **extra) -> dict:
        x, y, w, h = box
        for key in ("date_field", "control_field"):
            if key in extra:
                extra[key] = self.fields[extra[key]]
        if "breakdown" in extra:
            extra["breakdown"] = {"field": self.fields[extra["breakdown"]]}
        return {
            "id": uuid.uuid4().hex[:12], "type": type_, "title": title, "x": x, "y": y, "w": w, "h": h, "source_id": self.id,
            "dimensions": [{"field": self.fields[d], "grain": "day"} if d == "Audit date" else {"field": self.fields[d]} for d in dims],
            "metrics": [{"field": "*"} if m == "*" else {"field": self.fields[m[0]], "agg": m[1]} for m in metrics],
            "cross_filter": type_ in ("bar", "column", "donut", "treemap"), **extra,
        }


def _date(box, preset="last_90") -> dict:
    x, y, w, h = box
    return {"id": uuid.uuid4().hex[:12], "type": "ctl_date", "title": "Dates", "x": x, "y": y, "w": w, "h": h,
            "date_range": {"preset": preset}}


def build(db, user_id: str, template_id: str) -> tuple[str, list[dict]]:
    """(name, pages) of a new dashboard."""
    template = next((t for t in TEMPLATES if t["id"] == template_id), None)
    if not template:
        raise AnalyticsError("This template does not exist")

    if template_id == "seo_overview":
        s = _Source(db, user_id, "SEO audits", {"dataset": "audits"})
        on = {"date_field": "Audit date"}
        cards = [("Average score", "SEO score", "avg"), ("Issues found", "Issues", "sum"),
                 ("Pages crawled", "Pages crawled", "sum"), ("Server response (ms)", "Server response (ms)", "avg")]
        widgets = [
            _date((0, 0, 3, 2)),
            s.widget("ctl_select", "Website", (3, 0, 3, 2), control_field="Website"),
            *[s.widget("scorecard", title, (i * 3, 2, 3, 3), metrics=[(m, agg)], compare=True, **on)
              for i, (title, m, agg) in enumerate(cards)],
            s.widget("line", "Score over time", (0, 5, 8, 7), ["Audit date"], [("SEO score", "avg")], breakdown="Website", **on),
            s.widget("bar", "Average score by website", (8, 5, 4, 7), ["Website"], [("SEO score", "avg")], **on),
            s.widget("column", "Issues per audit day", (0, 12, 6, 7), ["Audit date"], [("Issues", "sum")], **on),
            s.widget("table", "Score by area", (6, 12, 6, 7), ["Website"],
                     [(f"{a} score", "avg") for a in ("On-page", "Technical", "Content", "Links", "Performance")], **on),
        ]
    elif template_id == "page_health":
        s = _Source(db, user_id, "SEO pages (latest audits)", {"dataset": "pages", "audits": "latest"})
        widgets = [
            s.widget("ctl_select", "Website", (0, 0, 3, 2), control_field="Website"),
            s.widget("ctl_search", "Find a page", (3, 0, 4, 2), control_field="Page"),
            s.widget("scorecard", "Pages", (0, 2, 3, 3), metrics=["*"]),
            s.widget("scorecard", "Average page score", (3, 2, 3, 3), metrics=[("Page score", "avg")]),
            s.widget("scorecard", "Images without alt", (6, 2, 3, 3), metrics=[("Images without alt", "sum")]),
            s.widget("scorecard", "Average load time (ms)", (9, 2, 3, 3), metrics=[("Load time (ms)", "avg")]),
            s.widget("bar", "Slowest pages (ms)", (0, 5, 6, 8), ["Page"], [("Load time (ms)", "avg")]),
            s.widget("scatter", "Words and score per page", (6, 5, 6, 8), ["Page"], [("Word count", "avg"), ("Page score", "avg")]),
            s.widget("table", "All pages", (0, 13, 12, 9), ["Page", "Status code"],
                     [("Page score", "avg"), ("Issues", "sum"), ("Word count", "avg"), ("Load time (ms)", "avg")],
                     sort={"by": "m0", "dir": "asc"}),
        ]
    else:
        s = _Source(db, user_id, "SEO issues (latest audits)", {"dataset": "issues", "audits": "latest"})
        widgets = [
            s.widget("ctl_select", "Website", (0, 0, 3, 2), control_field="Website"),
            s.widget("ctl_select", "Severity", (3, 0, 3, 2), control_field="Severity"),
            s.widget("scorecard", "Issues", (0, 2, 4, 3), metrics=["*"]),
            s.widget("scorecard", "Different issues", (4, 2, 4, 3), metrics=[("Issue", "count_distinct")]),
            s.widget("scorecard", "Occurrences", (8, 2, 4, 3), metrics=[("Occurrences", "sum")]),
            s.widget("bar", "Issues by severity", (0, 5, 4, 7), ["Severity"], ["*"]),
            s.widget("pivot", "Category and severity", (4, 5, 8, 7), ["Category"], ["*"], breakdown="Severity"),
            s.widget("table", "Issues to fix", (0, 12, 12, 9), ["Issue", "Severity", "Category"],
                     [("Affected pages", "sum"), ("Occurrences", "sum")]),
        ]
    return template["name"], [{"id": uuid.uuid4().hex[:12], "name": "Page 1", "widgets": widgets}]


def starter(source: dict) -> list[dict]:
    """A first dashboard for any data source: totals, the trend, the biggest groups and a table."""
    fields = [f for f in source["fields"] if not f.get("hidden")]
    day = next((f["id"] for f in fields if f["type"] == "date" and not f.get("formula")), None)
    texts = [f for f in fields if f["type"] == "text" and not f.get("formula")]
    sums = [f for f in fields if f["type"] == "number" and not f.get("formula") and f["agg"] == "sum"]
    rates = [f for f in fields if f["type"] == "number" and f.get("formula")]
    metric = lambda f: {"field": f["id"], "agg": None if f.get("formula") else f["agg"]}  # noqa: E731
    main = [metric(f) for f in sums[:1]] or [{"field": "*"}]
    widgets, y = [], 0

    def add(type_: str, title: str, x: int, w: int, h: int, dims=(), metrics=(), **extra):
        widgets.append({
            "id": uuid.uuid4().hex[:12], "type": type_, "title": title, "x": x, "y": y, "w": w, "h": h, "source_id": str(source["_id"]),
            "dimensions": list(dims), "metrics": list(metrics), "date_field": day if metrics else None,
            "cross_filter": type_ in ("bar", "column", "donut", "treemap"), **extra})

    if day:
        widgets.append(_date((0, 0, 3, 2)))
    for i, f in enumerate(texts[:3]):
        add("ctl_select", f["name"], 3 * (i + bool(day)), 3, 2, control_field=f["id"])
    if widgets:
        y = 2
    add("scorecard", "Totals" if sums else "Records", 0, 6 if rates else 12, 3, metrics=[metric(f) for f in sums[:4]] or main)
    if rates:
        add("scorecard", "Rates", 6, 6, 3, metrics=[metric(f) for f in rates[:4]])
    y += 3
    if day:
        add("line", f"{sums[0]['name'] if sums else 'Records'} per day", 0, 12, 7, [{"field": day, "grain": "day"}], main)
        y += 7
    for i, f in enumerate(texts[:2]):
        add("bar", f"By {f['name'].lower()}", 6 * i, 6 if len(texts) > 1 else 12, 8, [{"field": f["id"]}], main, limit=10)
    if texts:
        y += 8
        add("table", "Details", 0, 12, 9, [{"field": f["id"]} for f in texts[:5]], [metric(f) for f in (sums[:4] + rates[:3])] or main)
    return [{"id": uuid.uuid4().hex[:12], "name": "Page 1", "widgets": widgets}]
