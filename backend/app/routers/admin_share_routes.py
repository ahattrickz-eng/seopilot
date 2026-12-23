"""Super admin: see every report share link made by customers, and turn any of them off."""

from fastapi import APIRouter, Depends, HTTPException, Query

from app.authentication.dependencies import require_super_admin
from app.database.connection import get_database
from app.routers.share_routes import _is_open
from app.services.activity_log_service import log_system_event

router = APIRouter(
    prefix="/admin/shares",
    tags=["Super Admin: Share links"],
    dependencies=[Depends(require_super_admin)],
)


@router.get("")
def list_shares(
    search: str | None = Query(default=None, max_length=200),
    status: str = Query(default="all", pattern="^(all|active|expired)$"),
    limit: int = Query(default=200, ge=1, le=500),
):
    """Newest first. The secret link itself is never returned: only its owner may hand it out."""
    db = get_database()
    sites = {str(w["_id"]): w for w in db.websites.find({}, {"url": 1})}
    owners = {str(u["_id"]): u for u in db.users.find({}, {"name": 1, "email": 1})}
    q = (search or "").strip().lower()

    rows = []
    for share in db.report_shares.find({}).sort("created_at", -1):
        owner = owners.get(share.get("user_id")) or {}
        rows.append({
            "report_id": share["report_id"],
            "website_id": share.get("website_id", ""),
            "website_url": (sites.get(share.get("website_id")) or {}).get("url", ""),
            "owner_id": share.get("user_id", ""),
            "owner_name": owner.get("name", ""),
            "owner_email": owner.get("email", ""),
            "status": "active" if _is_open(share) else "expired",
            "created_at": share.get("created_at"),
            "expires_at": share.get("expires_at"),
            "views": int(share.get("views") or 0),
            "last_viewed_at": share.get("last_viewed_at"),
        })

    summary = {
        "total": len(rows),
        "active": sum(r["status"] == "active" for r in rows),
        "views": sum(r["views"] for r in rows),
    }
    if q:
        rows = [r for r in rows if any(q in r[k].lower() for k in ("website_url", "owner_name", "owner_email"))]
    if status != "all":
        rows = [r for r in rows if r["status"] == status]
    return {"summary": summary, "total": len(rows), "shares": rows[:limit]}


@router.delete("/{report_id}")
def turn_off_share(report_id: str, current_admin: dict = Depends(require_super_admin)):
    db = get_database()
    share = db.report_shares.find_one({"report_id": report_id})
    if not share:
        raise HTTPException(status_code=404, detail="This link is already turned off.")
    db.report_shares.delete_many({"report_id": report_id})
    log_system_event(
        "report_share_stopped",
        "Admin turned off a customer's report share link",
        user_id=current_admin.get("id"),
        user_email=current_admin.get("email"),
        metadata={"report_id": report_id, "website_id": share.get("website_id"), "target_user_id": share.get("user_id")},
        db=db,
    )
    return {"message": "Link turned off"}