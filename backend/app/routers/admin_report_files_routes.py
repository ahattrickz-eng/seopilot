"""Super admin: history of saved audit report files (see services/report_archive.py)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse

from app.authentication.dependencies import require_super_admin
from app.database.connection import get_database
from app.services.activity_log_service import log_system_event
from app.services.report_archive import FILES, archive_root, delete_archives, get_report_file

router = APIRouter(
    prefix="/admin/report-files",
    tags=["Super Admin: Saved reports"],
    dependencies=[Depends(require_super_admin)],
)


@router.get("")
def list_report_files(
    website_id: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=100, ge=1, le=500),
):
    """Every saved audit, newest first, including audits of websites that were deleted later."""
    db = get_database()
    entries = list(db.report_files.find({"website_id": website_id} if website_id else {}).sort("created_at", -1))
    q = (search or "").strip().lower()
    if q:
        entries = [e for e in entries
                   if q in str(e.get("website_url", "")).lower() or q in str(e.get("owner_email", "")).lower()]

    live_sites = {str(w["_id"]) for w in db.websites.find({}, {"_id": 1})}
    return {
        "root": str(archive_root()),
        "total": len(entries),
        "total_size_bytes": sum(int(e.get("size_bytes") or 0) for e in entries),
        "reports": [
            {
                **{k: v for k, v in e.items() if k != "_id"},
                "website_deleted": e.get("website_id") not in live_sites,
            }
            for e in entries[:limit]
        ],
    }


@router.get("/{report_id}/{kind}")
def open_report_file(report_id: str, kind: str):
    if kind not in FILES:
        raise HTTPException(status_code=400, detail="Choose html, json or csv.")
    found = get_report_file(get_database(), report_id, kind)
    if not found:
        raise HTTPException(status_code=404, detail="This saved report was not found.")
    path, entry = found
    site = entry["folder"].split("/")[0].rsplit("_", 1)[0]
    stamp = path.parent.name.rsplit("_", 1)[0]
    return FileResponse(path, media_type=FILES[kind][1], filename=f"{site}_{stamp}_{path.name}")


@router.delete("/{report_id}")
def delete_report_files(report_id: str, current_admin: dict = Depends(require_super_admin)):
    """Permanently remove a saved report. Only for websites that no longer exist."""
    db = get_database()
    entry = db.report_files.find_one({"report_id": report_id})
    if not entry:
        raise HTTPException(status_code=404, detail="This saved report was not found.")
    if any(str(w["_id"]) == entry.get("website_id") for w in db.websites.find({}, {"_id": 1})):
        raise HTTPException(status_code=400, detail="This website still exists, so its report history is kept.")
    delete_archives(db, {"report_id": report_id})
    log_system_event(
        "admin_report_deleted",
        f"Admin deleted a saved report of {entry.get('website_url')}",
        user_id=current_admin.get("id"),
        user_email=current_admin.get("email"),
        metadata={"report_id": report_id, "website_url": entry.get("website_url")},
        db=db,
    )
    return {"message": "Saved report deleted"}
