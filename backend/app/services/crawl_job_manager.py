"""Module: crawl_job_manager.
Non-blocking background crawl job runner with live progress tracking in MySQL,
graceful stop/cancel support, and efficient report + page-analysis storage.
"""

from datetime import datetime, timezone
import statistics
import threading

from app.database.ids import ObjectId

from app.database.connection import get_database
from app.services.activity_log_service import log_system_event
from app.services.crawl_service import run_seo_analysis
from app.services.report_archive import archive_report_safely
from app.utils.logger import logger

_jobs_lock = threading.Lock()
_active_stop_events: dict[str, threading.Event] = {}
_website_active_job: dict[str, str] = {}


def serialize_job(job: dict | None) -> dict | None:
    if not job:
        return None
    return {
        "job_id": str(job["_id"]),
        "website_id": job.get("website_id", ""),
        "status": job.get("status", "idle"),
        "discovered_urls": job.get("discovered_urls", 0),
        "crawled_urls": job.get("crawled_urls", 0),
        "pending_urls": job.get("pending_urls", 0),
        "failed_urls": job.get("failed_urls", 0),
        "progress_percent": job.get("progress_percent", 0),
        "current_url": job.get("current_url", ""),
        "max_pages": job.get("max_pages", 0),
        "report_id": job.get("report_id"),
        "error": job.get("error", ""),
        "started_at": job.get("started_at"),
        "updated_at": job.get("updated_at"),
        "completed_at": job.get("completed_at"),
    }


def _compute_report_kpi_columns(audit_result: dict, page_analyses: list[dict]) -> dict:
    """Derive top-level sortable/queryable SEO report KPI columns stored in MySQL."""
    issues = audit_result.get("issues") or []
    summary = audit_result.get("summary") or {}
    crawl_stats = audit_result.get("crawl_stats") or {}

    total_pages_crawled = int(
        crawl_stats.get("crawled_urls")
        or audit_result.get("pages_scanned")
        or len(page_analyses)
        or 0
    )
    seo_errors = int(summary.get("total_issues") if summary.get("total_issues") is not None else len(issues))
    critical_only = int(
        summary.get("critical")
        if summary.get("critical") is not None
        else sum(1 for i in issues if i.get("severity") == "Critical")
    )
    high_only = int(
        summary.get("high")
        if summary.get("high") is not None
        else sum(1 for i in issues if i.get("severity") == "High")
    )
    critical_issues = critical_only + high_only

    # Missing meta descriptions count
    missing_meta_issue = next(
        (i for i in issues if str(i.get("title", "")).lower() == "missing meta description"),
        None,
    )
    if missing_meta_issue:
        missing_meta_descriptions = int(
            missing_meta_issue.get("affected_count")
            or len(missing_meta_issue.get("affected_pages") or [])
            or 0
        )
    else:
        missing_meta_descriptions = sum(
            1
            for p in page_analyses
            if (p.get("status_code") is None or p.get("status_code") < 400)
            and (p.get("meta_description_length") or 0) == 0
        )

    # Unique broken links count
    broken_set = set()
    for iss in issues:
        t = str(iss.get("title", "")).lower()
        if "broken internal" in t or "broken external" in t:
            for lnk in iss.get("affected_links") or []:
                u = lnk if isinstance(lnk, str) else (lnk.get("url") if isinstance(lnk, dict) else "")
                if u:
                    broken_set.add(u)
    broken_pages = sum(1 for p in page_analyses if isinstance(p.get("status_code"), int) and p["status_code"] >= 400)
    broken_links = len(broken_set) or broken_pages

    ttfb_vals = [p["ttfb_ms"] for p in page_analyses if isinstance(p.get("ttfb_ms"), (int, float))]
    load_vals = [p["load_time_ms"] for p in page_analyses if isinstance(p.get("load_time_ms"), (int, float))]
    median_ttfb_ms = round(statistics.median(ttfb_vals)) if ttfb_vals else summary.get("median_ttfb_ms")
    avg_ttfb_ms = round(sum(ttfb_vals) / len(ttfb_vals)) if ttfb_vals else summary.get("avg_ttfb_ms")
    avg_load_time_ms = round(sum(load_vals) / len(load_vals)) if load_vals else None

    return {
        "total_pages_crawled": total_pages_crawled,
        "seo_errors": seo_errors,
        "critical_issues": critical_issues,
        "missing_meta_descriptions": missing_meta_descriptions,
        "broken_links": broken_links,
        "median_ttfb_ms": median_ttfb_ms,
        "avg_ttfb_ms": median_ttfb_ms if median_ttfb_ms is not None else avg_ttfb_ms,
        "avg_load_time_ms": avg_load_time_ms,
        "organic_traffic": audit_result.get("organic_traffic"),
    }


