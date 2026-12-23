"""Module: report_routes.
Sortable, date-filterable SEO report history with structured KPI columns stored in MySQL.
"""

from datetime import datetime, time, timedelta, timezone

from app.database.ids import ObjectId
from app.database.ids import InvalidId
from fastapi import APIRouter, Depends, HTTPException, Query

from app.authentication.dependencies import get_current_user
from app.database.connection import get_database

router = APIRouter(prefix="/reports", tags=["SEO Reports"])

SORTABLE_FIELDS = {
    "created_at": "created_at",
    "date": "created_at",
    "score": "score",
    "module_score": "optimization_modules.overall_score",
    "total_pages_crawled": "total_pages_crawled",
    "pages_scanned": "pages_scanned",
    "seo_errors": "seo_errors",
    "critical_issues": "critical_issues",
    "missing_meta_descriptions": "missing_meta_descriptions",
    "broken_links": "broken_links",
    "avg_ttfb_ms": "avg_ttfb_ms",
}


def _extract_report_columns(report: dict) -> dict:
    """Return structured KPI columns from the stored report (with safe fallback for older docs)."""
    issues = report.get("issues") or []
    summary = report.get("summary") or {}
    crawl_stats = report.get("crawl_stats") or {}

    total_pages_crawled = (
        report.get("total_pages_crawled")
        if report.get("total_pages_crawled") is not None
        else (crawl_stats.get("crawled_urls") or report.get("pages_scanned") or 0)
    )
    seo_errors = (
        report.get("seo_errors")
        if report.get("seo_errors") is not None
        else (summary.get("total_issues") if summary.get("total_issues") is not None else len(issues))
    )

    if report.get("critical_issues") is not None:
        critical_issues = report["critical_issues"]
    else:
        crit = summary.get("critical") if summary.get("critical") is not None else sum(1 for i in issues if i.get("severity") == "Critical")
        high = summary.get("high") if summary.get("high") is not None else sum(1 for i in issues if i.get("severity") == "High")
        critical_issues = int(crit) + int(high)

    if report.get("missing_meta_descriptions") is not None:
        missing_meta = report["missing_meta_descriptions"]
    else:
        mm = next((i for i in issues if str(i.get("title", "")).lower() == "missing meta description"), None)
        missing_meta = int(mm.get("affected_count") or len(mm.get("affected_pages") or [])) if mm else 0

    if report.get("broken_links") is not None:
        broken_links = report["broken_links"]
    else:
        bset = set()
        for iss in issues:
            t = str(iss.get("title", "")).lower()
            if "broken internal" in t or "broken external" in t:
                for lnk in iss.get("affected_links") or []:
                    u = lnk if isinstance(lnk, str) else (lnk.get("url") if isinstance(lnk, dict) else "")
                    if u:
                        bset.add(u)
        broken_links = len(bset)

    median_ttfb_ms = (
        report.get("median_ttfb_ms")
        if report.get("median_ttfb_ms") is not None
        else summary.get("median_ttfb_ms")
    )
    avg_ttfb_ms = (
        median_ttfb_ms
        if median_ttfb_ms is not None
        else (
            report.get("avg_ttfb_ms")
            if report.get("avg_ttfb_ms") is not None
            else summary.get("avg_ttfb_ms")
        )
    )
    created_at = report.get("created_at")
    report_date = report.get("report_date") or (
        created_at.strftime("%Y-%m-%d") if isinstance(created_at, datetime) else ""
    )

    return {
        "report_date": report_date,
        "total_pages_crawled": total_pages_crawled,
        "seo_errors": seo_errors,
        "critical_issues": critical_issues,
        "missing_meta_descriptions": missing_meta,
        "broken_links": broken_links,
        "median_ttfb_ms": median_ttfb_ms,
        "avg_ttfb_ms": avg_ttfb_ms,
        "avg_load_time_ms": report.get("avg_load_time_ms"),
        "organic_traffic": report.get("organic_traffic"),
    }


