from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from app.database.ids import ObjectId
from app.database.ids import InvalidId
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.authentication.dependencies import get_current_user
from app.database.connection import get_database
from app.routers.report_routes import _extract_report_columns
from app.crawler.request_fetcher import fetch_page
from app.seo_analyzer.offpage_analyzer import run_offpage_analysis
from app.seo_analyzer.tech_detector import detect_technologies, known_technologies
from app.services.activity_log_service import log_system_event
from app.auto_fixer.platform_guide import add_guides, platform_view, resolve_platform
from app.services.module_access import catalog_for
from app.utils.security import is_safe_public_url

router = APIRouter(
    prefix="/seo",
    tags=["SEO Analysis"],
)


class OffPageRefreshRequest(BaseModel):
    competitors: list[str] = Field(default_factory=list, max_length=5)


def serialize_report(report):
    return {
        "id": str(report["_id"]),
        "website_id": report.get("website_id", ""),
        "website_url": report.get("website_url", ""),
        "score": report.get("score", 0),
        "grade": report.get("grade", "Not analysed"),
        **_extract_report_columns(report),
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
        "page_count": report.get("page_count", report.get("pages_scanned", 0)),
        "created_at": report.get("created_at"),
    }


def serialize_offpage(doc: dict | None) -> dict | None:
    if not doc:
        return None
    cleaned = dict(doc)
    if "_id" in cleaned:
        cleaned["id"] = str(cleaned.pop("_id"))
    return cleaned


def validate_website(website_id, user_id, db):
    try:
        website_object_id = ObjectId(website_id)
    except (InvalidId, TypeError):
        raise HTTPException(status_code=400, detail="Invalid website ID")

    website = db.websites.find_one({
        "_id": website_object_id,
        "user_id": user_id,
    })
    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    return website


# 1. GET LATEST SEO REPORT
@router.get("/report/{website_id}")
def get_seo_report(
    website_id: str,
    current_user: dict = Depends(get_current_user),
):
    db = get_database()
    validate_website(website_id, current_user["id"], db)

    report = db.reports.find_one(
        {"website_id": website_id, "user_id": current_user["id"]},
        sort=[("created_at", -1)],
    )

    if not report:
        return {
            "message": "No SEO report available yet",
            "report": None,
        }

    serialized = serialize_report(report)

    # Hydrate latest off-page snapshot if a standalone off-page refresh was run after the crawl
    latest_offpage = db.offpage_reports.find_one(
        {"website_id": website_id, "user_id": current_user["id"]},
        sort=[("created_at", -1)],
    )
    if latest_offpage:
        serialized["off_page_seo"] = serialize_offpage(latest_offpage)

    return {
        "message": "SEO report retrieved successfully",
        "report": serialized,
    }


# 1b. OPTIMIZATION MODULES (SEO, GEO, AEO, AIO, LLMO, SXO, Local, Technical, Entity, ASO, VSO, VEO, SMO, E-E-A-T)
@router.get("/modules")
def list_optimization_modules(current_user: dict = Depends(get_current_user)):
    """All modules, each with enabled/allowed flags for the signed-in user's plan."""
    return {"modules": catalog_for(get_database(), current_user)}


@router.get("/modules/{website_id}")
def get_module_results(
    website_id: str,
    current_user: dict = Depends(get_current_user),
):
    db = get_database()
    website = validate_website(website_id, current_user["id"], db)
    report = db.reports.find_one(
        {"website_id": website_id, "user_id": current_user["id"]},
        sort=[("created_at", -1)],
    )
    om = (report or {}).get("optimization_modules") or {}
    platform = resolve_platform((report or {}).get("technologies"), website.get("fix_platform") or "")
    return {
        "website_id": website_id,
        "website_url": website.get("url", ""),
        "report_id": str(report["_id"]) if report else None,
        "created_at": report.get("created_at") if report else None,
        "modules": catalog_for(db, current_user),
        "selected": om.get("selected") or [],
        "overall_score": om.get("overall_score"),
        "platform": platform_view(platform),
        "results": add_guides(om.get("results"), platform),
    }


# 1c. TECHNOLOGY STACK: what the latest audit found, and a free live check
def _latest_report(db, website_id: str, user_id: str) -> dict | None:
    return db.reports.find_one({"website_id": website_id, "user_id": user_id}, sort=[("created_at", -1)])


def _technology_view(report: dict | None) -> dict:
    stack = (report or {}).get("technologies") or None
    return {
        "technologies": stack,
        "checked_at": (stack or {}).get("checked_at") or (report.get("created_at") if stack else None),
        "known": known_technologies(),
    }


@router.get("/technologies/{website_id}")
def get_technologies(website_id: str, current_user: dict = Depends(get_current_user)):
    db = get_database()
    validate_website(website_id, current_user["id"], db)
    return _technology_view(_latest_report(db, website_id, current_user["id"]))


@router.post("/technologies/{website_id}/scan")
def scan_technologies(website_id: str, current_user: dict = Depends(get_current_user)):
    """Open the homepage and a few audited pages now and detect the technology again."""
    db = get_database()
    website = validate_website(website_id, current_user["id"], db)
    return rescan_technologies(db, website, current_user)


