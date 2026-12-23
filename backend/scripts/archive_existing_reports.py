"""Save audits made before the report folder existed.

Run from the backend folder:  python -m scripts.archive_existing_reports
Safe to run again: audits that are already saved are skipped.
"""

from app.database.connection import close_database_connection, connect_to_database, get_database
from app.services.report_archive import archive_from_database, archive_root


def main() -> None:
    connect_to_database()
    try:
        db = get_database()
        saved = {e["report_id"] for e in db.report_files.find({}, {"report_id": 1})}
        todo = [str(r["_id"]) for r in db.reports.find({}, {"_id": 1}) if str(r["_id"]) not in saved]
        for report_id in todo:
            archive_from_database(db, report_id)
        print(f"Saved {len(todo)} report(s), {len(saved)} already saved. Folder: {archive_root()}")
    finally:
        close_database_connection()


if __name__ == "__main__":
    main()
