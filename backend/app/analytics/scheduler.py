"""Scheduled report emails, and background refresh of data sources.

One thread wakes up every minute. A due report is claimed with a single conditional update,
so two server processes never send the same email twice.
"""

from __future__ import annotations

import calendar
import threading
from datetime import datetime, timedelta, timezone
from html import escape

from app.analytics import sources
from app.analytics.types import AnalyticsError
from app.analytics.widgets import CHARTS, export_table, run_widget, to_csv, to_xlsx
from app.config.settings import settings
from app.services.email_service import send_email, smtp_configured
from app.utils.logger import logger

FREQUENCIES = ("daily", "weekly", "monthly")
EMAIL_ROWS = 10


def next_run(plan: dict, after: datetime) -> datetime:
    """Next sending time. ``offset`` is the customer's distance to UTC in minutes."""
    offset = timedelta(minutes=int(plan.get("offset") or 0))
    local = after + offset
    at = local.replace(hour=int(plan["hour"]), minute=0, second=0, microsecond=0)
    if plan["frequency"] == "daily":
        while at <= local:
            at += timedelta(days=1)
    elif plan["frequency"] == "weekly":
        at += timedelta(days=(int(plan["weekday"]) - at.weekday()) % 7)
        if at <= local:
            at += timedelta(days=7)
    else:
        def on(year: int, month: int) -> datetime:
            return at.replace(year=year, month=month, day=min(int(plan["day"]), calendar.monthrange(year, month)[1]))
        at = on(at.year, at.month)
        if at <= local:
            at = on(at.year + at.month // 12, at.month % 12 + 1)
    return at - offset


def _show(value, column: dict) -> str:
    if value is None:
        return "–"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if column.get("format") == "percent" and isinstance(value, (int, float)):
        return f"{value * 100:.1f}%"
    if isinstance(value, (int, float)):
        return f"{value:,.0f}" if float(value).is_integer() else f"{value:,.2f}"
    return str(value)[:120]


def build_email(db, dashboard: dict) -> tuple[str, str, list[tuple[str, bytes]]]:
    """(plain text, HTML, attachments) with the current numbers of a dashboard."""
    user_id, text, html, sheets = dashboard["user_id"], [], [], []
    for page in dashboard["pages"]:
        for w in sorted(page["widgets"], key=lambda w: (w["y"], w["x"])):
            if w["type"] not in CHARTS:
                continue
            title = w.get("title") or "Untitled"
            try:
                result = run_widget(db, user_id, w, page["widgets"], {})
                header, rows = export_table(db, user_id, w, page["widgets"], {})
            except AnalyticsError as error:
                text.append(f"{title}: not available ({error})")
                html.append(f"<h3>{escape(title)}</h3><p>Not available: {escape(str(error))}</p>")
                continue
            sheets.append((title, header, rows))
            columns = result["columns"]
            if w["type"] in ("scorecard", "gauge"):
                value = _show(result["totals"]["m0"], columns[0])
                text.append(f"{title}: {value}")
                html.append(f'<p style="margin:12px 0">{escape(title)}<br><strong style="font-size:24px">{escape(value)}</strong></p>')
                continue
            shown = [r for r in result["rows"] if not all(r.get(c["key"]) is None for c in columns if c["role"] == "metric")]
            if shown and w["type"] in ("line", "area"):
                shown = shown[-EMAIL_ROWS:]  # the newest dates matter most
            shown = shown[:EMAIL_ROWS]
            cell = 'style="padding:6px 10px;border-bottom:1px solid #e5e7eb;text-align:left"'
            head = "".join(f"<th {cell}>{escape(c['name'])}</th>" for c in columns)
            body = "".join(
                "<tr>" + "".join(f"<td {cell}>{escape(_show(r.get(c['key']), c))}</td>" for c in columns) + "</tr>" for r in shown)
            html.append(f'<h3 style="margin:20px 0 6px">{escape(title)}</h3>'
                        f'<table style="border-collapse:collapse;font-size:13px"><tr>{head}</tr>{body}</table>')
            text.append(title + "\n" + "\n".join("  " + " | ".join(_show(r.get(c["key"]), c) for c in columns) for r in shown))

    share = dashboard.get("share") or {}
    expires = sources.aware(share.get("expires_at"))
    if dashboard.get("share_token") and (not expires or expires > sources.now()):
        link = f"{settings.FRONTEND_ORIGIN.rstrip('/')}/insights/shared/{dashboard['share_token']}"
        text.append(f"Open the dashboard: {link}")
        html.append(f'<p><a href="{escape(link)}">Open the dashboard</a></p>')
    foot = "You get this email because someone with an SEO Pilot account scheduled it for you. Ask them to stop it."
    files = [("report.xlsx", to_xlsx(sheets))] if sheets else []
    if files and len(files[0][1]) > 10 * 1024 * 1024:
        files = [("report.csv", to_csv(*sheets[0][1:]))] if len(sheets) == 1 else []
    page_html = (f'<div style="font-family:Arial,sans-serif;max-width:760px;margin:auto;color:#1f2937">'
                 f"<h2>{escape(dashboard['name'])}</h2>{''.join(html)}"
                 f'<p style="color:#6b7280;font-size:12px">{foot}</p></div>')
    return "\n\n".join([dashboard["name"], *text, foot]), page_html, files


def send_report(db, plan: dict) -> None:
    dashboard = db.insight_dashboards.find_one({"_id": sources.object_id(plan["dashboard_id"]), "user_id": plan["user_id"]})
    if not dashboard:
        raise AnalyticsError("The dashboard no longer exists")
    if not smtp_configured():
        raise AnalyticsError("Email is not set up on this server")
    text, html, files = build_email(db, dashboard)
    subject = " ".join(f"{dashboard['name']} report".split())
    failed = []
    for address in plan["recipients"]:  # one email each, so recipients do not see one another
        try:
            send_email(address, subject, text, html, attachments=files)
        except Exception as error:
            logger.warning("Scheduled report email failed: %s", type(error).__name__)
            failed.append(address)
    if failed:
        raise AnalyticsError(f"Could not send to: {', '.join(failed)}")


def run_due(db, moment: datetime | None = None) -> int:
    """Send every report that is due. Returns how many were handled."""
    moment, handled = moment or datetime.now(timezone.utc), 0
    for plan in list(db.insight_schedules.find({"enabled": True})):
        due = plan.get("next_run_at")
        if not due or sources.aware(due) > moment:
            continue
        claimed = db.insight_schedules.find_one_and_update(
            {"_id": plan["_id"], "enabled": True, "next_run_at": due},
            {"$set": {"next_run_at": next_run(plan, moment), "last_run_at": moment}})
        if not claimed:
            continue  # another process took it
        handled += 1
        error = ""
        try:
            owner = db.users.find_one({"_id": sources.object_id(plan["user_id"])})
            if not owner or str(owner.get("status", "active")).lower() == "suspended":
                raise AnalyticsError("The account is not active")
            send_report(db, plan)
        except AnalyticsError as problem:
            error = str(problem)
        except Exception as problem:
            logger.exception("Scheduled report failed")
            error = f"Unexpected problem ({type(problem).__name__})"
        db.insight_schedules.update_one({"_id": plan["_id"]}, {"$set": {"last_error": error}})
    return handled


_stop = threading.Event()


def start(get_db) -> None:
    _stop.clear()

    def loop():
        while not _stop.wait(60):
            for job in (run_due, sources.refresh_due):
                try:
                    job(get_db())
                except Exception:
                    logger.exception("Insights background job failed")

    threading.Thread(target=loop, daemon=True, name="insights-scheduler").start()


def stop() -> None:
    _stop.set()