def save_complete_audit_report(db, user_id: str, website_id: str, website_url: str, audit_result: dict) -> dict:
    """Persist report with sortable KPI & date columns in db.reports and per-page analyses in db.report_pages."""
    now = datetime.now(timezone.utc)
    page_analyses = audit_result.get("page_analyses") or []
    kpi_cols = _compute_report_kpi_columns(audit_result, page_analyses)

    report_doc = {
        "user_id": user_id,
        "website_id": website_id,
        "website_url": website_url,
        "report_date": now.strftime("%Y-%m-%d"),
        "score": audit_result.get("score", 0),
        "grade": audit_result.get("grade", "N/A"),
        # Top-level sortable report KPI columns
        "total_pages_crawled": kpi_cols["total_pages_crawled"],
        "seo_errors": kpi_cols["seo_errors"],
        "critical_issues": kpi_cols["critical_issues"],
        "missing_meta_descriptions": kpi_cols["missing_meta_descriptions"],
        "broken_links": kpi_cols["broken_links"],
        "median_ttfb_ms": kpi_cols["median_ttfb_ms"],
        "avg_ttfb_ms": kpi_cols["avg_ttfb_ms"],
        "avg_load_time_ms": kpi_cols["avg_load_time_ms"],
        "organic_traffic": kpi_cols["organic_traffic"],
        "report_metrics": kpi_cols,
        # Detailed audit payloads
        "category_scores": audit_result.get("category_scores", {}),
        "crawl_stats": audit_result.get("crawl_stats", {}),
        "issues": audit_result.get("issues", []),
        "recommended_improvements": audit_result.get("recommended_improvements", []),
        "summary": audit_result.get("summary", {}),
        "on_page_seo": audit_result.get("on_page_seo", {}),
        "off_page_seo": audit_result.get("off_page_seo", {}),
        "technologies": audit_result.get("technologies", {}),
        "optimization_modules": audit_result.get("optimization_modules", {}),
        "pages_scanned": audit_result.get("pages_scanned", 0),
        "page_count": len(page_analyses),
        "created_at": now,
    }

    insert_res = db.reports.insert_one(report_doc)
    report_id = str(insert_res.inserted_id)

    # Persist dedicated Off-Page snapshot for historical trend comparison & standalone refreshes
    offpage_data = audit_result.get("off_page_seo")
    if isinstance(offpage_data, dict) and offpage_data:
        db.offpage_reports.insert_one({
            **offpage_data,
            "report_id": report_id,
            "website_id": website_id,
            "user_id": user_id,
            "website_url": website_url,
            "created_at": now,
        })

    # Store per-page analyses in chunked batches so unlimited crawls (thousands of pages) scale cleanly
    if page_analyses:
        page_docs = [
            {
                **p,
                "report_id": report_id,
                "website_id": website_id,
                "user_id": user_id,
                "created_at": now,
            }
            for p in page_analyses
        ]
        batch_size = 500
        for idx in range(0, len(page_docs), batch_size):
            db.report_pages.insert_many(page_docs[idx : idx + batch_size])

    # Save the audit to the report folder as well, so its history outlives the website record
    archive_report_safely(db, {**report_doc, "_id": insert_res.inserted_id}, page_analyses)

    # Update website status
    try:
        db.websites.update_one(
            {"_id": ObjectId(website_id), "user_id": user_id},
            {
                "$set": {
                    "last_analyzed": now,
                    "status": "analyzed",
                }
            },
        )
    except Exception:
        pass

    return {
        "id": report_id,
        "website_id": website_id,
        "website_url": website_url,
        "score": report_doc["score"],
        "grade": report_doc["grade"],
        "category_scores": report_doc["category_scores"],
        "crawl_stats": report_doc["crawl_stats"],
        "issues": report_doc["issues"],
        "recommended_improvements": report_doc["recommended_improvements"],
        "summary": report_doc["summary"],
        "on_page_seo": report_doc["on_page_seo"],
        "off_page_seo": report_doc["off_page_seo"],
        "technologies": report_doc.get("technologies", {}),
        "optimization_modules": report_doc.get("optimization_modules", {}),
        "pages_scanned": report_doc["pages_scanned"],
        "created_at": now,
    }


