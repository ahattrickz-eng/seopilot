"""The user's own SEO data from this app, always up to date."""

from __future__ import annotations

from app.analytics.connectors.base import MAX_ROWS, ConfigField, Connector, Context, register
from app.analytics.types import Table, plain

DATASETS = [
    {"value": "audits", "label": "Audits (one row per audit)"},
    {"value": "pages", "label": "Pages (one row per crawled page)"},
    {"value": "issues", "label": "Issues (one row per issue found)"},
    {"value": "fixes", "label": "Fixes (one row per code fix)"},
    {"value": "credits", "label": "AI credit use (one row per transaction)"},
]

# column name, stored field, default aggregation
_AUDIT = [
    ("SEO score", "score", "avg"), ("Grade", "grade", None),
    ("Pages crawled", "total_pages_crawled", "sum"), ("Issues", "seo_errors", "sum"),
    ("Critical issues", "critical_issues", "sum"), ("Missing descriptions", "missing_meta_descriptions", "sum"),
    ("Broken links", "broken_links", "sum"), ("Server response (ms)", "median_ttfb_ms", "avg"),
    ("Load time (ms)", "avg_load_time_ms", "avg"),
]
_SCORES = [("On-page", "on_page"), ("Technical", "technical"), ("Content", "content"), ("Images", "image"),
           ("Links", "link"), ("Mobile", "mobile"), ("Performance", "performance"), ("Advanced", "advanced")]
_PAGE = [
    ("Page", "url", None), ("Title", "title", None), ("Status code", "status_code", None),
    ("Page score", "score", "avg"), ("Issues", "issue_count", "sum"), ("Word count", "word_count", "avg"),
    ("Server response (ms)", "ttfb_ms", "avg"), ("Load time (ms)", "load_time_ms", "avg"),
    ("HTML size (KB)", "html_size_kb", "avg"), ("Click depth", "depth", "avg"),
    ("Title length", "title_length", "avg"), ("Description length", "meta_description_length", "avg"),
    ("H1 count", "h1_count", "sum"), ("Internal links", "internal_links_count", "sum"),
    ("External links", "external_links_count", "sum"), ("Images", "images_count", "sum"),
    ("Images without alt", "missing_alt_count", "sum"), ("Has schema", "has_schema", None),
    ("Is noindex", "is_noindex", None),
]
_ISSUE = [
    ("Issue", "title", None), ("Severity", "severity", None), ("Category", "category", None),
    ("Scope", "scope", None), ("Page", "page_url", None),
    ("Affected pages", "affected_pages_count", "sum"), ("Occurrences", "total_occurrences", "sum"),
]
_FIX = [("Issue", "issue_title", None), ("Fix type", "fix_type", None), ("Severity", "severity", None),
        ("Status", "status", None), ("Pages", "page_count", "sum")]
_CREDIT = [("Operation", "operation_name", None), ("Type", "transaction_type", None), ("Status", "status", None),
           ("Credits used", "credits_deducted", "sum"), ("Credits added", "credits_added", "sum"),
           ("Balance after", "credits_after", "min")]


@register
class SeoDataConnector(Connector):
    id = "seo_data"
    name = "SEO Pilot data"
    category = "Built in"
    description = "Your audits, pages, issues, fixes and credit use. Always up to date."
    live = True

    def fields_for(self, ctx: Context) -> list[ConfigField]:
        sites = [{"value": "", "label": "All my websites"}] + [
            {"value": str(s["_id"]), "label": s.get("name") or s.get("url", "")}
            for s in ctx.db.websites.find({"user_id": ctx.user_id})
        ]
        return [
            ConfigField("dataset", "Data", "select", default="audits", options=DATASETS),
            ConfigField("website_id", "Website", "select", required=False, options=sites),
            ConfigField("audits", "Audits to include", "select", default="all", options=[
                {"value": "all", "label": "Every audit (to see changes over time)"},
                {"value": "latest", "label": "Only the latest audit of each website"},
            ]),
        ]

    def fetch(self, config: dict, ctx: Context) -> Table:
        dataset = config["dataset"]
        mine = {"user_id": ctx.user_id}
        if config.get("website_id") and dataset != "credits":
            mine["website_id"] = config["website_id"]

        if dataset == "credits":
            return self._flat(ctx.db.credit_transactions.find(mine), _CREDIT, None, "Date")

        names = {str(s["_id"]): (s.get("name") or s.get("url", ""))
                 for s in ctx.db.websites.find({"user_id": ctx.user_id})}
        if dataset == "fixes":
            return self._flat(ctx.db.fixes.find(mine), _FIX, names, "Found on")

        reports = list(ctx.db.reports.find(mine).sort("created_at", -1))
        if config.get("audits") == "latest":
            seen: set[str] = set()
            reports = [r for r in reports if not (r.get("website_id") in seen or seen.add(r.get("website_id")))]

        if dataset == "audits":
            spec = _AUDIT + [(f"{label} score", f"category_scores.{key}", "avg") for label, key in _SCORES]
            return self._flat(reports, spec, names, "Audit date")
        if dataset == "issues":
            issues = [
                {**issue, "website_id": r.get("website_id"), "created_at": r.get("created_at")}
                for r in reports for issue in r.get("issues") or []
            ]
            return self._flat(issues, _ISSUE, names, "Audit date")

        dates = {str(r["_id"]): r.get("created_at") for r in reports}
        pages = (
            {**p, "created_at": dates[p["report_id"]]}
            for p in ctx.db.report_pages.find(mine) if p.get("report_id") in dates
        )
        return self._flat(pages, _PAGE, names, "Audit date")

    @staticmethod
    def _flat(docs, spec: list[tuple], names: dict[str, str] | None, date_label: str) -> Table:
        def read(doc: dict, path: str):
            for part in path.split("."):
                doc = doc.get(part) if isinstance(doc, dict) else None
            return None if isinstance(doc, (dict, list)) else plain(doc)

        with_site = names is not None
        columns = [date_label] + (["Website"] if with_site else []) + [c for c, _, _ in spec]
        rows, truncated = [], False
        for doc in docs:
            if len(rows) >= MAX_ROWS:
                truncated = True
                break
            site = [names.get(str(doc.get("website_id")), "Deleted website")] if with_site else []
            rows.append([plain(doc.get("created_at"))] + site + [read(doc, path) for _, path, _ in spec])
        types = {date_label: "date", "Website": "text"}
        for column, path, agg in spec:
            types[column] = "boolean" if path.startswith(("has_", "is_")) else "number" if agg else "text"
        return Table(columns, rows, types=types, aggs={c: agg for c, _, agg in spec if agg}, truncated=truncated)
