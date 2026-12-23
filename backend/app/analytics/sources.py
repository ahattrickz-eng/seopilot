"""Data sources: create, store, refresh and load.

Imported rows are kept as they came in (compressed, in pieces small enough for MySQL's
packet limit), and converted to the chosen field types when they are loaded. Changing a
field's type therefore never needs a new import.
"""

from __future__ import annotations

import base64
import json
import threading
import time
import uuid
import zlib
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from typing import Any

from app.analytics import google_account
from app.analytics.connectors import Context, get_connector
from app.analytics.engine import Dataset
from app.analytics.formula import compile_formula, result_type
from app.analytics.types import AnalyticsError, Table, build_fields, convert
from app.analytics.vault import decrypt, encrypt
from app.database.ids import InvalidId, ObjectId
from app.utils.logger import logger

MAX_SOURCES = 50
PIECE = 600_000  # characters; MySQL's default packet limit is 1 MB
LIVE_SECONDS = 20
CACHE_ROWS = 300_000


class NotFound(AnalyticsError):
    pass


def now() -> datetime:
    return datetime.now(timezone.utc)


def aware(value: datetime | None) -> datetime | None:
    return value if value is None or value.tzinfo else value.replace(tzinfo=timezone.utc)


def object_id(value: Any) -> ObjectId:
    try:
        return ObjectId(value)
    except (InvalidId, TypeError):
        raise NotFound("This item does not exist")


def find_source(db, user_id: str, source_id: Any) -> dict:
    source = db.insight_sources.find_one({"_id": object_id(source_id), "user_id": user_id})
    if not source:
        raise NotFound("This data source does not exist")
    return source


# --------------------------------------------------------------------------- #
# Secrets
# --------------------------------------------------------------------------- #
def _secret_keys(connector) -> set[str]:
    return {f.key for f in connector.config_fields if f.secret}


def lock_config(connector, config: dict) -> dict:
    secret = _secret_keys(connector)
    return {k: encrypt(v) if k in secret else v for k, v in config.items()}


def open_config(connector, config: dict) -> dict:
    secret = _secret_keys(connector)
    return {k: decrypt(v) if k in secret else v for k, v in config.items()}


# --------------------------------------------------------------------------- #
# Stored rows
# --------------------------------------------------------------------------- #
def _store(db, source_id: str, user_id: str, table: Table) -> str:
    version = uuid.uuid4().hex
    packed = base64.b64encode(zlib.compress(
        json.dumps({"columns": table.columns, "rows": table.rows}, separators=(",", ":")).encode(), 6)).decode()
    for n, start in enumerate(range(0, len(packed), PIECE)):
        db.insight_chunks.insert_one({
            "source_id": source_id, "user_id": user_id, "version": version, "n": n, "data": packed[start:start + PIECE]})
    return version


def _stored(db, source: dict) -> tuple[list[str], list[list]]:
    pieces = [c for c in db.insight_chunks.find({"source_id": str(source["_id"])}) if c["version"] == source["version"]]
    pieces.sort(key=lambda c: c["n"])
    if not pieces:
        raise AnalyticsError("The data of this source is missing. Refresh it")
    body = json.loads(zlib.decompress(base64.b64decode("".join(p["data"] for p in pieces))))
    return body["columns"], body["rows"]


def _dataset(fields: list[dict], columns: list[str], rows: list[list]) -> Dataset:
    position = {c: i for i, c in enumerate(columns)}
    plan = [(f["id"], position[f["column"]], f["type"], f.get("date_order") or "dmy")
            for f in fields if f.get("column") in position]
    return Dataset(fields, [{fid: convert(row[i], type_, order) for fid, i, type_, order in plan} for row in rows])


# --------------------------------------------------------------------------- #
# Loading, with a small in-memory cache
# --------------------------------------------------------------------------- #
_cache: OrderedDict[tuple, tuple[float, Dataset]] = OrderedDict()
_lock = threading.Lock()
_refreshing: set[str] = set()


def forget(user_id: str | None = None) -> None:
    with _lock:
        for key in [k for k in _cache if user_id is None or k[0] == user_id]:
            del _cache[key]


def _remember(key: tuple, data: Dataset) -> Dataset:
    with _lock:
        _cache[key] = (time.monotonic(), data)
        _cache.move_to_end(key)
        while len(_cache) > 1 and sum(len(d.rows) for _, d in _cache.values()) > CACHE_ROWS:
            _cache.popitem(last=False)
    return data


def context(db, user_id: str) -> Context:
    ctx = Context(db=db, user_id=user_id)

    def load_named(source_id: str):
        source = find_source(db, user_id, source_id)
        return load(db, user_id, source), source["name"]

    ctx.load = load_named
    return ctx


