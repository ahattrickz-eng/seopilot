"""Module: report_service. Add implementation here."""

from app.database.connection import get_database
from app.models.documents import create_report_document


def save_seo_report(user_id, website_id, audit_result):

    db = get_database()

    report = create_report_document(
        user_id=user_id,
        website_id=website_id,
        audit_result=audit_result
    )

    result = db.reports.insert_one(report)

    report["id"] = str(result.inserted_id)

    return report


def get_latest_report(user_id, website_id):

    db = get_database()

    return db.reports.find_one(
        {
            "user_id": user_id,
            "website_id": website_id
        },
        sort=[("created_at", -1)]
    )


def get_report_history(user_id):

    db = get_database()

    reports = list(
        db.reports.find({
            "user_id": user_id
        }).sort("created_at", -1)
    )

    for report in reports:
        report["id"] = str(report.pop("_id"))

    return reports
