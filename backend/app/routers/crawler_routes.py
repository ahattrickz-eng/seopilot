from app.database.ids import ObjectId
from app.database.ids import InvalidId
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.authentication.dependencies import get_current_user
from app.authentication.roles import is_super_admin
from app.database.connection import get_database
from app.services.activity_log_service import log_system_event
from app.services.crawl_job_manager import (
    get_latest_crawl_status,
    save_complete_audit_report,
    start_background_crawl,
    stop_active_crawl,
)
from app.services.crawl_service import run_seo_analysis
from app.services.subscription_service import enforce_report_limit
from app.seo_analyzer.optimization_modules import MODULE_IDS
from app.services.module_access import resolve_selection

router = APIRouter(
    prefix="/crawler",
    tags=["Website Crawler"],
)


class CrawlRequest(BaseModel):
    website_id: str = Field(min_length=1)
    max_pages: int | None = Field(default=None, ge=0)
    max_depth: int | None = Field(default=None, ge=1, le=50)
    timeout_seconds: int | None = Field(default=None, ge=5, le=60)
    crawl_delay: float | None = Field(default=None, ge=0.0, le=5.0)
    concurrency: int | None = Field(default=None, ge=1, le=10)
    max_duration_seconds: int | None = Field(default=None, ge=0)
    respect_robots: bool | None = None
    async_mode: bool = True
    # Optimization modules to audit: any of seo, geo, aeo, aio, llmo, sxo, local, technical, entity, aso, vso, veo, smo, eeat.
    # Empty or missing = all of them.
    modules: list[str] | None = Field(default=None, max_length=len(MODULE_IDS))


def _validate_owned_website(website_id: str, user_id: str, db):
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


@router.post("/start")
def start_crawl(
    data: CrawlRequest,
    current_user: dict = Depends(get_current_user),
):
    db = get_database()
    website = _validate_owned_website(data.website_id, current_user["id"], db)

    # Enforce subscription SEO report quota (e.g. Basic plan max 2 reports)
    enforce_report_limit(db, current_user)

    # Respect plan page crawl cap when configured (> 0)
    plan_max_pages = int((current_user.get("subscription") or {}).get("limits", {}).get("max_crawl_pages", 0))
    effective_max_pages = data.max_pages
    if not is_super_admin(current_user) and plan_max_pages > 0:
        if effective_max_pages is None or effective_max_pages == 0 or effective_max_pages > plan_max_pages:
            effective_max_pages = plan_max_pages

    options = {
        "max_pages": effective_max_pages,
        "max_depth": data.max_depth,
        "timeout_seconds": data.timeout_seconds,
        "crawl_delay": data.crawl_delay,
        "concurrency": data.concurrency,
        "max_duration_seconds": data.max_duration_seconds,
        "respect_robots": data.respect_robots,
        "modules": resolve_selection(db, current_user, data.modules),
    }

    log_system_event(
        "seo_audit",
        f"Started SEO audit for {website['url']}",
        user_id=current_user["id"],
        user_email=current_user.get("email"),
        metadata={
            "website_id": data.website_id,
            "url": website["url"],
            "async_mode": data.async_mode,
            "max_pages": effective_max_pages,
            "modules": options["modules"],
        },
        db=db,
    )

    # Non-blocking background crawl (default)
    if data.async_mode:
        job = start_background_crawl(
            user_id=current_user["id"],
            website_id=data.website_id,
            website_url=website["url"],
            options=options,
        )
        return {
            "message": "Website crawl started in background",
            "async": True,
            "job_id": job["job_id"],
            "status": job["status"],
            "progress": job,
        }

    # Optional synchronous mode for direct API callers
    try:
        audit_result = run_seo_analysis(
            url=website["url"],
            max_pages=effective_max_pages,
            max_depth=data.max_depth,
            timeout_seconds=data.timeout_seconds,
            crawl_delay=data.crawl_delay,
            concurrency=data.concurrency,
            max_duration_seconds=data.max_duration_seconds,
            respect_robots=data.respect_robots,
            modules=options["modules"],
        )
    except Exception as err:
        log_system_event(
            "api_error",
            f"Synchronous SEO audit failed for {website['url']}: {err}",
            user_id=current_user["id"],
            user_email=current_user.get("email"),
            severity="error",
            metadata={"website_id": data.website_id, "url": website["url"]},
            db=db,
        )
        raise HTTPException(
            status_code=502,
            detail=f"Website crawling and SEO analysis failed: {str(err)}",
        )

    saved_report = save_complete_audit_report(
        db=db,
        user_id=current_user["id"],
        website_id=data.website_id,
        website_url=website["url"],
        audit_result=audit_result,
    )

    return {
        "message": "Website analysis completed successfully",
        "async": False,
        "crawl_id": saved_report["id"],
        "report": saved_report,
    }


@router.get("/status/{website_id}")
def crawl_status(
    website_id: str,
    current_user: dict = Depends(get_current_user),
):
    db = get_database()
    _validate_owned_website(website_id, current_user["id"], db)
    status = get_latest_crawl_status(website_id, current_user["id"])
    return status


@router.post("/stop/{website_id}")
def stop_crawl(
    website_id: str,
    current_user: dict = Depends(get_current_user),
):
    db = get_database()
    _validate_owned_website(website_id, current_user["id"], db)
    return stop_active_crawl(website_id, current_user["id"])
