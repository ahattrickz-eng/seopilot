"""Insights Studio API: data sources, dashboards, queries, exports, sharing and schedules."""

from __future__ import annotations

import re
import secrets
from datetime import timedelta
from typing import Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, EmailStr, Field, field_validator

from app.analytics import google_account, scheduler, sources, templates
from app.analytics.connectors import REGISTRY
from app.analytics.connectors.base import MAX_BYTES
from app.analytics.connectors.files import kind_of, parse_file
from app.analytics.engine import run_query
from app.analytics.formula import compile_formula, result_type, uses_aggregation
from app.analytics.types import AnalyticsError, build_fields
from app.analytics.widgets import TYPES, export_table, run_widget, to_csv, to_xlsx
from app.authentication.dependencies import get_current_user
from app.config.settings import settings
from app.database.connection import get_database
from app.database.ids import InvalidId, ObjectId
from app.services.activity_log_service import log_system_event
from app.services.email_service import smtp_configured
from app.services.rate_limiter import rate_limiter

router = APIRouter(prefix="/insights", tags=["Insights Studio"])

MAX_DASHBOARDS = 50
TOKEN = re.compile(r"^[A-Za-z0-9_-]{43}$")
PRIVATE = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow"}
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


# --------------------------------------------------------------------------- #
# Request models
# --------------------------------------------------------------------------- #
class DateRange(BaseModel):
    preset: Literal["", "all", "today", "yesterday", "last_7", "last_14", "last_28", "last_30", "last_90", "last_365",
                    "this_month", "last_month", "this_quarter", "this_year", "last_12_months", "custom"] = "all"
    start: str | None = Field(default=None, max_length=10)
    end: str | None = Field(default=None, max_length=10)


class DimensionRef(BaseModel):
    field: str = Field(max_length=60)
    grain: Literal["hour", "day", "week", "month", "quarter", "year", "weekday"] | None = None


class MetricRef(BaseModel):
    field: str = Field(max_length=60)
    agg: Literal["sum", "avg", "min", "max", "count", "count_distinct", "median"] | None = None
    label: str | None = Field(default=None, max_length=80)
    calc: Literal["", "percent", "running"] = ""


Scalar = str | int | float | bool | None


class FilterRef(BaseModel):
    field: str = Field(max_length=60)
    op: Literal["eq", "neq", "in", "not_in", "contains", "not_contains", "starts_with", "gt", "gte", "lt", "lte",
                "between", "is_null", "not_null"]
    value: Scalar | list[Scalar] = None


class SortRef(BaseModel):
    by: str = Field(default="", max_length=6)
    dir: Literal["asc", "desc"] = "desc"


class Widget(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,40}$")
    type: str
    title: str = Field(default="", max_length=120)
    x: int = Field(ge=0, le=11)
    y: int = Field(ge=0, le=500)
    w: int = Field(ge=1, le=12)
    h: int = Field(ge=1, le=40)
    source_id: str | None = Field(default=None, max_length=24)
    dimensions: list[DimensionRef] = Field(default_factory=list, max_length=8)
    breakdown: DimensionRef | None = None
    metrics: list[MetricRef] = Field(default_factory=list, max_length=12)
    filters: list[FilterRef] = Field(default_factory=list, max_length=12)
    date_field: str | None = Field(default=None, max_length=60)
    date_range: DateRange | None = None
    compare: bool = False
    sort: SortRef | None = None
    limit: int | None = Field(default=None, ge=1, le=5000)
    cross_filter: bool = False
    control_field: str | None = Field(default=None, max_length=60)
    default_value: Scalar | list[Scalar] = None
    text: str = Field(default="", max_length=5000)
    url: str = Field(default="", max_length=1000)
    target: float | None = None
    stacked: bool = True
    show_labels: bool = False
    good_when: Literal["up", "down"] = "up"
    align: Literal["left", "center", "right"] = "left"
    size: Literal["small", "normal", "large"] = "normal"

    @field_validator("type")
    @classmethod
    def known_type(cls, v):
        if v not in TYPES:
            raise ValueError("Unknown chart type")
        return v

    @field_validator("url")
    @classmethod
    def https_only(cls, v):
        if v and not re.match(r"^https://[^\s\"'<>]+$", v):
            raise ValueError("The image address must start with https://")
        return v