@router.get("/history")
def get_report_history(
    website_id: str | None = Query(default=None),
    start_date: str | None = Query(default=None, description="YYYY-MM-DD"),
    end_date: str | None = Query(default=None, description="YYYY-MM-DD"),
    sort_by: str = Query(default="created_at"),
    sort_order: str = Query(default="desc"),
    limit: int = Query(default=100, ge=1, le=500),
    tz_offset: int = Query(default=0, ge=-840, le=840, description="Minutes behind UTC, as JavaScript getTimezoneOffset()"),
    current_user: dict = Depends(get_current_user),
):
    db = get_database()
    query: dict = {"user_id": current_user["id"]}

    if website_id and website_id.strip():
        query["website_id"] = website_id.strip()

    date_filter: dict = {}
    if start_date and start_date.strip():
        try:
            dt_start = datetime.combine(
                datetime.strptime(start_date.strip(), "%Y-%m-%d").date(),
                time.min,
                tzinfo=timezone.utc,
            )
            date_filter["$gte"] = dt_start + timedelta(minutes=tz_offset)
        except ValueError:
            raise HTTPException(status_code=400, detail="start_date must be YYYY-MM-DD")

    if end_date and end_date.strip():
        try:
            dt_end = datetime.combine(
                datetime.strptime(end_date.strip(), "%Y-%m-%d").date(),
                time.max,
                tzinfo=timezone.utc,
            )
            date_filter["$lte"] = dt_end + timedelta(minutes=tz_offset)
        except ValueError:
            raise HTTPException(status_code=400, detail="end_date must be YYYY-MM-DD")

    if date_filter:
        query["created_at"] = date_filter

    sort_field = SORTABLE_FIELDS.get(sort_by.strip().lower(), "created_at")
    direction = 1 if sort_order.strip().lower() == "asc" else -1

    reports = list(
        db.reports.find(query).sort([(sort_field, direction), ("created_at", -1)]).limit(limit)
    )

    site_names = {
        str(w["_id"]): w.get("name", "")
        for w in db.websites.find({"user_id": current_user["id"]}, {"name": 1})
    }

    history = []
    for report in reports:
        cols = _extract_report_columns(report)
        score = report.get("score", 0)
        om = report.get("optimization_modules") or {}
        history.append({
            "id": str(report["_id"]),
            "website_id": report.get("website_id"),
            "website_url": report.get("website_url"),
            "website_name": site_names.get(str(report.get("website_id")), ""),
            "module_score": om.get("overall_score"),
            "modules": list(om.get("results") or {}),
            "score": score,
            "seo_score": score,
            "grade": report.get("grade", "Not analysed"),
            "issue_count": cols["seo_errors"],
            "pages_scanned": cols["total_pages_crawled"],
            **cols,
            "created_at": report.get("created_at"),
        })

    return {
        "reports": history,
        "total": len(history),
        "sort_by": sort_field,
        "sort_order": "asc" if direction == 1 else "desc",
    }


@router.get("/{report_id}")
def get_report_by_id(
    report_id: str,
    current_user: dict = Depends(get_current_user),
):
    db = get_database()

    try:
        object_id = ObjectId(report_id)
    except (InvalidId, TypeError):
        raise HTTPException(status_code=400, detail="Invalid report ID")

    report = db.reports.find_one({
        "_id": object_id,
        "user_id": current_user["id"],
    })

    if not report:
        raise HTTPException(status_code=404, detail="Report not found")

    cols = _extract_report_columns(report)

    return {
        "report": {
            "id": str(report["_id"]),
            "website_id": report.get("website_id", ""),
            "website_url": report.get("website_url", ""),
            "score": report.get("score", 0),
            "grade": report.get("grade", "Not analysed"),
            **cols,
            "category_scores": report.get("category_scores", {}),
            "crawl_stats": report.get("crawl_stats", {}),
            "issues": report.get("issues", []),
            "recommended_improvements": report.get("recommended_improvements", []),
            "summary": report.get("summary", {}),
            "on_page_seo": report.get("on_page_seo", {}),
            "off_page_seo": report.get("off_page_seo", {}),
            "technologies": report.get("technologies", {}),
            "optimization_modules": report.get("optimization_modules", {}),
            "pages_scanned": report.get("pages_scanned", 0),
            "created_at": report.get("created_at"),
        }
    }
