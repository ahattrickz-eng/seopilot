from datetime import datetime, timezone
from threading import Lock

from app.database.ids import ObjectId
from app.database.ids import InvalidId
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, PositiveInt

from app.authentication.dependencies import get_current_user
from app.auto_fixer.code_patcher import MAX_CODE, SHARED, paste_target, patch_code
from app.auto_fixer.fix_generator import generate_fixes_from_issues
from app.auto_fixer.platform_guide import build_guide, platform_view, resolve_platform
from app.auto_fixer.platforms import PLATFORMS
from app.database.connection import get_database

router = APIRouter(
    prefix="/fixes",
    tags=["SEO Fixes"],
)

# Opening the page twice at once must not save every fix twice.
_sync_lock = Lock()

GENERATED_FIELDS = (
    "kind", "fix_type", "severity", "where", "target_pages", "page_count",
    "before", "before_is_code", "after", "description", "needs_input",
)


class GenerateFixesRequest(BaseModel):
    website_id: str = Field(min_length=1)


class PlatformRequest(BaseModel):
    # Empty = use what the audit found
    platform: str = Field(default="", max_length=30)


class PatchRequest(BaseModel):
    # May be empty: the customer has no robots.txt, sitemap or .htaccess yet
    code: str = Field(default="", max_length=MAX_CODE)
    # One of the fix's pages, or "shared" for a header or footer file
    page: str = Field(default="", max_length=2000)
    # Image address -> [width, height], measured by the browser
    sizes: dict[str, tuple[PositiveInt, PositiveInt]] = Field(default_factory=dict, max_length=200)


def serialize_fix(fix):
    return {
        "id": str(fix["_id"]),
        "website_id": fix.get("website_id", ""),
        "issue_title": fix.get("issue_title", ""),
        "kind": fix.get("kind", "code"),
        "fix_type": fix.get("fix_type", "HTML Patch"),
        "severity": fix.get("severity", "Low"),
        "where": fix.get("where", ""),
        "target_pages": fix.get("target_pages", []),
        "page_count": fix.get("page_count") or len(fix.get("target_pages") or []),
        "before": fix.get("before", ""),
        "before_is_code": bool(fix.get("before_is_code")),
        "after": fix.get("after", ""),
        "description": fix.get("description", ""),
        "needs_input": bool(fix.get("needs_input")),
        # "approved" is the stored name for a fix the customer marked as done.
        "status": fix.get("status", "pending"),
        # Marked as done before, but a newer audit still finds the issue.
        "found_again": bool(fix.get("found_again")),
        # False once the latest audit no longer reports the issue.
        "in_latest_audit": fix.get("in_latest_audit", True),
        "created_at": fix.get("created_at"),
        "approved_at": fix.get("approved_at"),
    }


def _own_website(db, website_id: str, user_id: str) -> dict:
    try:
        website_object_id = ObjectId(website_id)
    except (InvalidId, TypeError):
        raise HTTPException(status_code=400, detail="Invalid website ID")
    website = db.websites.find_one({"_id": website_object_id, "user_id": user_id})
    if not website:
        raise HTTPException(status_code=404, detail="Website not found")
    return website


def _own_fix(db, fix_id: str, user_id: str) -> dict:
    try:
        object_id = ObjectId(fix_id)
    except (InvalidId, TypeError):
        raise HTTPException(status_code=400, detail="Invalid fix ID")
    fix = db.fixes.find_one({"_id": object_id, "user_id": user_id})
    if not fix:
        raise HTTPException(status_code=404, detail="Fix not found")
    return fix


def _utc(value):
    if isinstance(value, datetime) and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value if isinstance(value, datetime) else datetime.min.replace(tzinfo=timezone.utc)


# 1. GET ALL FIXES FOR A WEBSITE
@router.get("/{website_id}")
def get_fixes(
    website_id: str,
    current_user: dict = Depends(get_current_user),
):
    db = get_database()
    _own_website(db, website_id, current_user["id"])
    fixes = db.fixes.find({
        "website_id": website_id,
        "user_id": current_user["id"],
    }).sort("created_at", -1)

    return {
        "message": "Fixes retrieved successfully",
        "fixes": [serialize_fix(fix) for fix in fixes],
    }