def start_background_crawl(
    user_id: str,
    website_id: str,
    website_url: str,
    options: dict | None = None,
) -> dict:
    """Start a non-blocking background crawl job (or return existing active job)."""
    db = get_database()
    options = options or {}

    with _jobs_lock:
        existing_job_id = _website_active_job.get(website_id)
        if existing_job_id:
            existing_doc = db.crawl_jobs.find_one({"_id": ObjectId(existing_job_id)})
            if existing_doc and existing_doc.get("status") in ("queued", "running", "analyzing"):
                return serialize_job(existing_doc)

    now = datetime.now(timezone.utc)
    job_doc = {
        "user_id": user_id,
        "website_id": website_id,
        "website_url": website_url,
        "status": "running",
        "discovered_urls": 1,
        "crawled_urls": 0,
        "pending_urls": 1,
        "failed_urls": 0,
        "progress_percent": 0,
        "current_url": website_url,
        "max_pages": options.get("max_pages", 0),
        "modules": options.get("modules") or [],
        "report_id": None,
        "error": "",
        "started_at": now,
        "updated_at": now,
        "completed_at": None,
    }

    res = db.crawl_jobs.insert_one(job_doc)
    job_id = str(res.inserted_id)
    job_doc["_id"] = res.inserted_id

    stop_event = threading.Event()
    with _jobs_lock:
        _active_stop_events[job_id] = stop_event
        _website_active_job[website_id] = job_id

    def _update_progress(stats: dict):
        try:
            db.crawl_jobs.update_one(
                {"_id": ObjectId(job_id)},
                {
                    "$set": {
                        "status": stats.get("status", "running"),
                        "discovered_urls": stats.get("discovered_urls", 0),
                        "crawled_urls": stats.get("crawled_urls", 0),
                        "pending_urls": stats.get("pending_urls", 0),
                        "failed_urls": stats.get("failed_urls", 0),
                        "progress_percent": stats.get("progress_percent", 0),
                        "current_url": stats.get("current_url", ""),
                        "updated_at": datetime.now(timezone.utc),
                    }
                },
            )
        except Exception as err:
            logger.debug("Progress update failed for job %s: %s", job_id, err)

    def _worker():
        try:
            prev_offpage = db.offpage_reports.find_one(
                {"website_id": website_id, "user_id": user_id},
                sort=[("created_at", -1)],
            )
            audit_result = run_seo_analysis(
                url=website_url,
                max_pages=options.get("max_pages"),
                max_depth=options.get("max_depth"),
                timeout_seconds=options.get("timeout_seconds"),
                crawl_delay=options.get("crawl_delay"),
                concurrency=options.get("concurrency"),
                max_duration_seconds=options.get("max_duration_seconds"),
                respect_robots=options.get("respect_robots"),
                progress_callback=_update_progress,
                stop_event=stop_event,
                previous_offpage=prev_offpage,
                modules=options.get("modules"),
            )

            saved_report = save_complete_audit_report(
                db=db,
                user_id=user_id,
                website_id=website_id,
                website_url=website_url,
                audit_result=audit_result,
            )

            final_status = "stopped" if stop_event.is_set() else "completed"
            crawl_stats = audit_result.get("crawl_stats") or {}

            db.crawl_jobs.update_one(
                {"_id": ObjectId(job_id)},
                {
                    "$set": {
                        "status": final_status,
                        "discovered_urls": crawl_stats.get("discovered_urls", saved_report["pages_scanned"]),
                        "crawled_urls": crawl_stats.get("crawled_urls", saved_report["pages_scanned"]),
                        "pending_urls": 0,
                        "failed_urls": crawl_stats.get("failed_urls", 0),
                        "progress_percent": 100,
                        "current_url": "",
                        "report_id": saved_report["id"],
                        "updated_at": datetime.now(timezone.utc),
                        "completed_at": datetime.now(timezone.utc),
                    }
                },
            )
            log_system_event(
                "seo_audit",
                f"Crawl {final_status} for {website_url} (score {saved_report['score']}/100)",
                user_id=user_id,
                metadata={
                    "job_id": job_id,
                    "website_id": website_id,
                    "report_id": saved_report["id"],
                    "status": final_status,
                    "pages_scanned": saved_report["pages_scanned"],
                    "score": saved_report["score"],
                    "modules": options.get("modules") or [],
                    "module_score": (saved_report.get("optimization_modules") or {}).get("overall_score"),
                },
                db=db,
            )
        except Exception as err:
            logger.exception("Background crawl job %s failed: %s", job_id, err)
            db.crawl_jobs.update_one(
                {"_id": ObjectId(job_id)},
                {
                    "$set": {
                        "status": "failed",
                        "error": str(err),
                        "updated_at": datetime.now(timezone.utc),
                        "completed_at": datetime.now(timezone.utc),
                    }
                },
            )
            log_system_event(
                "api_error",
                f"Background crawl failed for {website_url}: {err}",
                user_id=user_id,
                severity="error",
                metadata={"job_id": job_id, "website_id": website_id, "url": website_url},
                db=db,
            )
        finally:
            with _jobs_lock:
                _active_stop_events.pop(job_id, None)
                if _website_active_job.get(website_id) == job_id:
                    _website_active_job.pop(website_id, None)

    thread = threading.Thread(target=_worker, name=f"crawl-{job_id}", daemon=True)
    thread.start()

    return serialize_job(job_doc)


