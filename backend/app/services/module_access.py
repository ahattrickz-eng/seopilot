"""Which optimization modules are switched on, and which subscription plans may use them.

Stored in collection `module_settings`, document _id="global":
    {"modules": {"<module id>": {"enabled": bool, "plans": ["basic", "professional", "business"]}}}
Missing entries default to enabled for every plan. The super admin can always run every enabled module.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException

from app.authentication.roles import is_super_admin
from app.seo_analyzer.optimization_modules import MODULE_IDS, MODULES

PLANS = ["basic", "professional", "business"]
_DOC_ID = "global"


def get_module_config(db) -> dict:
    doc = db.module_settings.find_one({"_id": _DOC_ID}) or {}
    saved = doc.get("modules") or {}
    config = {}
    for mid in MODULE_IDS:
        entry = saved.get(mid) or {}
        plans = [p for p in (entry.get("plans") if "plans" in entry else PLANS) if p in PLANS]
        config[mid] = {"enabled": bool(entry.get("enabled", True)), "plans": plans}
    return {
        "modules": config,
        "updated_at": doc.get("updated_at"),
        "updated_by": doc.get("updated_by"),
    }


def save_module_config(db, modules: dict, admin_email: str) -> dict:
    clean = {}
    for mid in MODULE_IDS:
        entry = modules.get(mid) or {}
        clean[mid] = {
            "enabled": bool(entry.get("enabled", True)),
            "plans": [p for p in PLANS if p in (entry.get("plans") or [])],
        }
    db.module_settings.update_one(
        {"_id": _DOC_ID},
        {"$set": {"modules": clean, "updated_at": datetime.now(timezone.utc), "updated_by": admin_email}},
        upsert=True,
    )
    return get_module_config(db)


def _user_plan(user: dict) -> str:
    sub = user.get("subscription") or {}
    plan = str(sub.get("plan") or user.get("plan") or "basic").lower()
    return plan if plan in PLANS else "basic"


def module_access_for(db, user: dict) -> dict:
    """{module_id: {"enabled", "allowed", "reason"}} for this user."""
    config = get_module_config(db)["modules"]
    admin = is_super_admin(user)
    plan = _user_plan(user)
    out = {}
    for mid in MODULE_IDS:
        c = config[mid]
        if not c["enabled"]:
            out[mid] = {"enabled": False, "allowed": False, "reason": "disabled"}
        elif admin or plan in c["plans"]:
            out[mid] = {"enabled": True, "allowed": True, "reason": ""}
        else:
            out[mid] = {"enabled": True, "allowed": False, "reason": "upgrade", "plans": c["plans"]}
    return out


def catalog_for(db, user: dict) -> list[dict]:
    access = module_access_for(db, user)
    return [{**m, **access[m["id"]]} for m in MODULES]


def resolve_selection(db, user: dict, requested: list[str] | None) -> list[str]:
    """Selected modules the user may run. Nothing requested = every module they may run."""
    access = module_access_for(db, user)
    allowed = [m for m in MODULE_IDS if access[m]["allowed"]]
    if not allowed:
        raise HTTPException(status_code=403, detail="No optimization modules are available on your plan.")
    if not requested:
        return allowed
    wanted = {str(x).lower() for x in requested}
    chosen = [m for m in allowed if m in wanted]
    if not chosen:
        raise HTTPException(
            status_code=403,
            detail="The modules you chose are not available on your plan. Upgrade or choose other modules.",
        )
    return chosen


def require_module_allowed(db, user: dict, module_id: str) -> None:
    access = module_access_for(db, user).get(module_id)
    if not access:
        raise HTTPException(status_code=404, detail="Unknown module")
    if not access["allowed"]:
        raise HTTPException(
            status_code=403,
            detail="This module is switched off." if access["reason"] == "disabled"
            else "This module is not included in your plan. Upgrade to use it.",
        )
