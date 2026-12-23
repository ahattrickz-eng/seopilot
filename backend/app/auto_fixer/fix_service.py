"""Module: fix_service. Add implementation here."""

from datetime import datetime, timezone

from app.database.ids import ObjectId

from app.database.connection import get_database
from app.auto_fixer.fix_generator import generate_fixes_from_issues


def create_fixes(user_id, website_id):

    db = get_database()

    report = db.reports.find_one(
        {
            "user_id": user_id,
            "website_id": website_id
        },
        sort=[("created_at", -1)]
    )

    if not report:
        raise ValueError(
            "SEO report not found. Run an audit first."
        )

    fixes = generate_fixes_from_issues(
        report.get("issues", [])
    )

    saved_fixes = []

    for fix in fixes:

        fix.update({
            "user_id": user_id,
            "website_id": website_id,
            "created_at": datetime.now(timezone.utc)
        })

        existing = db.fixes.find_one({
            "user_id": user_id,
            "website_id": website_id,
            "issue_title": fix["issue_title"],
            "status": "pending"
        })

        if existing:
            existing["id"] = str(existing.pop("_id"))
            saved_fixes.append(existing)
            continue

        result = db.fixes.insert_one(fix)

        fix["id"] = str(result.inserted_id)

        saved_fixes.append(fix)

    return saved_fixes