def rescan_technologies(db, website: dict, actor: dict) -> dict:
    """Detect again and save it on the latest audit. Used by the owner and by the super admin."""
    report = _latest_report(db, str(website["_id"]), website["user_id"])
    if not report:
        raise HTTPException(status_code=404, detail="Please analyse the website first")

    audited = db.report_pages.find(
        {"report_id": str(report["_id"]), "status_code": {"$gte": 200, "$lt": 400}}, {"url": 1}
    ).sort("url", 1).limit(4)
    urls = list(dict.fromkeys([website["url"], *(p["url"] for p in audited)]))
    urls = [u for u in urls if is_safe_public_url(u)]
    with ThreadPoolExecutor(max_workers=5) as pool:
        fetched = list(pool.map(lambda u: fetch_page(u, timeout_seconds=12), urls))
    pages = [
        {**p, "depth": i} for i, p in enumerate(fetched)
        if p.get("html") and 200 <= (p.get("status_code") or 0) < 400
    ]
    if not pages:
        raise HTTPException(status_code=502, detail="Your website did not open, so nothing was changed. Try again later.")

    stack = {**detect_technologies(pages), "checked_at": datetime.now(timezone.utc)}
    db.reports.update_one({"_id": report["_id"]}, {"$set": {"technologies": stack}})
    log_system_event(
        "technology_check",
        f"Checked the technology of {website['url']}: {stack['primary_platform'] or 'platform not identified'}",
        user_id=actor["id"],
        user_email=actor.get("email"),
        metadata={"website_id": str(website["_id"]), "found": stack["total"]},
        db=db,
    )
    return _technology_view({**report, "technologies": stack})


# 2. GET SEO ISSUES FOR A WEBSITE (supports filtering by severity, category, scope, pillar & pagination)
@router.get("/issues/{website_id}")
def get_seo_issues(
    website_id: str,
    severity: str | None = Query(default=None),
    category: str | None = Query(default=None),
    scope: str | None = Query(default=None),
    pillar: str | None = Query(default=None),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=200, ge=1, le=500),
    current_user: dict = Depends(get_current_user),
):
    db = get_database()
    validate_website(website_id, current_user["id"], db)

    report = db.reports.find_one(
        {"website_id": website_id, "user_id": current_user["id"]},
        sort=[("created_at", -1)],
    )

    if not report:
        return {
            "message": "No SEO issues available yet",
            "issues": [],
            "total": 0,
            "page": page,
            "limit": limit,
        }

    issues = list(report.get("issues", []))

    if severity and severity.lower() != "all":
        sev_lower = severity.lower()
        issues = [
            i for i in issues
            if str(i.get("severity", "")).lower() == sev_lower
        ]

    if category and category.lower() != "all":
        cat_lower = category.lower()
        issues = [
            i for i in issues
            if str(i.get("category", "")).lower() == cat_lower
        ]

    if scope and scope.lower() in ("website", "page"):
        sc_lower = scope.lower()
        issues = [
            i for i in issues
            if str(i.get("scope", "page")).lower() == sc_lower
        ]

    if pillar and pillar.lower() in ("on_page", "off_page"):
        p_lower = pillar.lower()
        issues = [
            i for i in issues
            if (
                "off_page"
                if i.get("pillar") == "off_page" or i.get("category") == "Off-Page SEO"
                else "on_page"
            ) == p_lower
        ]

    if search and search.strip():
        q = search.strip().lower()
        issues = [
            i for i in issues
            if q in str(i.get("title", "")).lower()
            or q in str(i.get("explanation", i.get("description", ""))).lower()
            or q in str(i.get("page_url", "")).lower()
            or any(q in str(u).lower() for u in (i.get("affected_pages") or []))
        ]

    total = len(issues)
    start = (page - 1) * limit
    paginated = issues[start : start + limit]

    return {
        "message": "SEO issues retrieved successfully",
        "website_id": website_id,
        "total": total,
        "page": page,
        "limit": limit,
        "issues": paginated,
    }


