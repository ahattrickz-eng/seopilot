"""Super admin: audit any customer website with the optimization modules and fix the results.

Audits run on behalf of the website owner (the report is saved to their account, so they see it too)
but are not counted against their plan's report limit. Admin AI fix plans do not use credits.
"""

from __future__ import annotations

from app.database.ids import ObjectId
from app.database.ids import InvalidId
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.ai_engine.ai_client import AIUnavailable
from app.ai_engine.ai_solver import ask_seo_assistant
from app.authentication.dependencies import require_super_admin
from app.database.connection import get_database
from app.seo_analyzer.optimization_modules import MODULE_IDS, MODULES, build_module_fix_request
from app.services.activity_log_service import log_system_event
from app.services.crawl_job_manager import get_latest_crawl_status, start_background_crawl
from app.auto_fixer.platform_guide import add_guides, platform_view, resolve_platform
from app.services.module_access import get_module_config

router = APIRouter(
    prefix="/admin",
    tags=["Super Admin: Optimization modules"],
    dependencies=[Depends(require_super_admin)],
)


class AdminModuleAuditRequest(BaseModel):
    modules: list[str] | None = Field(default=None, max_length=len(MODULE_IDS))
    max_pages: int | None = Field(default=25, ge=0, le=1000)


class AdminModuleFixRequest(BaseModel):
    module_id: str = Field(min_length=2, max_length=20)
    check_id: str | None = Field(default=None, max_length=40)


def _site(db, website_id: str) -> dict:
    try:
        site = db.websites.find_one({"_id": ObjectId(website_id)})
    except (InvalidId, TypeError):
        raise HTTPException(status_code=400, detail="Invalid website id")
    if not site:
        raise HTTPException(status_code=404, detail="Website not found")
    return site


def _latest_report(db, website_id: str) -> dict | None:
    return db.reports.find_one({"website_id": website_id}, sort=[("created_at", -1)])


def _admin_catalog(db) -> list[dict]:
    config = get_module_config(db)["modules"]
    return [
        {**m, "enabled": config[m["id"]]["enabled"], "allowed": config[m["id"]]["enabled"],
         "reason": "" if config[m["id"]]["enabled"] else "disabled", "plans": config[m["id"]]["plans"]}
        for m in MODULES
    ]


@router.get("/websites/{website_id}/modules")
def admin_website_modules(website_id: str):
    db = get_database()
    site = _site(db, website_id)
    owner = None
    try:
        owner = db.users.find_one({"_id": ObjectId(site.get("user_id"))}, {"email": 1, "name": 1, "subscription": 1})
    except (InvalidId, TypeError):
        pass
    report = _latest_report(db, website_id)
    om = (report or {}).get("optimization_modules") or {}
    platform = resolve_platform((report or {}).get("technologies"), site.get("fix_platform") or "")
    return {
        "website_id": website_id,
        "website_url": site.get("url", ""),
        "owner": {
            "id": site.get("user_id", ""),
            "email": (owner or {}).get("email", ""),
            "name": (owner or {}).get("name", ""),
            "plan": ((owner or {}).get("subscription") or {}).get("plan", ""),
        },
        "report_id": str(report["_id"]) if report else None,
        "created_at": report.get("created_at") if report else None,
        "modules": _admin_catalog(db),
        "selected": om.get("selected") or [],
        "overall_score": om.get("overall_score"),
        "platform": platform_view(platform),
        "results": add_guides(om.get("results"), platform),
    }


@router.post("/websites/{website_id}/modules/audit")
def admin_run_module_audit(
    website_id: str,
    data: AdminModuleAuditRequest,
    current_admin: dict = Depends(require_super_admin),
):
    db = get_database()
    site = _site(db, website_id)
    config = get_module_config(db)["modules"]
    enabled = [m for m in MODULE_IDS if config[m]["enabled"]]
    wanted = {str(x).lower() for x in (data.modules or enabled)}
    chosen = [m for m in enabled if m in wanted]
    if not chosen:
        raise HTTPException(status_code=400, detail="Choose at least one module that is switched on.")

    job = start_background_crawl(
        user_id=site.get("user_id", ""),
        website_id=website_id,
        website_url=site["url"],
        options={"max_pages": data.max_pages, "modules": chosen},
    )
    log_system_event(
        "admin_module_audit",
        f"Admin started a module audit for {site['url']} ({', '.join(chosen)})",
        user_id=current_admin.get("id"),
        user_email=current_admin.get("email"),
        metadata={"website_id": website_id, "owner_id": site.get("user_id"), "modules": chosen, "max_pages": data.max_pages},
        db=db,
    )
    return {"message": "Module audit started", "modules": chosen, "progress": job}


@router.get("/websites/{website_id}/modules/status")
def admin_module_audit_status(website_id: str):
    db = get_database()
    site = _site(db, website_id)
    return get_latest_crawl_status(website_id, site.get("user_id", ""))


@router.post("/websites/{website_id}/modules/ai-fix")
def admin_module_ai_fix(
    website_id: str,
    data: AdminModuleFixRequest,
    current_admin: dict = Depends(require_super_admin),
):
    db = get_database()
    site = _site(db, website_id)
    report = _latest_report(db, website_id)
    module = (((report or {}).get("optimization_modules") or {}).get("results") or {}).get(data.module_id)
    if not module:
        raise HTTPException(status_code=404, detail="This module was not part of the latest audit. Run an audit with it selected.")
    try:
        issues, question = build_module_fix_request(module, data.check_id)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))
    try:
        result = ask_seo_assistant(website_url=site["url"], score=module.get("score") or 0, issues=issues, question=question)
    except AIUnavailable as error:
        raise HTTPException(status_code=503, detail=f"The AI could not answer ({'; '.join(error.reasons)}). Check the AI keys and models in Platform Settings.")

    log_system_event(
        "ai_request",
        f"Admin AI {module['short']} fix plan for {site['url']}",
        user_id=current_admin.get("id"),
        user_email=current_admin.get("email"),
        metadata={"operation": "admin_module_fix", "website_id": website_id, "module": data.module_id,
                  "check": data.check_id, "credits_deducted": 0},
        db=db,
    )
    return {"module_id": data.module_id, "check_id": data.check_id, "engine": result["engine"],
            "answer": result["answer"], "credits_deducted": 0, "credits_remaining": None}