def stop_active_crawl(website_id: str, user_id: str) -> dict:
    """Request an active crawl for website_id to stop gracefully."""
    db = get_database()

    with _jobs_lock:
        job_id = _website_active_job.get(website_id)
        stop_ev = _active_stop_events.get(job_id) if job_id else None

    if not job_id or not stop_ev:
        return {"stopped": False, "message": "No active crawl running for this website."}

    job_doc = db.crawl_jobs.find_one({"_id": ObjectId(job_id), "user_id": user_id})
    if not job_doc:
        return {"stopped": False, "message": "No active crawl found for your account."}

    stop_ev.set()
    db.crawl_jobs.update_one(
        {"_id": ObjectId(job_id)},
        {"$set": {"status": "stopping", "updated_at": datetime.now(timezone.utc)}},
    )
    return {
        "stopped": True,
        "job_id": job_id,
        "message": "Stop requested. Finalizing report with pages crawled so far...",
    }


def get_latest_crawl_status(website_id: str, user_id: str) -> dict:
    """Return latest crawl job status & live progress for a website."""
    db = get_database()
    job = db.crawl_jobs.find_one(
        {"website_id": website_id, "user_id": user_id},
        sort=[("started_at", -1)],
    )
    if not job:
        return {
            "status": "idle",
            "discovered_urls": 0,
            "crawled_urls": 0,
            "pending_urls": 0,
            "failed_urls": 0,
            "progress_percent": 0,
            "current_url": "",
            "report_id": None,
            "error": "",
        }
    return serialize_job(job)