# 2. BRING THE FIXES IN LINE WITH THE LATEST AUDIT (rule based: no AI, no credits)
@router.post("/generate")
def generate_fixes(
    data: GenerateFixesRequest,
    current_user: dict = Depends(get_current_user),
):
    db = get_database()
    website_id, user_id = data.website_id, current_user["id"]
    website = _own_website(db, website_id, user_id)
    owner = {"website_id": website_id, "user_id": user_id}

    report = db.reports.find_one(owner, sort=[("created_at", -1)])
    if not report:
        raise HTTPException(
            status_code=404,
            detail="Analyse the website before generating fixes",
        )

    generated = generate_fixes_from_issues(
        report.get("issues") or [],
        website_url=website.get("url", ""),
        pages=list(db.report_pages.find({"report_id": str(report["_id"])})),
        report=report,
    )
    audited_at = _utc(report.get("created_at"))

    with _sync_lock:
        saved = {}
        for fix in db.fixes.find(owner).sort("created_at", -1):
            saved.setdefault(fix.get("issue_title"), []).append(fix)

        current, now = [], datetime.now(timezone.utc)
        for new in generated:
            title = new["issue_title"]
            matches = saved.pop(title, [])
            # A fix marked as done wins over an older open copy of the same issue.
            existing = next((f for f in matches if f.get("status") == "approved"), matches[0] if matches else None)
            for extra in matches:
                if extra is not existing:
                    db.fixes.delete_one({"_id": extra["_id"]})

            values = {field: new[field] for field in GENERATED_FIELDS}
            values["in_latest_audit"] = True
            if existing is None:
                fix = {**owner, "issue_title": title, **values, "status": "pending", "created_at": now}
                fix["_id"] = db.fixes.insert_one(fix).inserted_id
                current.append(fix)
                continue

            if existing.get("status") == "approved" and audited_at > _utc(existing.get("approved_at")):
                values.update({"status": "pending", "found_again": True, "approved_at": None})
            db.fixes.update_one({"_id": existing["_id"]}, {"$set": values})
            current.append({**existing, **values})

        # Issues the latest audit no longer reports: drop open ones, keep the done ones.
        for fix in (f for group in saved.values() for f in group):
            if fix.get("status") == "approved":
                db.fixes.update_one({"_id": fix["_id"]}, {"$set": {"in_latest_audit": False}})
                current.append({**fix, "in_latest_audit": False})
            else:
                db.fixes.delete_one({"_id": fix["_id"]})

    current.sort(key=lambda fix: fix.get("status") == "approved")
    platform = resolve_platform(report.get("technologies"), website.get("fix_platform") or "")
    return {
        "message": "Fixes are up to date with the latest audit" if generated else "No SEO issues found",
        "audited_at": report.get("created_at"),
        "platform": platform_view(platform),
        "fixes": [{**serialize_fix(fix), "guide": build_guide(fix, platform), "paste_target": paste_target(fix)} for fix in current],
    }


# 2b. CHOOSE THE TECHNOLOGY THE FIXES ARE WRITTEN FOR (when the audit got it wrong or could not tell)
@router.put("/{website_id}/platform")
def set_platform(
    website_id: str,
    data: PlatformRequest,
    current_user: dict = Depends(get_current_user),
):
    if data.platform and data.platform not in PLATFORMS:
        raise HTTPException(status_code=400, detail="Unknown technology")
    db = get_database()
    website = _own_website(db, website_id, current_user["id"])
    db.websites.update_one({"_id": website["_id"]}, {"$set": {"fix_platform": data.platform}})
    return {"message": "Saved", "platform": data.platform}


# 3. MARK A FIX AS DONE (a note for the customer; the live website is not changed)
@router.post("/{fix_id}/apply")
def approve_fix(
    fix_id: str,
    current_user: dict = Depends(get_current_user),
):
    db = get_database()
    fix = _own_fix(db, fix_id, current_user["id"])

    if fix.get("status") != "pending":
        raise HTTPException(
            status_code=409,
            detail="This fix is already marked as done",
        )

    db.fixes.update_one(
        {"_id": fix["_id"], "status": "pending"},
        {"$set": {"status": "approved", "found_again": False, "approved_at": datetime.now(timezone.utc)}},
    )

    return {
        "message": "Marked as done. Run a new audit to check it.",
        "status": "approved",
        "published": False,
        "note": "SEOPilot does not change your website. Add the code to your website yourself.",
        "fix": serialize_fix(db.fixes.find_one({"_id": fix["_id"]})),
    }


# 4. UNDO "DONE"
@router.post("/{fix_id}/reopen")
def reopen_fix(
    fix_id: str,
    current_user: dict = Depends(get_current_user),
):
    db = get_database()
    fix = _own_fix(db, fix_id, current_user["id"])
    db.fixes.update_one(
        {"_id": fix["_id"]},
        {"$set": {"status": "pending", "approved_at": None}},
    )
    return {
        "message": "Moved back to the to-do list",
        "status": "pending",
        "fix": serialize_fix(db.fixes.find_one({"_id": fix["_id"]})),
    }


# 5. PUT A FIX INTO THE CODE THE CUSTOMER PASTED (rule based; the code is not stored or logged)
@router.post("/{fix_id}/patch")
def patch_pasted_code(
    fix_id: str,
    data: PatchRequest,
    current_user: dict = Depends(get_current_user),
):
    db = get_database()
    user_id = current_user["id"]
    fix = _own_fix(db, fix_id, user_id)
    if not data.code.strip() and not paste_target(fix)["file"]:
        raise HTTPException(status_code=400, detail="Paste your page's code first")
    if data.page and data.page != SHARED and data.page not in (fix.get("target_pages") or []):
        raise HTTPException(status_code=400, detail="Choose one of the pages of this fix")

    website = _own_website(db, fix["website_id"], user_id)
    report = db.reports.find_one({"website_id": fix["website_id"], "user_id": user_id}, sort=[("created_at", -1)])
    issue = next((i for i in (report or {}).get("issues") or []
                  if isinstance(i, dict) and i.get("title") == fix["issue_title"]), None)
    if not issue:
        raise HTTPException(status_code=409, detail="The latest audit no longer finds this issue. Refresh the page.")

    return patch_code(
        issue, data.code, data.page,
        website_url=website.get("url", ""),
        pages=list(db.report_pages.find({"report_id": str(report["_id"])})),
        report=report,
        sizes=data.sizes,
    )
