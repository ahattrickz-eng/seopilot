"""Module: share_routes.
Share links: the owner creates a secret link to one audit report, and anyone with the
link can view that report without signing in, until it expires or is turned off.
"""

import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal

from app.database.ids import ObjectId
from app.database.ids import InvalidId
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

from app.authentication.dependencies import get_current_user
from app.database.connection import get_database
from app.routers.report_routes import _extract_report_columns
from app.services.activity_log_service import log_system_event

router = APIRouter(tags=["Shared Reports"])

TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{43}$")
LINK_CLOSED = "This link is not available. It may have expired or been turned off by its owner."

# Only these fields ever leave through a public link
PUBLIC_REPORT_FIELDS = (
    "website_url", "score", "grade", "category_scores", "crawl_stats", "issues",
    "recommended_improvements", "summary", "on_page_seo", "off_page_seo", "technologies",
    "optimization_modules", "pages_scanned", "created_at",
)
PRIVATE_PAGE_FIELDS = ("_id", "user_id", "website_id", "report_id")


class ShareRequest(BaseModel):
    days: Literal[7, 30, 90] | None = 30  # None = no end date


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _is_open(share: dict | None) -> bool:
    if not share:
        return False
    expires = share.get("expires_at")
    return expires is None or _utc(expires) > _now()


def _own_report(db, report_id: str, user_id: str) -> dict:
    try:
        object_id = ObjectId(report_id)
    except (InvalidId, TypeError):
        raise HTTPException(status_code=400, detail="Invalid report ID")
    report = db.reports.find_one({"_id": object_id, "user_id": user_id})
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    return report


def _view(share: dict | None) -> dict:
    if not share:
        return {"share": None}
    return {
        "share": {
            "token": share["token"],
            "status": "active" if _is_open(share) else "expired",
            "created_at": share.get("created_at"),
            "expires_at": share.get("expires_at"),
            "views": int(share.get("views") or 0),
            "last_viewed_at": share.get("last_viewed_at"),
        }
    }


def _hide_setup_hints(value):
    """Server setup notes (names of keys in .env) are for the site owner, not for readers."""
    if isinstance(value, dict):
        return {k: _hide_setup_hints(v) for k, v in value.items() if k != "hosting_ips"}
    if isinstance(value, list):
        return [_hide_setup_hints(v) for v in value]
    if isinstance(value, str) and "backend/.env" in value:
        return "Not connected"
    return value


@router.get("/reports/{report_id}/share")
def get_share(report_id: str, current_user: dict = Depends(get_current_user)):
    db = get_database()
    _own_report(db, report_id, current_user["id"])
    return _view(db.report_shares.find_one({"report_id": report_id, "user_id": current_user["id"]}))


@router.post("/reports/{report_id}/share")
def create_share(
    report_id: str,
    payload: ShareRequest | None = None,
    current_user: dict = Depends(get_current_user),
):
    """Create the link. While a link is open, this keeps it and only changes its end date."""
    db = get_database()
    report = _own_report(db, report_id, current_user["id"])
    days = (payload or ShareRequest()).days
    expires_at = _now() + timedelta(days=days) if days else None
    mine = {"report_id": report_id, "user_id": current_user["id"]}

    if _is_open(db.report_shares.find_one(mine)):
        db.report_shares.update_one(mine, {"$set": {"expires_at": expires_at}})
        return _view(db.report_shares.find_one(mine))

    # An expired link never comes back to life: people who had it need the new one
    db.report_shares.delete_many(mine)
    db.report_shares.insert_one({
        **mine,
        "website_id": report.get("website_id", ""),
        "token": secrets.token_urlsafe(32),
        "created_at": _now(),
        "expires_at": expires_at,
        "views": 0,
        "last_viewed_at": None,
    })
    log_system_event(
        "report_shared",
        f"Created a share link for the report of {report.get('website_url', '')}",
        user_id=current_user["id"],
        user_email=current_user.get("email"),
        metadata={"report_id": report_id, "expires_in_days": days},
        db=db,
    )
    return _view(db.report_shares.find_one(mine))


@router.delete("/reports/{report_id}/share")
def stop_share(report_id: str, current_user: dict = Depends(get_current_user)):
    db = get_database()
    report = _own_report(db, report_id, current_user["id"])
    if db.report_shares.delete_many({"report_id": report_id, "user_id": current_user["id"]}).deleted_count:
        log_system_event(
            "report_share_stopped",
            f"Turned off the share link for the report of {report.get('website_url', '')}",
            user_id=current_user["id"],
            user_email=current_user.get("email"),
            metadata={"report_id": report_id},
            db=db,
        )
    return {"message": "Link turned off", "share": None}


@router.get("/shared/{token}")
def open_shared_report(token: str, response: Response):
    """Public: no sign-in. The same answer for every kind of bad link, so nothing can be guessed."""
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    closed = HTTPException(
        status_code=404,
        detail=LINK_CLOSED,
        headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow"},
    )

    if not TOKEN_PATTERN.match(token):
        raise closed
    db = get_database()
    share = db.report_shares.find_one({"token": token})
    if not _is_open(share):
        raise closed

    owner_id = share["user_id"]
    owner = db.users.find_one({"_id": ObjectId(owner_id)}, {"status": 1})
    report = db.reports.find_one({"_id": ObjectId(share["report_id"]), "user_id": owner_id})
    if not owner or not report or str(owner.get("status", "active")).lower() == "suspended":
        raise closed

    pages = []
    for page in db.report_pages.find({"report_id": share["report_id"], "user_id": owner_id}).sort([("score", 1), ("url", 1)]):
        pages.append({k: v for k, v in page.items() if k not in PRIVATE_PAGE_FIELDS})

    db.report_shares.update_one(
        {"token": token}, {"$inc": {"views": 1}, "$set": {"last_viewed_at": _now()}}
    )

    return {
        "report": _hide_setup_hints({
            **{k: report.get(k) for k in PUBLIC_REPORT_FIELDS},
            **_extract_report_columns(report),
        }),
        "pages": pages,
        "expires_at": share.get("expires_at"),
    }
