"""Module: website_routes. Add implementation here."""

from datetime import datetime, timezone

from app.database.ids import ObjectId
from app.database.ids import InvalidId

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, HttpUrl

from app.database.connection import get_database
from app.authentication.dependencies import get_current_user
from app.services.activity_log_service import log_system_event
from app.services.subscription_service import enforce_website_limit


router = APIRouter(prefix="/websites", tags=["Websites"])


class WebsiteCreate(BaseModel):
    url: HttpUrl
    name: str | None = None


def serialize_website(website):
    return {
        "id": str(website["_id"]),
        "name": website.get("name"),
        "url": website["url"],
        "status": website.get("status", "active"),
        "created_at": website.get("created_at")
    }


@router.post("/")
def add_website(
    data: WebsiteCreate,
    current_user: dict = Depends(get_current_user)
):
    db = get_database()

    website_url = str(data.url).rstrip("/")

    existing = db.websites.find_one({
        "user_id": current_user["id"],
        "url": website_url
    })

    if existing:
        raise HTTPException(
            status_code=409,
            detail="Website already exists"
        )

    enforce_website_limit(db, current_user)

    website = {
        "user_id": current_user["id"],
        "name": data.name or website_url,
        "url": website_url,
        "status": "active",
        "created_at": datetime.now(timezone.utc)
    }

    result = db.websites.insert_one(website)

    website["_id"] = result.inserted_id

    log_system_event(
        "website_registration",
        f"Registered website {website_url}",
        user_id=current_user["id"],
        user_email=current_user.get("email"),
        metadata={"website_id": str(result.inserted_id), "url": website_url},
        db=db,
    )

    return {
        "message": "Website added successfully",
        "website": serialize_website(website)
    }


@router.get("/")
def get_websites(
    current_user: dict = Depends(get_current_user)
):
    db = get_database()

    websites = list(
        db.websites.find({
            "user_id": current_user["id"]
        }).sort("created_at", -1)
    )

    # Latest audit and number of audits per website
    latest: dict[str, dict] = {}
    counts: dict[str, int] = {}
    for rep in db.reports.find(
        {"user_id": current_user["id"]},
        {"website_id": 1, "score": 1, "grade": 1, "created_at": 1, "seo_errors": 1, "optimization_modules": 1},
    ).sort("created_at", -1):
        wid = str(rep.get("website_id") or "")
        counts[wid] = counts.get(wid, 0) + 1
        latest.setdefault(wid, rep)

    rows = []
    for site in websites:
        row = serialize_website(site)
        rep = latest.get(row["id"]) or {}
        rows.append({
            **row,
            "audit_count": counts.get(row["id"], 0),
            "last_audit_at": rep.get("created_at"),
            "latest_score": rep.get("score"),
            "latest_grade": rep.get("grade"),
            "latest_issues": rep.get("seo_errors"),
            "module_score": (rep.get("optimization_modules") or {}).get("overall_score"),
        })

    return {"websites": rows}


@router.delete("/{website_id}")
def delete_website(
    website_id: str,
    current_user: dict = Depends(get_current_user)
):
    db = get_database()

    try:
        object_id = ObjectId(website_id)
    except InvalidId:
        raise HTTPException(
            status_code=400,
            detail="Invalid website ID"
        )

    site = db.websites.find_one({"_id": object_id, "user_id": current_user["id"]}) or {}

    result = db.websites.delete_one({
        "_id": object_id,
        "user_id": current_user["id"]
    })

    if result.deleted_count == 0:
        raise HTTPException(
            status_code=404,
            detail="Website not found"
        )

    # Also remove its stored reports, page analyses, crawl jobs, and fixes
    reports_deleted = db.reports.delete_many({
        "website_id": website_id,
        "user_id": current_user["id"]
    }).deleted_count

    # Keep a record for the super admin (System Logs) of what the customer removed
    log_system_event(
        "website_deleted",
        f"Deleted website {site.get('url', website_id)} and {reports_deleted} audit report(s)",
        user_id=current_user["id"],
        user_email=current_user.get("email"),
        metadata={"website_id": website_id, "url": site.get("url", ""), "reports_deleted": reports_deleted},
        db=db,
    )

    db.report_pages.delete_many({
        "website_id": website_id,
        "user_id": current_user["id"]
    })

    db.report_shares.delete_many({
        "website_id": website_id,
        "user_id": current_user["id"]
    })

    db.offpage_reports.delete_many({
        "website_id": website_id,
        "user_id": current_user["id"]
    })

    db.crawl_jobs.delete_many({
        "website_id": website_id,
        "user_id": current_user["id"]
    })

    db.fixes.delete_many({
        "website_id": website_id,
        "user_id": current_user["id"]
    })

    return {
        "message": "Website deleted successfully"
    }