class Page(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,40}$")
    name: str = Field(min_length=1, max_length=60)
    widgets: list[Widget] = Field(default_factory=list, max_length=60)


class State(BaseModel):
    """The viewer's choices. Fields are never named here: the saved widgets decide them."""

    controls: dict[str, Any] = Field(default_factory=dict, max_length=60)
    cross: dict[str, Any] | None = None
    search: str = Field(default="", max_length=200)

    @field_validator("controls")
    @classmethod
    def check_controls(cls, v):
        for value in v.values():
            if isinstance(value, dict):
                DateRange(**value)
            elif isinstance(value, list):
                if len(value) > 500 or any(isinstance(x, (dict, list)) for x in value):
                    raise ValueError("Too many choices")
        return v


class CreateDashboard(BaseModel):
    name: str = Field(default="", max_length=120)
    template: str | None = Field(default=None, max_length=40)
    pages: list[Page] | None = Field(default=None, min_length=1, max_length=20)


class SaveDashboard(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    pages: list[Page] = Field(min_length=1, max_length=20)
    revision: int


class QueryRequest(BaseModel):
    widget: Widget
    page: list[Widget] = Field(default_factory=list, max_length=60)
    state: State = Field(default_factory=State)


class SharedQuery(BaseModel):
    page_id: str = Field(max_length=40)
    widget_id: str = Field(max_length=40)
    state: State = Field(default_factory=State)


class SourceRequest(BaseModel):
    name: str = Field(default="", max_length=120)
    connector: str = Field(max_length=40)
    config: dict[str, Any] = Field(default_factory=dict)
    refresh_hours: Literal[0, 1, 6, 12, 24, 168] = 0


class GoogleStart(BaseModel):
    connector: str = Field(max_length=40)


class GoogleFinish(BaseModel):
    state: str = Field(min_length=20, max_length=200)
    code: str = Field(min_length=4, max_length=2000)


class SourceChange(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    refresh_hours: Literal[0, 1, 6, 12, 24, 168] | None = None
    config: dict[str, Any] | None = None


class FieldChange(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9_]{1,60}$")
    name: str = Field(min_length=1, max_length=100)
    type: Literal["text", "number", "date", "boolean"] = "text"
    agg: Literal["sum", "avg", "min", "max", "count", "count_distinct", "median", "auto"] = "sum"
    hidden: bool = False
    format: Literal["", "percent", "currency", "duration"] = ""
    date_order: Literal["dmy", "mdy"] = "dmy"
    formula: str | None = Field(default=None, max_length=1000)


class FieldsRequest(BaseModel):
    fields: list[FieldChange] = Field(min_length=1, max_length=200)


class FormulaRequest(BaseModel):
    formula: str = Field(max_length=1000)


class ShareRequest(BaseModel):
    days: Literal[7, 30, 90] | None = 30


class ScheduleRequest(BaseModel):
    frequency: Literal["daily", "weekly", "monthly"] = "weekly"
    weekday: int = Field(default=0, ge=0, le=6)
    day: int = Field(default=1, ge=1, le=31)
    hour: int = Field(default=8, ge=0, le=23)
    offset: int = Field(default=0, ge=-720, le=840)
    recipients: list[EmailStr] = Field(min_length=1, max_length=5)
    enabled: bool = True


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
class guard:
    """Turns problems the user can fix into a clear 4xx answer."""

    def __enter__(self):
        return self

    def __exit__(self, kind, error, trace):
        if isinstance(error, sources.NotFound):
            raise HTTPException(404, str(error)) from error
        if isinstance(error, AnalyticsError):
            raise HTTPException(400, str(error)) from error
        return False


def _slow_down(user: dict, action: str, per_minute: int) -> None:
    rate_limiter.check(f"insights:{action}:{user['id']}", per_minute, 60)


def _dashboard(db, user_id: str, dashboard_id: str) -> dict:
    with guard():
        doc = db.insight_dashboards.find_one({"_id": sources.object_id(dashboard_id), "user_id": user_id})
        if not doc:
            raise sources.NotFound("This dashboard does not exist")
        return doc


def _share_open(doc: dict) -> bool:
    expires = sources.aware((doc.get("share") or {}).get("expires_at"))
    return bool(doc.get("share_token")) and (expires is None or expires > sources.now())


def _share_view(doc: dict) -> dict | None:
    return {"token": doc["share_token"], "open": _share_open(doc), **(doc.get("share") or {})} if doc.get("share_token") else None


def _view(doc: dict) -> dict:
    return {"id": str(doc["_id"]), "name": doc["name"], "pages": doc["pages"], "revision": doc["revision"],
            "created_at": doc["created_at"], "updated_at": doc["updated_at"], "share": _share_view(doc)}


def _pages(pages: list[Page]) -> list[dict]:
    out = [p.model_dump() for p in pages]
    ids = [w["id"] for p in out for w in p["widgets"]]
    if len(set(ids)) != len(ids) or len({p["id"] for p in out}) != len(out):
        raise HTTPException(400, "Two items have the same id")
    return out


def _download(body: bytes, name: str, kind: str) -> Response:
    plain = re.sub(r"[^A-Za-z0-9 _-]+", "", name).strip() or "data"
    media = XLSX if kind == "xlsx" else "text/csv; charset=utf-8"
    return Response(body, media_type=media, headers={
        "Content-Disposition": f"attachment; filename=\"{plain}.{kind}\"; filename*=UTF-8''{quote(name or 'data')}.{kind}",
        "Cache-Control": "no-store"})


def _export(db, user_id: str, widget: dict, page: list[dict], state: dict, kind: str) -> Response:
    with guard():
        header, rows = export_table(db, user_id, widget, page, state)
    title = widget.get("title") or "data"
    return _download(to_xlsx([(title, header, rows)]) if kind == "xlsx" else to_csv(header, rows), title, kind)


def _preview(data) -> dict:
    """First rows of a source, with calculated fields that work row by row."""
    shown = [f for f in data.fields if not data.is_aggregate(f)]
    return {
        "columns": [{"id": f["id"], "name": f["name"], "type": f["type"]} for f in shown],
        "rows": [[data.value(f, r) for f in shown] for r in data.rows[:50]],
    }


# --------------------------------------------------------------------------- #
# Data sources
# --------------------------------------------------------------------------- #
@router.get("/connectors")
def list_connectors(user: dict = Depends(get_current_user)):
    ctx = sources.context(get_database(), user["id"])
    return {"connectors": [c.view(ctx) for c in REGISTRY.values()]}


@router.get("/sources")
def list_sources(user: dict = Depends(get_current_user)):
    db = get_database()
    return {"sources": [sources.view(s) for s in db.insight_sources.find({"user_id": user["id"]}).sort("created_at", -1)]}


@router.post("/sources/test")
def test_source(data: SourceRequest, user: dict = Depends(get_current_user)):
    """Connect and show the first rows, without saving anything."""
    _slow_down(user, "connect", 20)
    with guard():
        _, table = sources.read_table(get_database(), user["id"], data.connector, data.config)
        preview = _preview(sources._dataset(build_fields(table), table.columns, table.rows[:50]))
        return {**preview, "row_count": len(table.rows), "truncated": table.truncated}


@router.post("/sources")
def create_source(data: SourceRequest, user: dict = Depends(get_current_user)):
    _slow_down(user, "connect", 20)
    db = get_database()
    with guard():
        config, table = sources.read_table(db, user["id"], data.connector, data.config)
        source = sources.create(db, user["id"], data.name, data.connector, config, table, data.refresh_hours)
    log_system_event("insights_source_created", f"Added the data source {source['name']}", user_id=user["id"],
                     user_email=user.get("email"), metadata={"connector": data.connector}, db=db)
    return {"source": sources.view(source, full=True)}


async def _body(request: Request) -> bytes:
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BYTES:
            raise HTTPException(413, f"The file is larger than {MAX_BYTES // 1024 // 1024} MB")
    if not body:
        raise HTTPException(400, "The file is empty")
    return bytes(body)


@router.post("/sources/upload")
async def upload_source(request: Request, filename: str, name: str = "", option: str = "", replace: str = "",
                        user: dict = Depends(get_current_user)):
    """The file is the request body. ``replace`` is the id of an uploaded source to update."""
    _slow_down(user, "connect", 20)
    body = await _body(request)

    def work():
        db = get_database()
        with guard():
            kind = kind_of(filename, body=body)
            table = parse_file(body, kind, option.strip()[:200])
            config = {"filename": filename[:200], "format": kind, "option": option.strip()[:200]}
            if replace:
                return sources.replace_file(db, user["id"], replace, table, config)
            return sources.create(db, user["id"], (name or filename.rsplit(".", 1)[0])[:120], "file", config, table)

    return {"source": sources.view(await run_in_threadpool(work), full=True)}


@router.get("/sources/{source_id}")
def get_source(source_id: str, user: dict = Depends(get_current_user)):
    db = get_database()
    with guard():
        source = sources.find_source(db, user["id"], source_id)
        out = {"source": sources.view(source, full=True), "used_by": sources.used_by(db, user["id"], source_id)}
        try:
            out["preview"] = _preview(sources.load(db, user["id"], source))
        except AnalyticsError as error:  # still open it, so the settings can be repaired
            out["preview"], out["preview_error"] = {"columns": [], "rows": []}, str(error)
        return out


@router.patch("/sources/{source_id}")
def change_source(source_id: str, data: SourceChange, user: dict = Depends(get_current_user)):
    db = get_database()
    with guard():
        source = sources.find_source(db, user["id"], source_id)
        if data.config is not None:
            _slow_down(user, "connect", 20)
            sources.change_config(db, user["id"], source_id, data.config)
        changes = {k: v for k, v in (("name", data.name), ("refresh_hours", data.refresh_hours)) if v is not None}
        if changes:
            db.insight_sources.update_one({"_id": source["_id"]}, {"$set": changes})
        return {"source": sources.view(sources.find_source(db, user["id"], source_id), full=True)}


@router.put("/sources/{source_id}/fields")
def save_fields(source_id: str, data: FieldsRequest, user: dict = Depends(get_current_user)):
    with guard():
        source = sources.change_fields(get_database(), user["id"], source_id, [f.model_dump() for f in data.fields])
        return {"source": sources.view(source, full=True)}


@router.post("/sources/{source_id}/formula")
def check_formula(source_id: str, data: FormulaRequest, user: dict = Depends(get_current_user)):
    """Check a formula and show what it gives, before it is saved."""
    _slow_down(user, "query", 300)
    db = get_database()
    with guard():
        loaded = sources.load(db, user["id"], sources.find_source(db, user["id"], source_id))
        node = compile_formula(data.formula, loaded.fields)
        draft = {"id": "draft_formula", "name": "Result", "formula": data.formula, "type": result_type(node)}
        probe = sources.Dataset([*loaded.fields, draft], loaded.rows)
        if uses_aggregation(node):
            example = [run_query(probe, {"metrics": [{"field": "draft_formula"}]})["totals"]["m0"]]
        else:
            example = [probe.value(draft, r) for r in loaded.rows[:5]]
        return {"type": draft["type"], "aggregate": uses_aggregation(node), "example": example}


@router.post("/sources/{source_id}/refresh")
def refresh_source(source_id: str, user: dict = Depends(get_current_user)):
    _slow_down(user, "connect", 20)
    with guard():
        return {"source": sources.view(sources.refresh(get_database(), user["id"], source_id), full=True)}


@router.post("/sources/{source_id}/dashboard")
def starter_dashboard(source_id: str, user: dict = Depends(get_current_user)):
    """A first dashboard with the fields of this data source."""
    db = get_database()
    with guard():
        source = sources.find_source(db, user["id"], source_id)
    return {"dashboard": _view(_insert(db, user, source["name"], templates.starter(source)))}


@router.delete("/sources/{source_id}")
def delete_source(source_id: str, user: dict = Depends(get_current_user)):
    with guard():
        sources.delete(get_database(), user["id"], source_id)
    return {"message": "Data source deleted"}


# --------------------------------------------------------------------------- #
# Google accounts
# --------------------------------------------------------------------------- #
def _google(connector_id: str):
    connector = REGISTRY.get(connector_id)
    if not getattr(connector, "scope", ""):
        raise AnalyticsError("This data source does not use a Google account")
    return connector


@router.get("/google/accounts")
def google_accounts(user: dict = Depends(get_current_user)):
    return {"ready": google_account.ready(), "accounts": google_account.accounts(get_database(), user["id"])}


@router.post("/google/start")
def google_start(data: GoogleStart, user: dict = Depends(get_current_user)):
    _slow_down(user, "google", 20)
    with guard():
        return {"url": google_account.start(get_database(), user["id"], _google(data.connector).scope)}


@router.post("/google/finish")
def google_finish(data: GoogleFinish, user: dict = Depends(get_current_user)):
    _slow_down(user, "google", 20)
    db = get_database()
    with guard():
        account = google_account.finish(db, user["id"], data.state, data.code)
    log_system_event("insights_google_connected", "Connected a Google account", user_id=user["id"],
                     user_email=user.get("email"), db=db)
    return {"account": account}


@router.get("/google/accounts/{account_id}/choices")
def google_choices(account_id: str, connector: str, user: dict = Depends(get_current_user)):
    """The properties, ad accounts or containers that this Google account can open."""
    _slow_down(user, "connect", 20)
    with guard():
        return {"choices": _google(connector).choices(account_id, sources.context(get_database(), user["id"]))}


@router.delete("/google/accounts/{account_id}")
def google_disconnect(account_id: str, user: dict = Depends(get_current_user)):
    with guard():
        google_account.disconnect(get_database(), user["id"], account_id)
    return {"message": "Google account disconnected"}


# --------------------------------------------------------------------------- #
# Dashboards
# --------------------------------------------------------------------------- #
@router.get("/templates")
def list_templates(user: dict = Depends(get_current_user)):
    return {"templates": templates.TEMPLATES}


@router.get("/dashboards")
def list_dashboards(user: dict = Depends(get_current_user)):
    db = get_database()
    planned = {s["dashboard_id"] for s in db.insight_schedules.find({"user_id": user["id"], "enabled": True})}
    return {"dashboards": [{
        "id": str(d["_id"]), "name": d["name"], "pages": len(d["pages"]),
        "charts": sum(len(p["widgets"]) for p in d["pages"]), "shared": _share_open(d),
        "scheduled": str(d["_id"]) in planned, "created_at": d["created_at"], "updated_at": d["updated_at"],
    } for d in db.insight_dashboards.find({"user_id": user["id"]}).sort("updated_at", -1)]}


def _insert(db, user: dict, name: str, pages: list[dict]) -> dict:
    if db.insight_dashboards.count_documents({"user_id": user["id"]}) >= MAX_DASHBOARDS:
        raise HTTPException(400, f"You can have up to {MAX_DASHBOARDS} dashboards. Delete one first")
    # Validated here too, so templates and copies follow the same rules as the editor
    pages = _pages([Page(**p) for p in pages])
    doc = {"_id": ObjectId(), "user_id": user["id"], "name": name.strip() or "Untitled dashboard", "pages": pages,
           "revision": 1, "share_token": "", "share": None, "created_at": sources.now(), "updated_at": sources.now()}
    db.insight_dashboards.insert_one(doc)
    log_system_event("insights_dashboard_created", f"Created the dashboard {doc['name']}", user_id=user["id"],
                     user_email=user.get("email"), db=db)
    return doc


@router.post("/dashboards")
def create_dashboard(data: CreateDashboard, user: dict = Depends(get_current_user)):
    """Empty, from a template, or from a design file (``pages``)."""
    db = get_database()
    if data.template:
        with guard():
            name, pages = templates.build(db, user["id"], data.template)
        return {"dashboard": _view(_insert(db, user, data.name or name, pages))}
    pages = [p.model_dump() for p in data.pages] if data.pages else [
        {"id": secrets.token_hex(6), "name": "Page 1", "widgets": []}]
    return {"dashboard": _view(_insert(db, user, data.name, pages))}


@router.get("/dashboards/{dashboard_id}")
def get_dashboard(dashboard_id: str, user: dict = Depends(get_current_user)):
    return {"dashboard": _view(_dashboard(get_database(), user["id"], dashboard_id))}


@router.put("/dashboards/{dashboard_id}")
def save_dashboard(dashboard_id: str, data: SaveDashboard, user: dict = Depends(get_current_user)):
    db = get_database()
    doc = _dashboard(db, user["id"], dashboard_id)
    saved = db.insight_dashboards.update_one(
        {"_id": doc["_id"], "user_id": user["id"], "revision": data.revision},
        {"$set": {"name": data.name.strip() or doc["name"], "pages": _pages(data.pages),
                  "revision": data.revision + 1, "updated_at": sources.now()}})
    if not saved.matched_count:
        raise HTTPException(409, "This dashboard was changed in another tab or by someone else. Reload it first")
    return {"dashboard": _view(_dashboard(db, user["id"], dashboard_id))}


@router.post("/dashboards/{dashboard_id}/duplicate")
def duplicate_dashboard(dashboard_id: str, user: dict = Depends(get_current_user)):
    db = get_database()
    doc = _dashboard(db, user["id"], dashboard_id)
    return {"dashboard": _view(_insert(db, user, f"{doc['name'][:110]} (copy)", doc["pages"]))}


@router.delete("/dashboards/{dashboard_id}")
def delete_dashboard(dashboard_id: str, user: dict = Depends(get_current_user)):
    db = get_database()
    doc = _dashboard(db, user["id"], dashboard_id)
    db.insight_dashboards.delete_one({"_id": doc["_id"]})
    db.insight_schedules.delete_many({"dashboard_id": dashboard_id, "user_id": user["id"]})
    return {"message": "Dashboard deleted"}


# --------------------------------------------------------------------------- #
# Queries and exports
# --------------------------------------------------------------------------- #
@router.post("/query")
def query(data: QueryRequest, user: dict = Depends(get_current_user)):
    """Data of one widget. The widget is sent along, so unsaved changes show at once."""
    _slow_down(user, "query", 600)
    with guard():
        return run_widget(get_database(), user["id"], data.widget.model_dump(), [w.model_dump() for w in data.page],
                          data.state.model_dump())


@router.post("/export/{kind}")
def export(kind: Literal["csv", "xlsx"], data: QueryRequest, user: dict = Depends(get_current_user)):
    _slow_down(user, "export", 30)
    return _export(get_database(), user["id"], data.widget.model_dump(), [w.model_dump() for w in data.page],
                   data.state.model_dump(), kind)


# --------------------------------------------------------------------------- #
# Sharing
# --------------------------------------------------------------------------- #
@router.post("/dashboards/{dashboard_id}/share")
def share_dashboard(dashboard_id: str, data: ShareRequest, user: dict = Depends(get_current_user)):
    """Create the link, or change the end date of an open one. A closed link never works again."""
    db = get_database()
    doc = _dashboard(db, user["id"], dashboard_id)
    expires = sources.now() + timedelta(days=data.days) if data.days else None
    if _share_open(doc):
        change = {"share.expires_at": expires}
    else:
        change = {"share_token": secrets.token_urlsafe(32),
                  "share": {"created_at": sources.now(), "expires_at": expires, "views": 0}}
    db.insight_dashboards.update_one({"_id": doc["_id"]}, {"$set": change})
    log_system_event("insights_dashboard_shared", f"Shared the dashboard {doc['name']}", user_id=user["id"],
                     user_email=user.get("email"), metadata={"expires_in_days": data.days}, db=db)
    return {"share": _share_view(_dashboard(db, user["id"], dashboard_id))}


@router.delete("/dashboards/{dashboard_id}/share")
def stop_sharing(dashboard_id: str, user: dict = Depends(get_current_user)):
    db = get_database()
    doc = _dashboard(db, user["id"], dashboard_id)
    db.insight_dashboards.update_one({"_id": doc["_id"]}, {"$set": {"share_token": "", "share": None}})
    return {"share": None}


def _open_shared(db, token: str) -> dict:
    """The same answer for every kind of bad link, so nothing can be guessed."""
    doc = db.insight_dashboards.find_one({"share_token": token}) if TOKEN.match(token) else None
    if doc and _share_open(doc):
        try:
            owner = db.users.find_one({"_id": ObjectId(doc["user_id"])})
        except (InvalidId, TypeError):
            owner = None
        if owner and str(owner.get("status", "active")).lower() != "suspended":
            return doc
    raise HTTPException(404, "This link is not available. It may have expired or been turned off by its owner.", headers=PRIVATE)


def _shared_widget(doc: dict, data: SharedQuery) -> tuple[dict, list[dict]]:
    page = next((p for p in doc["pages"] if p["id"] == data.page_id), None)
    widget = next((w for w in page["widgets"] if w["id"] == data.widget_id), None) if page else None
    if not widget:
        raise HTTPException(404, "This chart does not exist", headers=PRIVATE)
    return widget, page["widgets"]


@router.get("/shared/{token}")
def open_shared(token: str, request: Request, response: Response):
    rate_limiter.check(f"insights:shared-open:{request.client.host if request.client else ''}", 60, 60)
    db = get_database()
    doc = _open_shared(db, token)
    response.headers.update(PRIVATE)
    db.insight_dashboards.update_one({"_id": doc["_id"]}, {"$inc": {"share.views": 1}})
    # Fixed filters can hold private values (names, amounts), and viewers do not need them
    hidden = ("filters", "source_id")
    pages = [{**p, "widgets": [{k: v for k, v in w.items() if k not in hidden} for w in p["widgets"]]} for p in doc["pages"]]
    return {"dashboard": {"name": doc["name"], "pages": pages, "updated_at": doc["updated_at"]},
            "expires_at": (doc.get("share") or {}).get("expires_at")}


@router.post("/shared/{token}/query")
def query_shared(token: str, data: SharedQuery, response: Response):
    db = get_database()
    doc = _open_shared(db, token)
    rate_limiter.check(f"insights:shared-query:{doc['_id']}", 1200, 60)
    response.headers.update(PRIVATE)
    widget, page = _shared_widget(doc, data)
    with guard():
        return run_widget(db, doc["user_id"], widget, page, data.state.model_dump())


@router.post("/shared/{token}/export/{kind}")
def export_shared(token: str, kind: Literal["csv", "xlsx"], data: SharedQuery):
    db = get_database()
    doc = _open_shared(db, token)
    rate_limiter.check(f"insights:shared-export:{doc['_id']}", 30, 60)
    widget, page = _shared_widget(doc, data)
    return _export(db, doc["user_id"], widget, page, data.state.model_dump(), kind)


# --------------------------------------------------------------------------- #
# Scheduled emails
# --------------------------------------------------------------------------- #
def _plan(db, user_id: str, dashboard_id: str) -> dict | None:
    return db.insight_schedules.find_one({"dashboard_id": dashboard_id, "user_id": user_id})


def _plan_view(plan: dict | None) -> dict:
    keys = ("frequency", "weekday", "day", "hour", "offset", "recipients", "enabled", "next_run_at", "last_run_at", "last_error")
    return {"schedule": {k: plan.get(k) for k in keys} if plan else None, "email_ready": smtp_configured()}


@router.get("/dashboards/{dashboard_id}/schedule")
def get_schedule(dashboard_id: str, user: dict = Depends(get_current_user)):
    db = get_database()
    _dashboard(db, user["id"], dashboard_id)
    return _plan_view(_plan(db, user["id"], dashboard_id))


@router.put("/dashboards/{dashboard_id}/schedule")
def save_schedule(dashboard_id: str, data: ScheduleRequest, user: dict = Depends(get_current_user)):
    db = get_database()
    _dashboard(db, user["id"], dashboard_id)
    if not smtp_configured():
        raise HTTPException(503, "Email is not set up on this server. An administrator can do that in Platform settings")
    plan = data.model_dump()
    plan["recipients"] = sorted({r.lower() for r in plan["recipients"]})
    plan.update(next_run_at=scheduler.next_run(plan, sources.now()), last_error="")
    db.insight_schedules.update_one({"dashboard_id": dashboard_id, "user_id": user["id"]}, {"$set": plan}, upsert=True)
    log_system_event("insights_report_scheduled", "Scheduled a dashboard email", user_id=user["id"],
                     user_email=user.get("email"), metadata={"recipients": len(plan["recipients"])}, db=db)
    return _plan_view(_plan(db, user["id"], dashboard_id))


@router.post("/dashboards/{dashboard_id}/schedule/send")
def send_now(dashboard_id: str, user: dict = Depends(get_current_user)):
    """Send the report once, to the recipients that are saved."""
    db = get_database()
    plan = _plan(db, user["id"], dashboard_id)
    if not plan:
        raise HTTPException(400, "Save the schedule first")
    rate_limiter.check(f"insights:send:{user['id']}", 5, 3600)
    with guard():
        scheduler.send_report(db, plan)
    return {"message": f"Sent to {len(plan['recipients'])} address(es)"}


@router.delete("/dashboards/{dashboard_id}/schedule")
def delete_schedule(dashboard_id: str, user: dict = Depends(get_current_user)):
    db = get_database()
    db.insight_schedules.delete_many({"dashboard_id": dashboard_id, "user_id": user["id"]})
    return _plan_view(None)