# 3. GET PAGINATED PAGE-WISE SEO ANALYSIS (fixed $and composition for search + status_filter)
@router.get("/pages/{website_id}")
def get_seo_pages(
    website_id: str,
    report_id: str | None = Query(default=None),
    search: str | None = Query(default=None),
    status_filter: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=25, ge=1, le=200),
    current_user: dict = Depends(get_current_user),
):
    db = get_database()
    validate_website(website_id, current_user["id"], db)

    if report_id and report_id.strip():
        target_report_id = report_id.strip()
    else:
        report = db.reports.find_one(
            {"website_id": website_id, "user_id": current_user["id"]},
            sort=[("created_at", -1)],
        )

        if not report:
            return {
                "pages": [],
                "total": 0,
                "page": page,
                "limit": limit,
                "total_pages": 1,
            }
        target_report_id = str(report["_id"])

    and_clauses: list[dict] = [
        {
            "report_id": target_report_id,
            "website_id": website_id,
            "user_id": current_user["id"],
        }
    ]

    if search and search.strip():
        and_clauses.append({
            "$or": [
                {"url": {"$regex": search.strip(), "$options": "i"}},
                {"title": {"$regex": search.strip(), "$options": "i"}},
            ]
        })

    if status_filter == "errors":
        and_clauses.append({
            "$or": [{"status_code": {"$gte": 400}}, {"status_code": None}]
        })
    elif status_filter == "healthy":
        and_clauses.append({"status_code": {"$gte": 200, "$lt": 400}})

    query = and_clauses[0] if len(and_clauses) == 1 else {"$and": and_clauses}

    total = db.report_pages.count_documents(query)
    skip = (page - 1) * limit
    cursor = (
        db.report_pages.find(query)
        .sort([("score", 1), ("url", 1)])
        .skip(skip)
        .limit(limit)
    )

    pages = []
    for doc in cursor:
        doc["id"] = str(doc.pop("_id"))
        pages.append(doc)

    total_pages = max(1, (total + limit - 1) // limit)

    return {
        "report_id": target_report_id,
        "pages": pages,
        "total": total,
        "page": page,
        "limit": limit,
        "total_pages": total_pages,
    }


# 4. GET LATEST OFF-PAGE SEO REPORT
@router.get("/offpage/{website_id}")
def get_offpage_report(
    website_id: str,
    current_user: dict = Depends(get_current_user),
):
    db = get_database()
    validate_website(website_id, current_user["id"], db)

    latest = db.offpage_reports.find_one(
        {"website_id": website_id, "user_id": current_user["id"]},
        sort=[("created_at", -1)],
    )
    if latest:
        return {
            "message": "Off-Page SEO report retrieved successfully",
            "off_page_seo": serialize_offpage(latest),
        }

    report = db.reports.find_one(
        {"website_id": website_id, "user_id": current_user["id"]},
        sort=[("created_at", -1)],
    )
    if report and report.get("off_page_seo"):
        return {
            "message": "Off-Page SEO report retrieved successfully",
            "off_page_seo": report["off_page_seo"],
        }

    return {
        "message": "No Off-Page SEO report available yet",
        "off_page_seo": None,
    }


# 5. REFRESH OFF-PAGE SEO METRICS & COMPETITOR BACKLINK COMPARISON
@router.post("/offpage/refresh/{website_id}")
def refresh_offpage_report(
    website_id: str,
    payload: OffPageRefreshRequest | None = None,
    current_user: dict = Depends(get_current_user),
):
    db = get_database()
    website = validate_website(website_id, current_user["id"], db)
    competitors = payload.competitors if payload else []

    prev_offpage = db.offpage_reports.find_one(
        {"website_id": website_id, "user_id": current_user["id"]},
        sort=[("created_at", -1)],
    )

    offpage_data = run_offpage_analysis(
        website_url=website["url"],
        pages=[],
        external_status_map={},
        competitors=competitors,
        previous_snapshot=prev_offpage,
    )

    # Preserve previously crawled social profiles & local citations when refreshing standalone without re-crawl
    if prev_offpage:
        prev_social = prev_offpage.get("social_and_brand") or {}
        if prev_social.get("profiles"):
            offpage_data["social_and_brand"]["profiles"] = prev_social["profiles"]
            offpage_data["social_and_brand"]["profiles_count"] = prev_social.get("profiles_count", len(prev_social["profiles"]))
            offpage_data["social_and_brand"]["same_as_count"] = prev_social.get("same_as_count", 0)
        prev_local = prev_offpage.get("local_citations") or {}
        if prev_local.get("nap") or prev_local.get("directory_citations"):
            offpage_data["local_citations"]["nap"] = prev_local.get("nap", offpage_data["local_citations"]["nap"])
            offpage_data["local_citations"]["has_local_business_schema"] = prev_local.get("has_local_business_schema", False)
            offpage_data["local_citations"]["has_organization_schema"] = prev_local.get("has_organization_schema", False)
            offpage_data["local_citations"]["directory_citations"] = prev_local.get("directory_citations", [])
        if prev_offpage.get("issues") and not offpage_data.get("issues"):
            offpage_data["issues"] = prev_offpage["issues"]
            offpage_data["severity_counts"] = prev_offpage.get("severity_counts", offpage_data["severity_counts"])

    now = datetime.now(timezone.utc)
    doc = {
        **offpage_data,
        "website_id": website_id,
        "user_id": current_user["id"],
        "website_url": website["url"],
        "created_at": now,
    }
    res = db.offpage_reports.insert_one(doc)
    doc["_id"] = res.inserted_id

    # Update latest report's off_page_seo reference if a report exists
    latest_report = db.reports.find_one(
        {"website_id": website_id, "user_id": current_user["id"]},
        sort=[("created_at", -1)],
    )
    if latest_report:
        db.reports.update_one(
            {"_id": latest_report["_id"]},
            {"$set": {"off_page_seo": offpage_data}},
        )

    return {
        "message": "Off-Page SEO data refreshed successfully",
        "off_page_seo": serialize_offpage(doc),
    }
