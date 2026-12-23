"""Saves every finished website audit as files in a folder, and keeps the history of them.

Layout (root = settings.AUDIT_REPORTS_DIR, default backend/audit_reports):

    audit_reports/<domain>_<website id>/<date>_<time>_<report id>/
        report.html   readable report
        report.json   full audit data
        issues.csv    issue list for Excel

The `report_files` collection is the index of the folder. It is kept when a customer deletes a
website, so the super admin keeps the history; it is removed when the customer's account is deleted.
"""

from __future__ import annotations

import csv
import html
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from app.database.ids import ObjectId
from app.database.ids import InvalidId

from app.config.settings import settings
from app.utils.logger import logger

BACKEND_DIR = Path(__file__).resolve().parents[2]

# kind -> (file name, media type)
FILES = {
    "html": ("report.html", "text/html; charset=utf-8"),
    "json": ("report.json", "application/json"),
    "csv": ("issues.csv", "text/csv; charset=utf-8"),
}


def archive_root() -> Path:
    raw = str(getattr(settings, "AUDIT_REPORTS_DIR", "") or "audit_reports")
    path = Path(raw)
    return (path if path.is_absolute() else BACKEND_DIR / path).resolve()


def _safe_folder(relative: str) -> Path | None:
    """Absolute path of a saved report folder, or None if it is not strictly inside the root."""
    root = archive_root()
    path = (root / str(relative or "")).resolve()
    return path if path != root and root in path.parents else None


def _slug(url: str) -> str:
    host = urlsplit(url if "://" in url else f"https://{url}").hostname or "website"
    return re.sub(r"[^a-z0-9.-]+", "-", host.lower().removeprefix("www.")).strip("-.")[:60] or "website"


def _utc(value) -> datetime:
    if not isinstance(value, datetime):
        return datetime.now(timezone.utc)
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _json_default(value):
    return value.isoformat() if isinstance(value, datetime) else str(value)


def _csv_cell(value) -> str:
    """Page content can start with = + - @, which Excel would run as a formula."""
    text = str(value if value is not None else "")
    return f"'{text}" if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def _page_url(item) -> str:
    return str(item.get("url", "")) if isinstance(item, dict) else str(item)


def _esc(value) -> str:
    return html.escape(str(value if value is not None else "—"), quote=True)