def load(db, user_id: str, source: dict) -> Dataset:
    """The converted rows of a source, imported or live."""
    connector = get_connector(source["connector"])
    stamp = str(source.get("fields_at") or "")
    key = (user_id, str(source["_id"]), source.get("version") or "", stamp)
    with _lock:
        hit = _cache.get(key)
        if hit and (not connector.live or time.monotonic() - hit[0] < LIVE_SECONDS):
            _cache.move_to_end(key)
            return hit[1]
    if connector.live:
        table = connector.fetch(open_config(connector, source["config"]), context(db, user_id))
        return _remember(key, _dataset(source["fields"], table.columns, table.rows))
    _refresh_if_old(db, source)
    return _remember(key, _dataset(source["fields"], *_stored(db, source)))


def _refresh_if_old(db, source: dict) -> None:
    """Start a refresh in the background. People keep seeing the last good data meanwhile."""
    hours, last = source.get("refresh_hours"), aware(source.get("checked_at"))
    if not hours or source["connector"] == "file" or (last and now() - last < timedelta(hours=hours)):
        return
    source_id = str(source["_id"])
    with _lock:
        if source_id in _refreshing:
            return
        _refreshing.add(source_id)

    def work():
        try:
            refresh(db, source["user_id"], source_id)
        except AnalyticsError:
            pass  # saved on the source as last_error
        except Exception:
            logger.exception("Background refresh of data source %s failed", source_id)
        finally:
            with _lock:
                _refreshing.discard(source_id)

    threading.Thread(target=work, daemon=True, name=f"insights-refresh-{source_id}").start()


def refresh_due(db) -> None:
    """Called by the scheduler, so sources stay fresh even when nobody is looking."""
    for source in db.insight_sources.find({}):
        _refresh_if_old(db, source)


# --------------------------------------------------------------------------- #
# Create and change
# --------------------------------------------------------------------------- #
def read_table(db, user_id: str, connector_id: str, config: dict) -> tuple[dict, Table]:
    """Check the settings and read the data once. Returns (clean settings, data)."""
    connector = get_connector(connector_id)
    ctx = context(db, user_id)
    clean = connector.clean(config or {}, ctx)
    return clean, connector.fetch(clean, ctx)


def create(db, user_id: str, name: str, connector_id: str, config: dict, table: Table, refresh_hours: int = 0) -> dict:
    if db.insight_sources.count_documents({"user_id": user_id}) >= MAX_SOURCES:
        raise AnalyticsError(f"You can have up to {MAX_SOURCES} data sources. Delete one first")
    connector = get_connector(connector_id)
    source_id = ObjectId()
    doc = {
        "_id": source_id, "user_id": user_id, "name": name.strip()[:120] or connector.name, "connector": connector_id,
        "config": lock_config(connector, config), "fields": build_fields(table), "fields_at": now(),
        "version": "" if connector.live else _store(db, str(source_id), user_id, table),
        "row_count": len(table.rows), "truncated": table.truncated, "refresh_hours": refresh_hours,
        "created_at": now(), "refreshed_at": now(), "checked_at": now(), "last_error": "",
    }
    db.insight_sources.insert_one(doc)
    return db.insight_sources.find_one({"_id": source_id})


def _replace(db, source: dict, table: Table, extra: dict | None = None) -> dict:
    """Swap in new rows. The old ones are removed only after the new ones are in use."""
    connector, source_id = get_connector(source["connector"]), str(source["_id"])
    version = "" if connector.live else _store(db, source_id, source["user_id"], table)
    db.insight_sources.update_one({"_id": source["_id"]}, {"$set": {
        "fields": build_fields(table, source["fields"]), "fields_at": now(), "version": version,
        "row_count": len(table.rows), "truncated": table.truncated,
        "refreshed_at": now(), "checked_at": now(), "last_error": "", **(extra or {}),
    }})
    if source.get("version"):
        db.insight_chunks.delete_many({"source_id": source_id, "version": source["version"]})
    forget(source["user_id"])
    return db.insight_sources.find_one({"_id": source["_id"]})


def refresh(db, user_id: str, source_id: Any) -> dict:
    source = find_source(db, user_id, source_id)
    connector = get_connector(source["connector"])
    try:
        table = connector.fetch(open_config(connector, source["config"]), context(db, user_id))
    except AnalyticsError as error:
        db.insight_sources.update_one({"_id": source["_id"]}, {"$set": {"checked_at": now(), "last_error": str(error)}})
        raise
    return _replace(db, source, table)


def replace_file(db, user_id: str, source_id: Any, table: Table, config: dict) -> dict:
    source = find_source(db, user_id, source_id)
    if source["connector"] != "file":
        raise AnalyticsError("Only uploaded files can be replaced by a file")
    return _replace(db, source, table, {"config": config})


def change_config(db, user_id: str, source_id: Any, config: dict) -> dict:
    """New settings. A secret that is left empty keeps its saved value."""
    source = find_source(db, user_id, source_id)
    connector = get_connector(source["connector"])
    if source["connector"] == "file":
        raise AnalyticsError("Upload a new file instead")
    saved = open_config(connector, source["config"])
    merged = {**config, **{k: saved.get(k, "") for k in _secret_keys(connector) if not config.get(k)}}
    if source["connector"] == "web" and not config.get("header_value") and _origin(merged) != _origin(saved):
        merged["header_value"] = ""  # a saved key is never sent to a different site
    if source["connector"] == "mysql" and not config.get("password") and (
            merged.get("host"), str(merged.get("port"))) != (saved.get("host"), str(saved.get("port"))):
        merged["password"] = ""
    clean, table = read_table(db, user_id, source["connector"], merged)
    return _replace(db, source, table, {"config": lock_config(connector, clean)})


def _origin(config: dict) -> str:
    return "/".join(str(config.get("url") or "").split("/")[:3]).lower()


def change_fields(db, user_id: str, source_id: Any, changes: list[dict]) -> dict:
    """Save names, types, aggregations and formulas. Columns cannot be added or removed."""
    source = find_source(db, user_id, source_id)
    existing = {f["id"]: f for f in source["fields"]}
    sent = {c["id"]: c for c in changes}
    if len(sent) != len(changes):
        raise AnalyticsError("Two fields have the same id")
    fields = []
    for c in changes:
        base = existing.get(c["id"])
        if not c.get("formula") and not (base and base.get("column")):
            raise AnalyticsError(f"The field '{c['name']}' needs a formula")
        if base and base.get("column") and c.get("formula"):
            raise AnalyticsError("A column of the data cannot become a formula. Add a new field instead")
        fields.append({
            **{k: base[k] for k in ("column",) if base and k in base},
            "id": c["id"], "name": c["name"].strip(), "type": c["type"], "agg": c["agg"], "hidden": c["hidden"],
            "format": c["format"], **({"formula": c["formula"].strip()} if c.get("formula") else {"date_order": c["date_order"]}),
        })
    missing = [f["name"] for f in source["fields"] if f.get("column") and f["id"] not in sent]
    if missing:
        raise AnalyticsError(f"Columns can be hidden, but not removed: {', '.join(missing[:5])}")
    names = [f["name"].lower() for f in fields]
    if "" in names or len(set(names)) != len(names):
        raise AnalyticsError("Every field needs its own name")
    for f in fields:
        if f.get("formula"):
            try:
                f["type"] = result_type(compile_formula(f["formula"], fields, (f["id"],)))
            except AnalyticsError as error:
                raise AnalyticsError(f"{f['name']}: {error}")
    db.insight_sources.update_one({"_id": source["_id"]}, {"$set": {"fields": fields, "fields_at": now()}})
    forget(user_id)
    return db.insight_sources.find_one({"_id": source["_id"]})


def used_by(db, user_id: str, source_id: str) -> list[str]:
    """Names of the dashboards and blends that need this source."""
    names = [d["name"] for d in db.insight_dashboards.find({"user_id": user_id})
             if any(w.get("source_id") == source_id for p in d["pages"] for w in p["widgets"])]
    return names + [s["name"] for s in db.insight_sources.find({"user_id": user_id, "connector": "blend"})
                    if any(t["source_id"] == source_id for t in s["config"]["tables"])]


def delete(db, user_id: str, source_id: Any) -> None:
    source = find_source(db, user_id, source_id)
    users = used_by(db, user_id, str(source["_id"]))
    if users:
        raise AnalyticsError(f"Still used by: {', '.join(users[:5])}. Remove it there first")
    db.insight_sources.delete_one({"_id": source["_id"]})
    db.insight_chunks.delete_many({"source_id": str(source["_id"])})
    forget(user_id)


def delete_everything(db, user_id: str) -> dict:
    """When an account is deleted."""
    counts = {f"insight_{n}": db[f"insight_{n}"].delete_many({"user_id": user_id}).deleted_count
              for n in ("dashboards", "schedules", "sources", "chunks")}
    counts["insight_google_accounts"] = google_account.delete_everything(db, user_id)
    forget(user_id)
    return counts


def view(source: dict, ctx: Context | None = None, full: bool = False) -> dict:
    """What the browser may see. Secrets are never sent back."""
    connector = get_connector(source["connector"])
    out = {
        "id": str(source["_id"]), "connector": source["connector"], "connector_name": connector.name,
        "live": connector.live, "fields": source["fields"],
        **{k: source.get(k) for k in ("name", "row_count", "truncated", "refresh_hours", "created_at", "refreshed_at", "last_error")},
    }
    if full:
        secret = _secret_keys(connector)
        out["config"] = {k: "" if k in secret else v for k, v in source["config"].items()}
        out["saved_secrets"] = [k for k in secret if source["config"].get(k)]
    return out