def _render_html(report: dict, pages: list[dict]) -> str:
    """Everything here can come from the crawled website, so every value is escaped."""
    url = report.get("website_url", "")
    issues = report.get("issues") or []
    modules = ((report.get("optimization_modules") or {}).get("results") or {}).values()
    created = _utc(report.get("created_at")).strftime("%d %b %Y, %H:%M UTC")

    def table(head: list[str], rows: list[list]) -> str:
        if not rows:
            return "<p>None.</p>"
        th = "".join(f"<th>{_esc(h)}</th>" for h in head)
        body = "".join("<tr>" + "".join(f"<td>{_esc(c)}</td>" for c in row) + "</tr>" for row in rows)
        return f"<table><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table>"

    categories = [
        [str(k).replace("_", " ").title(), v]
        for k, v in (report.get("category_scores") or {}).items() if isinstance(v, (int, float))
    ]
    module_rows = [
        [m.get("short"), m.get("score"), m.get("passed"), m.get("warnings"), m.get("failed")] for m in modules
    ]
    check_rows = [
        [m.get("short"), c.get("status"), c.get("title"), c.get("detail"), c.get("fix")]
        for m in modules for c in (m.get("checks") or []) if c.get("status") in ("fail", "warn")
    ]
    issue_rows = [
        [i.get("severity"), i.get("title"), i.get("category"), i.get("affected_count"),
         i.get("suggested_fix") or i.get("recommendation")]
        for i in issues
    ]
    page_rows = [[p.get("url"), p.get("status_code"), p.get("title")] for p in pages]

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SEO audit: {_esc(url)}</title>
<style>
body{{font:15px/1.5 system-ui,sans-serif;color:#1e293b;max-width:1100px;margin:0 auto;padding:24px}}
h1{{font-size:26px;margin:0 0 4px;overflow-wrap:anywhere}}h2{{font-size:19px;margin:32px 0 8px}}
.meta{{color:#64748b}}.facts{{display:flex;flex-wrap:wrap;gap:28px;margin:20px 0}}
.facts strong{{display:block;font-size:26px}}
table{{width:100%;border-collapse:collapse;font-size:14px}}
th,td{{text-align:left;vertical-align:top;padding:7px 8px;border-bottom:1px solid #e2e8f0;overflow-wrap:anywhere}}
th{{background:#f1f5f9}}
</style></head><body>
<h1>{_esc(url)}</h1><div class="meta">SEO audit report, {_esc(created)}</div>
<div class="facts">
<div><strong>{_esc(report.get("score"))}</strong>SEO score</div>
<div><strong>{_esc(report.get("grade"))}</strong>Grade</div>
<div><strong>{_esc((report.get("optimization_modules") or {}).get("overall_score"))}</strong>Module score</div>
<div><strong>{_esc(report.get("pages_scanned"))}</strong>Pages scanned</div>
<div><strong>{len(issues)}</strong>Issues</div>
</div>
<h2>Category scores</h2>{table(["Category", "Score"], categories)}
<h2>Optimization modules</h2>{table(["Module", "Score", "Passed", "Warnings", "Failed"], module_rows)}
<h2>Module checks to fix</h2>{table(["Module", "Status", "Check", "Found", "Fix"], check_rows)}
<h2>Issues</h2>{table(["Severity", "Issue", "Category", "Pages", "Suggested fix"], issue_rows)}
<h2>Pages scanned</h2>{table(["URL", "Status", "Title"], page_rows)}
</body></html>"""


def _write_issues_csv(path: Path, report: dict) -> None:
    # utf-8-sig so Excel shows non-English text correctly
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["Severity", "Issue", "Category", "Affected count", "Suggested fix", "Affected pages"])
        for i in report.get("issues") or []:
            affected = "\n".join(_page_url(p) for p in (i.get("affected_pages") or []))
            writer.writerow([_csv_cell(v) for v in (
                i.get("severity"), i.get("title"), i.get("category"), i.get("affected_count"),
                i.get("suggested_fix") or i.get("recommendation"), affected[:30000],
            )])


def archive_report(db, report: dict, pages: list[dict]) -> dict:
    """Write one audit to the folder and add (or refresh) its history entry."""
    report_id = str(report["_id"])
    website_id = str(report.get("website_id") or "")
    created = _utc(report.get("created_at"))
    site_folder = f"{_slug(report.get('website_url', ''))}_{website_id}"
    relative = f"{site_folder}/{created.strftime('%Y-%m-%d_%H%M%S')}_{report_id}"
    folder = _safe_folder(relative)
    if folder is None:
        raise ValueError("Report folder is outside the archive folder")
    folder.mkdir(parents=True, exist_ok=True)

    hidden = {"_id", "user_id", "website_id", "report_id", "created_at"}
    data = {"report_id": report_id, **{k: v for k, v in report.items() if k != "_id"},
            "pages": [{k: v for k, v in p.items() if k not in hidden} for p in pages]}
    (folder / "report.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2, default=_json_default), encoding="utf-8")
    (folder / "report.html").write_text(_render_html(report, pages), encoding="utf-8")
    _write_issues_csv(folder / "issues.csv", report)

    owner = None
    try:
        owner = db.users.find_one({"_id": ObjectId(report.get("user_id"))}, {"email": 1, "name": 1})
    except (InvalidId, TypeError):
        pass

    om = report.get("optimization_modules") or {}
    entry = {
        "report_id": report_id,
        "website_id": website_id,
        "website_url": report.get("website_url", ""),
        "user_id": report.get("user_id", ""),
        "owner_email": (owner or {}).get("email", ""),
        "created_at": created,
        "score": report.get("score"),
        "grade": report.get("grade"),
        "module_score": om.get("overall_score"),
        "modules": list(om.get("results") or {}),
        "pages_scanned": report.get("pages_scanned", 0),
        "total_issues": len(report.get("issues") or []),
        "folder": relative,
        "size_bytes": sum(f.stat().st_size for f in folder.iterdir() if f.is_file()),
    }
    db.report_files.update_one({"report_id": report_id}, {"$set": entry}, upsert=True)
    return entry


def archive_report_safely(db, report: dict, pages: list[dict]) -> None:
    """For the audit job: a full disk or a locked file must never lose the audit itself."""
    try:
        archive_report(db, report, pages)
    except Exception as err:
        logger.exception("Could not save report files for report %s: %s", report.get("_id"), err)


def archive_from_database(db, report_id: str) -> dict | None:
    """Create the files for an audit that is in the database but not in the folder."""
    try:
        report = db.reports.find_one({"_id": ObjectId(report_id)})
    except (InvalidId, TypeError):
        return None
    if not report:
        return None
    return archive_report(db, report, list(db.report_pages.find({"report_id": report_id})))


def get_report_file(db, report_id: str, kind: str) -> tuple[Path, dict] | None:
    """Path and history entry of one saved file; re-creates it from the database when missing."""
    name = FILES[kind][0]
    entry = db.report_files.find_one({"report_id": report_id})
    for attempt in range(2):
        folder = _safe_folder(entry["folder"]) if entry else None
        if folder and (folder / name).is_file():
            return folder / name, entry
        if attempt == 0:
            entry = archive_from_database(db, report_id)
    return None


def delete_archives(db, query: dict) -> int:
    """Remove saved report folders and their history entries."""
    count = 0
    for entry in list(db.report_files.find(query)):
        folder = _safe_folder(entry.get("folder", ""))
        if folder and folder.is_dir():
            shutil.rmtree(folder)
            site_folder = folder.parent
            if site_folder != archive_root() and not any(site_folder.iterdir()):
                site_folder.rmdir()
        db.report_files.delete_one({"report_id": entry["report_id"]})
        count += 1
    return count
