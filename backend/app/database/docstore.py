"""MySQL-backed document store.

Gives the application the small collection API it already uses (find, find_one,
insert_one, update_one, find_one_and_update, aggregate, ...) while every record
lives in MySQL 8. Each collection is one InnoDB table ``doc_<name>``:

    id   VARCHAR(64) PRIMARY KEY   -- the document _id (ObjectId hex)
    doc  JSON                      -- the document body
    ix_* generated, indexed columns for the fields the app filters on

Writes run in a transaction with ``SELECT ... FOR UPDATE`` so conditional
updates (credit deductions, refund flips) stay atomic across threads and
processes. Unique indexes raise ``app.database.ids.DuplicateKeyError``.

MySQL is the only database; ids and errors come from ``app.database.ids``.
"""

from __future__ import annotations

import base64
import copy
import json
import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Any, Iterable, Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, OperationalError

from app.database.ids import DuplicateKeyError, ObjectId, ReturnDocument


# --------------------------------------------------------------------------- #
# Index registry: fields that get a generated, indexed column per collection.
# (field path, unique-group or None). Fields sharing a unique group form one
# composite UNIQUE index. Equality / $in filters on these fields are pushed
# down to SQL; everything else is evaluated in Python on the narrowed rows.
# --------------------------------------------------------------------------- #
INDEXES: dict[str, list[tuple[str, str | None]]] = {
    "users": [("email", "u_email"), ("role", None), ("subscription.plan", None)],
    "email_otps": [("email", "u_email")],
    "pending_registrations": [("email", "u_email")],
    "password_resets": [("email", "u_email")],
    "email_change_codes": [("email", "u_email")],
    "websites": [("user_id", None)],
    "reports": [("website_id", None), ("user_id", None)],
    "fixes": [("website_id", None)],
    "report_pages": [("report_id", None), ("website_id", None), ("user_id", None)],
    "offpage_reports": [("website_id", None), ("user_id", None)],
    "report_shares": [("token", "u_token"), ("report_id", None), ("website_id", None), ("user_id", None)],
    "crawl_jobs": [("website_id", None), ("user_id", None), ("status", None)],
    "credit_transactions": [
        ("user_id", "u_idem"),
        ("idempotency_key", "u_idem"),
        ("status", None),
        ("transaction_type", None),
    ],
    "api_keys": [("key_hash", "u_key_hash"), ("user_id", None), ("status", None)],
    "wordpress_connections": [("user_id", None), ("site_domain", None), ("site_id", None)],
    "wordpress_usage": [("site_id", None), ("mode", None), ("event_type", None)],
    "wordpress_free_reports": [("site_id", None)],
    "insight_sources": [("user_id", None), ("connector", None)],
    "insight_google_accounts": [("user_id", None), ("sub", None)],
    "insight_google_states": [("user_id", None), ("state", None)],
    "insight_chunks": [("source_id", None), ("user_id", None)],
    "insight_dashboards": [("user_id", None), ("share_token", None)],
    "insight_schedules": [("user_id", None), ("dashboard_id", None)],
    "payments": [("order_id", "u_order"), ("user_id", None), ("status", None)],
    "invoices": [("user_id", None), ("email_status", None)],
    "refunds": [("payment", None), ("refund_id", None), ("status", None)],
    "system_logs": [("event_type", None), ("user_id", None)],
}

_IX_LEN = 255
_SAFE_NAME = re.compile(r"^[A-Za-z0-9_]+$")


def _col(field_path: str) -> str:
    return "ix_" + field_path.replace(".", "_")


def _json_path(field_path: str) -> str:
    return "$." + ".".join(f'"{p}"' for p in field_path.split("."))


# --------------------------------------------------------------------------- #
# JSON encoding (ObjectId / datetime / bytes round-trip)
# --------------------------------------------------------------------------- #
def _to_utc_naive(dt: datetime) -> datetime:
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _encode_default(value: Any) -> Any:
    if isinstance(value, ObjectId):
        return {"$oid": str(value)}
    if isinstance(value, datetime):
        return {"$date": _to_utc_naive(value).isoformat(timespec="microseconds")}
    if isinstance(value, date):
        return {"$date": datetime(value.year, value.month, value.day).isoformat(timespec="microseconds")}
    if isinstance(value, (set, tuple, frozenset)):
        return list(value)
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, bytes):
        return {"$binary": base64.b64encode(value).decode("ascii")}
    raise TypeError(f"Object of type {type(value).__name__} is not storable")


def _decode_hook(obj: dict) -> Any:
    if len(obj) == 1:
        if "$oid" in obj:
            return ObjectId(obj["$oid"])
        if "$date" in obj:
            # Returned as naive UTC datetimes
            return datetime.fromisoformat(obj["$date"])
        if "$binary" in obj:
            return base64.b64decode(obj["$binary"])
    return obj


def _dumps(doc: dict) -> str:
    return json.dumps(doc, default=_encode_default, ensure_ascii=False, separators=(",", ":"))


def _loads(raw: Any) -> dict:
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode("utf-8")
    return json.loads(raw, object_hook=_decode_hook)


def _id_key(value: Any) -> str:
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, str):
        return value
    return "~" + _dumps({"v": value})  # non-string ids, kept distinct


def _ix_value(value: Any) -> str | None:
    """The string MySQL stores in an ix_ column for this Python value."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, ObjectId):
        return str(value)[:_IX_LEN]
    if isinstance(value, str):
        return value[:_IX_LEN]
    if isinstance(value, int):
        return str(value)
    return None  # not pushed down


# --------------------------------------------------------------------------- #
# Query matching (Python side)
# --------------------------------------------------------------------------- #
_MISSING = object()


def _norm(v: Any) -> Any:
    if isinstance(v, datetime) and v.tzinfo is not None:
        return _to_utc_naive(v)
    return v


def _type_rank(v: Any) -> int:
    if v is None or v is _MISSING:
        return 1
    if isinstance(v, bool):
        return 8
    if isinstance(v, (int, float, Decimal)):
        return 2
    if isinstance(v, str):
        return 3
    if isinstance(v, dict):
        return 4
    if isinstance(v, list):
        return 5
    if isinstance(v, ObjectId):
        return 7
    if isinstance(v, datetime):
        return 9
    return 10


def _cmp(a: Any, b: Any) -> int | None:
    """Compare values of the same type; None when not comparable."""
    a, b = _norm(a), _norm(b)
    ra, rb = _type_rank(a), _type_rank(b)
    if ra != rb:
        return None
    try:
        if a == b:
            return 0
        return -1 if a < b else 1
    except TypeError:
        return None


def _resolve(doc: Any, path: str) -> list[Any]:
    """All values found at a dotted path (arrays are traversed)."""
    current = [doc]
    for part in path.split("."):
        nxt: list[Any] = []
        for item in current:
            if isinstance(item, dict):
                if part in item:
                    nxt.append(item[part])
            elif isinstance(item, list):
                if part.isdigit() and int(part) < len(item):
                    nxt.append(item[int(part)])
                else:
                    for el in item:
                        if isinstance(el, dict) and part in el:
                            nxt.append(el[part])
        current = nxt
    return current


def _eq(actual: Any, expected: Any) -> bool:
    if isinstance(actual, list) and not isinstance(expected, list):
        return any(_eq(el, expected) for el in actual)
    if expected is None:
        return actual is None
    if isinstance(actual, bool) != isinstance(expected, bool):
        return False
    return _cmp(actual, expected) == 0 if not isinstance(expected, (dict, list)) else actual == expected


_TYPE_NAMES = {
    "string": str, "object": dict, "array": list, "bool": bool, "date": datetime,
    "objectId": ObjectId, "null": type(None), "int": int, "long": int, "double": float,
}


def _op(values: list[Any], op: str, arg: Any, cond: dict) -> bool:
    present = values if values else [_MISSING]

    def any_val(pred) -> bool:
        out = []
        for v in present:
            if isinstance(v, list):
                out.extend(v)
                out.append(v)
            else:
                out.append(v)
        return any(pred(v) for v in out)

    if op == "$eq":
        return any(_eq(None if v is _MISSING else v, arg) for v in present)
    if op == "$ne":
        return not any(_eq(None if v is _MISSING else v, arg) for v in present)
    if op in ("$gt", "$gte", "$lt", "$lte"):
        def pred(v):
            if v is _MISSING:
                return False
            c = _cmp(v, arg)
            if c is None:
                return False
            return {"$gt": c > 0, "$gte": c >= 0, "$lt": c < 0, "$lte": c <= 0}[op]
        return any_val(pred)
    if op == "$in":
        return any(any(_eq(None if v is _MISSING else v, a) for a in arg) for v in present)
    if op == "$nin":
        return not any(any(_eq(None if v is _MISSING else v, a) for a in arg) for v in present)
    if op == "$exists":
        return bool(values) == bool(arg)
    if op == "$regex":
        flags = 0
        for ch in str(cond.get("$options", "")):
            flags |= {"i": re.I, "m": re.M, "s": re.S, "x": re.X}.get(ch, 0)
        pattern = arg if isinstance(arg, re.Pattern) else re.compile(str(arg), flags)
        return any_val(lambda v: isinstance(v, str) and pattern.search(v) is not None)
    if op == "$options":
        return True
    if op == "$type":
        types = arg if isinstance(arg, list) else [arg]
        py = tuple(_TYPE_NAMES[t] for t in types if t in _TYPE_NAMES)
        return any(v is not _MISSING and isinstance(v, py) and not (bool not in py and isinstance(v, bool) and int in py) for v in present)
    if op == "$size":
        return any(isinstance(v, list) and len(v) == arg for v in present)
    if op == "$all":
        return any(isinstance(v, list) and all(any(_eq(e, a) for e in v) for a in arg) for v in present)
    if op == "$elemMatch":
        return any(isinstance(v, list) and any(isinstance(e, dict) and matches(e, arg) for e in v) for v in present)
    if op == "$not":
        return not _match_field(values, arg)
    raise NotImplementedError(f"Query operator {op} is not supported by the MySQL store")


def _is_op_dict(cond: Any) -> bool:
    return isinstance(cond, dict) and bool(cond) and all(str(k).startswith("$") for k in cond)


def _match_field(values: list[Any], cond: Any) -> bool:
    if isinstance(cond, re.Pattern):
        return any(isinstance(v, str) and cond.search(v) for v in values)
    if _is_op_dict(cond):
        return all(_op(values, op, arg, cond) for op, arg in cond.items())
    if not values:
        return cond is None
    return any(_eq(v, cond) for v in values)


def matches(doc: dict, query: dict | None) -> bool:
    if not query:
        return True
    for key, cond in query.items():
        if key == "$or":
            if not any(matches(doc, q) for q in cond):
                return False
        elif key == "$and":
            if not all(matches(doc, q) for q in cond):
                return False
        elif key == "$nor":
            if any(matches(doc, q) for q in cond):
                return False
        elif key.startswith("$"):
            raise NotImplementedError(f"Top-level operator {key} is not supported")
        elif not _match_field(_resolve(doc, key), cond):
            return False
    return True


# --------------------------------------------------------------------------- #
# Updates
# --------------------------------------------------------------------------- #
def _set_path(doc: dict, path: str, value: Any) -> None:
    parts = path.split(".")
    cur: Any = doc
    for p in parts[:-1]:
        if isinstance(cur, list) and p.isdigit():
            cur = cur[int(p)]
            continue
        if not isinstance(cur.get(p), (dict, list)):
            cur[p] = {}
        cur = cur[p]
    last = parts[-1]
    if isinstance(cur, list) and last.isdigit():
        cur[int(last)] = value
    else:
        cur[last] = value


def _get_path(doc: dict, path: str, default: Any = None) -> Any:
    cur: Any = doc
    for p in path.split("."):
        if isinstance(cur, dict) and p in cur:
            cur = cur[p]
        elif isinstance(cur, list) and p.isdigit() and int(p) < len(cur):
            cur = cur[int(p)]
        else:
            return default
    return cur


def _unset_path(doc: dict, path: str) -> None:
    parts = path.split(".")
    cur: Any = doc
    for p in parts[:-1]:
        if not isinstance(cur, dict) or p not in cur:
            return
        cur = cur[p]
    if isinstance(cur, dict):
        cur.pop(parts[-1], None)


def _apply_update(doc: dict, update: dict, inserting: bool) -> dict:
    if not any(str(k).startswith("$") for k in update):
        new = copy.deepcopy(update)
        new["_id"] = doc.get("_id")
        return new
    out = copy.deepcopy(doc)
    for op, fields in update.items():
        if op == "$set":
            for p, v in fields.items():
                _set_path(out, p, copy.deepcopy(v))
        elif op == "$setOnInsert":
            if inserting:
                for p, v in fields.items():
                    _set_path(out, p, copy.deepcopy(v))
        elif op == "$unset":
            for p in fields:
                _unset_path(out, p)
        elif op == "$inc":
            for p, v in fields.items():
                _set_path(out, p, (_get_path(out, p, 0) or 0) + v)
        elif op == "$mul":
            for p, v in fields.items():
                _set_path(out, p, (_get_path(out, p, 0) or 0) * v)
        elif op in ("$min", "$max"):
            for p, v in fields.items():
                cur = _get_path(out, p, _MISSING)
                c = None if cur is _MISSING else _cmp(v, cur)
                if cur is _MISSING or (c is not None and ((op == "$min" and c < 0) or (op == "$max" and c > 0))):
                    _set_path(out, p, v)
        elif op == "$currentDate":
            for p in fields:
                _set_path(out, p, datetime.now(timezone.utc).replace(tzinfo=None))
        elif op in ("$push", "$addToSet"):
            for p, v in fields.items():
                arr = list(_get_path(out, p, []) or [])
                items = v["$each"] if isinstance(v, dict) and "$each" in v else [v]
                for item in items:
                    if op == "$push" or item not in arr:
                        arr.append(copy.deepcopy(item))
                if isinstance(v, dict) and "$slice" in v:
                    s = v["$slice"]
                    arr = arr[s:] if s < 0 else arr[:s]
                _set_path(out, p, arr)
        elif op == "$pull":
            for p, cond in fields.items():
                arr = list(_get_path(out, p, []) or [])
                if isinstance(cond, dict):
                    arr = [e for e in arr if not (matches(e, cond) if isinstance(e, dict) and not _is_op_dict(cond) else _match_field([e], cond))]
                else:
                    arr = [e for e in arr if e != cond]
                _set_path(out, p, arr)
        elif op == "$pop":
            for p, side in fields.items():
                arr = list(_get_path(out, p, []) or [])
                if arr:
                    arr = arr[1:] if side == -1 else arr[:-1]
                _set_path(out, p, arr)
        else:
            raise NotImplementedError(f"Update operator {op} is not supported by the MySQL store")
    return out


def _upsert_seed(query: dict) -> dict:
    seed: dict = {}
    for k, v in (query or {}).items():
        if k.startswith("$"):
            if k == "$and":
                for q in v:
                    seed.update(_upsert_seed(q))
            continue
        if _is_op_dict(v):
            if "$eq" in v:
                _set_path(seed, k, v["$eq"])
            continue
        _set_path(seed, k, copy.deepcopy(v))
    return seed


# --------------------------------------------------------------------------- #
# Sorting / projection
# --------------------------------------------------------------------------- #
class _Key:
    __slots__ = ("v",)

    def __init__(self, v: Any):
        self.v = _norm(v)

    def __lt__(self, other: "_Key") -> bool:
        ra, rb = _type_rank(self.v), _type_rank(other.v)
        if ra != rb:
            return ra < rb
        try:
            return self.v < other.v
        except TypeError:
            return False

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _Key) and _type_rank(self.v) == _type_rank(other.v) and self.v == other.v


def _normalize_sort(key_or_list: Any, direction: Any = None) -> list[tuple[str, int]]:
    if key_or_list is None:
        return []
    if isinstance(key_or_list, str):
        return [(key_or_list, int(direction or 1))]
    if isinstance(key_or_list, dict):
        return [(k, int(v)) for k, v in key_or_list.items()]
    return [(k, int(d)) for k, d in key_or_list]


def _sort_docs(docs: list[dict], spec: list[tuple[str, int]]) -> list[dict]:
    for path, direction in reversed(spec):
        docs.sort(key=lambda d, p=path: _Key(_get_path(d, p, None)), reverse=direction < 0)
    return docs


def _project(doc: dict, projection: Any) -> dict:
    if not projection:
        return doc
    if isinstance(projection, (list, tuple)):
        projection = {k: 1 for k in projection}
    include_id = bool(projection.get("_id", 1))
    fields = {k: v for k, v in projection.items() if k != "_id"}
    if not fields:
        out = dict(doc)
        if not include_id:
            out.pop("_id", None)
        return out
    inclusive = any(bool(v) for v in fields.values())
    if inclusive:
        out: dict = {}
        if include_id and "_id" in doc:
            out["_id"] = doc["_id"]
        for p, v in fields.items():
            if v:
                val = _get_path(doc, p, _MISSING)
                if val is not _MISSING:
                    _set_path(out, p, val)
        return out
    out = copy.deepcopy(doc)
    for p in fields:
        _unset_path(out, p)
    if not include_id:
        out.pop("_id", None)
    return out


# --------------------------------------------------------------------------- #
# Aggregation ($match, $group, $sort, $limit, $skip, $project, $count, $unwind)
# --------------------------------------------------------------------------- #
def _expr(doc: dict, e: Any) -> Any:
    if isinstance(e, str) and e.startswith("$"):
        return _get_path(doc, e[1:], None)
    if isinstance(e, dict):
        return {k: _expr(doc, v) for k, v in e.items()}
    return e


def _hashable(v: Any) -> Any:
    return _dumps({"v": v})


def _aggregate(docs: list[dict], pipeline: list[dict]) -> list[dict]:
    for stage in pipeline:
        (name, spec), = stage.items()
        if name == "$match":
            docs = [d for d in docs if matches(d, spec)]
        elif name == "$sort":
            docs = _sort_docs(docs, _normalize_sort(spec))
        elif name == "$limit":
            docs = docs[: int(spec)]
        elif name == "$skip":
            docs = docs[int(spec):]
        elif name == "$project":
            docs = [_project(d, spec) for d in docs]
        elif name == "$count":
            docs = [{spec: len(docs)}]
        elif name == "$unwind":
            path = (spec["path"] if isinstance(spec, dict) else spec)[1:]
            out = []
            for d in docs:
                for el in (_get_path(d, path, []) or []):
                    nd = copy.deepcopy(d)
                    _set_path(nd, path, el)
                    out.append(nd)
            docs = out
        elif name == "$group":
            groups: dict[Any, dict] = {}
            order: list[Any] = []
            for d in docs:
                gid = _expr(d, spec["_id"])
                key = _hashable(gid)
                if key not in groups:
                    groups[key] = {"_id": gid, "__acc": {}}
                    order.append(key)
                g = groups[key]
                for out_field, acc in spec.items():
                    if out_field == "_id":
                        continue
                    (aop, aexpr), = acc.items()
                    val = _expr(d, aexpr)
                    state = g["__acc"].setdefault(out_field, {"op": aop, "vals": []})
                    state["vals"].append(val)
            docs = []
            for key in order:
                g = groups[key]
                row = {"_id": g["_id"]}
                for out_field, state in g["__acc"].items():
                    vals, aop = state["vals"], state["op"]
                    nums = [v for v in vals if isinstance(v, (int, float)) and not isinstance(v, bool)]
                    if aop == "$sum":
                        row[out_field] = sum(nums)
                    elif aop == "$avg":
                        row[out_field] = (sum(nums) / len(nums)) if nums else None
                    elif aop in ("$min", "$max"):
                        present = [v for v in vals if v is not None]
                        row[out_field] = (min if aop == "$min" else max)(present, key=_Key) if present else None
                    elif aop == "$first":
                        row[out_field] = vals[0] if vals else None
                    elif aop == "$last":
                        row[out_field] = vals[-1] if vals else None
                    elif aop == "$push":
                        row[out_field] = vals
                    elif aop == "$addToSet":
                        seen, uniq = set(), []
                        for v in vals:
                            h = _hashable(v)
                            if h not in seen:
                                seen.add(h)
                                uniq.append(v)
                        row[out_field] = uniq
                    else:
                        raise NotImplementedError(f"Accumulator {aop} is not supported")
                docs.append(row)
        else:
            raise NotImplementedError(f"Aggregation stage {name} is not supported by the MySQL store")
    return docs


# --------------------------------------------------------------------------- #
# Results
# --------------------------------------------------------------------------- #
@dataclass
class InsertOneResult:
    inserted_id: Any
    acknowledged: bool = True


@dataclass
class InsertManyResult:
    inserted_ids: list[Any] = field(default_factory=list)
    acknowledged: bool = True


@dataclass
class UpdateResult:
    matched_count: int = 0
    modified_count: int = 0
    upserted_id: Any = None
    acknowledged: bool = True


@dataclass
class DeleteResult:
    deleted_count: int = 0
    acknowledged: bool = True


# --------------------------------------------------------------------------- #
# Cursor
# --------------------------------------------------------------------------- #
class Cursor:
    def __init__(self, collection: "Collection", query: dict | None, projection: Any):
        self._c = collection
        self._q = query or {}
        self._proj = projection
        self._sort: list[tuple[str, int]] = []
        self._skip = 0
        self._limit = 0
        self._result: list[dict] | None = None

    def sort(self, key_or_list: Any, direction: Any = None) -> "Cursor":
        self._sort = _normalize_sort(key_or_list, direction)
        return self

    def skip(self, n: int) -> "Cursor":
        self._skip = max(0, int(n or 0))
        return self

    def limit(self, n: int) -> "Cursor":
        self._limit = max(0, int(n or 0))
        return self

    def _run(self) -> list[dict]:
        if self._result is None:
            docs = self._c._select(self._q)
            if self._sort:
                docs = _sort_docs(docs, self._sort)
            if self._skip:
                docs = docs[self._skip:]
            if self._limit:
                docs = docs[: self._limit]
            self._result = [_project(d, self._proj) for d in docs]
        return self._result

    def __iter__(self) -> Iterator[dict]:
        return iter(self._run())

    def __len__(self) -> int:
        return len(self._run())

    def to_list(self, length: int | None = None) -> list[dict]:
        docs = self._run()
        return docs if length is None else docs[:length]


# --------------------------------------------------------------------------- #
# Collection
# --------------------------------------------------------------------------- #
class Collection:
    def __init__(self, store: "DocStore", name: str):
        if not _SAFE_NAME.match(name):
            raise ValueError(f"Invalid collection name: {name!r}")
        self.name = name
        self._store = store
        self.table = f"doc_{name}"
        self._indexed = {path: _col(path) for path, _ in INDEXES.get(name, [])}

    # ---- schema ----
    def _ensure(self) -> None:
        self._store._ensure_table(self.name)

    # ---- SQL pushdown ----
    def _where(self, query: dict | None) -> tuple[str, dict]:
        clauses: list[str] = []
        params: dict[str, Any] = {}
        for i, (key, cond) in enumerate((query or {}).items()):
            column = "id" if key == "_id" else self._indexed.get(key)
            if not column:
                continue
            conv = _id_key if key == "_id" else _ix_value
            if not _is_op_dict(cond) and not isinstance(cond, (dict, list, re.Pattern)):
                v = conv(cond)
                if v is not None:
                    params[f"p{i}"] = v
                    clauses.append(f"`{column}` = :p{i}")
            elif _is_op_dict(cond) and set(cond) <= {"$in"} and isinstance(cond.get("$in"), (list, tuple, set)):
                vals = [conv(v) for v in cond["$in"]]
                if vals and all(v is not None for v in vals):
                    names = []
                    for j, v in enumerate(vals):
                        params[f"p{i}_{j}"] = v
                        names.append(f":p{i}_{j}")
                    clauses.append(f"`{column}` IN ({', '.join(names)})")
                elif not vals:
                    clauses.append("1 = 0")
        return (" WHERE " + " AND ".join(clauses)) if clauses else "", params

    def _rows(self, conn, query: dict | None, lock: bool = False) -> list[tuple[str, dict]]:
        where, params = self._where(query)
        sql = f"SELECT id, doc FROM `{self.table}`{where} ORDER BY seq"
        if lock:
            sql += " FOR UPDATE"
        out = []
        for row_id, raw in conn.execute(text(sql), params):
            d = _loads(raw)
            d["_id"] = _restore_id(row_id)
            if matches(d, query):
                out.append((row_id, d))
        return out

    def _select(self, query: dict | None) -> list[dict]:
        self._ensure()
        with self._store.engine.connect() as conn:
            return [d for _, d in self._rows(conn, query)]

    # ---- reads ----
    def find(self, filter: dict | None = None, projection: Any = None, *args, **kwargs) -> Cursor:
        cur = Cursor(self, filter, projection)
        if kwargs.get("sort"):
            cur.sort(kwargs["sort"])
        if kwargs.get("skip"):
            cur.skip(kwargs["skip"])
        if kwargs.get("limit"):
            cur.limit(kwargs["limit"])
        return cur

    def find_one(self, filter: Any = None, projection: Any = None, *args, **kwargs) -> dict | None:
        if filter is not None and not isinstance(filter, dict):
            filter = {"_id": filter}
        cur = self.find(filter, projection, sort=kwargs.get("sort")).limit(1)
        docs = cur.to_list()
        return docs[0] if docs else None

    def count_documents(self, filter: dict | None = None, **kwargs) -> int:
        docs = self._select(filter)
        if kwargs.get("skip"):
            docs = docs[int(kwargs["skip"]):]
        if kwargs.get("limit"):
            docs = docs[: int(kwargs["limit"])]
        return len(docs)

    def estimated_document_count(self, **kwargs) -> int:
        self._ensure()
        with self._store.engine.connect() as conn:
            return int(conn.execute(text(f"SELECT COUNT(*) FROM `{self.table}`")).scalar() or 0)

    def distinct(self, key: str, filter: dict | None = None) -> list[Any]:
        seen, out = set(), []
        for d in self._select(filter):
            for v in _resolve(d, key):
                for item in (v if isinstance(v, list) else [v]):
                    h = _hashable(item)
                    if h not in seen:
                        seen.add(h)
                        out.append(item)
        return out

    def aggregate(self, pipeline: list[dict], **kwargs) -> Iterator[dict]:
        first_match = pipeline[0].get("$match") if pipeline and "$match" in pipeline[0] else None
        docs = self._select(first_match)
        rest = pipeline[1:] if first_match is not None else pipeline
        return iter(_aggregate(docs, rest))

    # ---- writes ----
    def _insert_row(self, conn, doc: dict) -> Any:
        if "_id" not in doc:
            doc["_id"] = ObjectId()  # also set on the caller's dict
        body = {k: v for k, v in doc.items() if k != "_id"}
        try:
            conn.execute(
                text(f"INSERT INTO `{self.table}` (id, doc) VALUES (:id, :doc)"),
                {"id": _id_key(doc["_id"]), "doc": _dumps(body)},
            )
        except IntegrityError as exc:
            raise _dup(exc) from exc
        return doc["_id"]

    def _write_row(self, conn, row_id: str, doc: dict) -> None:
        body = {k: v for k, v in doc.items() if k != "_id"}
        try:
            conn.execute(
                text(f"UPDATE `{self.table}` SET doc = :doc WHERE id = :id"),
                {"id": row_id, "doc": _dumps(body)},
            )
        except IntegrityError as exc:
            raise _dup(exc) from exc

    def insert_one(self, document: dict, *args, **kwargs) -> InsertOneResult:
        self._ensure()
        with self._store.tx() as conn:
            return InsertOneResult(self._insert_row(conn, document))

    def insert_many(self, documents: Iterable[dict], *args, **kwargs) -> InsertManyResult:
        self._ensure()
        ids = []
        with self._store.tx() as conn:
            for d in documents:
                ids.append(self._insert_row(conn, d))
        return InsertManyResult(ids)

    def _update(self, filter: dict, update: dict, upsert: bool, many: bool,
                return_doc: bool | None = None, sort: Any = None, projection: Any = None):
        self._ensure()

        def work(conn):
            rows = self._rows(conn, filter, lock=True)
            if sort:
                order = _sort_docs([d for _, d in rows], _normalize_sort(sort))
                pos = {id(d): r for r, d in rows}
                rows = [(pos[id(d)], d) for d in order]
            if not many:
                rows = rows[:1]
            result = UpdateResult(matched_count=len(rows))
            before = after = None
            for row_id, d in rows:
                new = _apply_update(d, update, inserting=False)
                new["_id"] = d["_id"]
                if new != d:
                    self._write_row(conn, row_id, new)
                    result.modified_count += 1
                before, after = d, new
            if not rows and upsert:
                seed = _upsert_seed(filter)
                if "_id" not in seed and "_id" in (update.get("$set") or {}):
                    seed["_id"] = update["$set"]["_id"]
                new = _apply_update(seed, update, inserting=True)
                if "_id" in seed:
                    new["_id"] = seed["_id"]
                result.upserted_id = self._insert_row(conn, new)
                after = new
            return result, before, after

        result, before, after = self._store.with_retry(work)
        if return_doc is None:
            return result
        chosen = after if return_doc else before
        return _project(chosen, projection) if chosen is not None else None

    def update_one(self, filter: dict, update: dict, upsert: bool = False, **kwargs) -> UpdateResult:
        return self._update(filter or {}, update, upsert, many=False, sort=kwargs.get("sort"))

    def update_many(self, filter: dict, update: dict, upsert: bool = False, **kwargs) -> UpdateResult:
        return self._update(filter or {}, update, upsert, many=True)

    def replace_one(self, filter: dict, replacement: dict, upsert: bool = False, **kwargs) -> UpdateResult:
        return self._update(filter or {}, {k: v for k, v in replacement.items() if k != "_id"}, upsert, many=False)

    def find_one_and_update(self, filter: dict, update: dict, projection: Any = None, sort: Any = None,
                            upsert: bool = False, return_document: Any = ReturnDocument.BEFORE, **kwargs):
        return self._update(filter or {}, update, upsert, many=False,
                            return_doc=bool(return_document), sort=sort, projection=projection)

    def find_one_and_delete(self, filter: dict, projection: Any = None, sort: Any = None, **kwargs):
        self._ensure()

        def work(conn):
            rows = self._rows(conn, filter, lock=True)
            if sort:
                order = _sort_docs([d for _, d in rows], _normalize_sort(sort))
                pos = {id(d): r for r, d in rows}
                rows = [(pos[id(d)], d) for d in order]
            if not rows:
                return None
            row_id, d = rows[0]
            conn.execute(text(f"DELETE FROM `{self.table}` WHERE id = :id"), {"id": row_id})
            return d

        d = self._store.with_retry(work)
        return _project(d, projection) if d is not None else None

    def _delete(self, filter: dict | None, many: bool) -> DeleteResult:
        self._ensure()

        def work(conn):
            rows = self._rows(conn, filter, lock=True)
            if not many:
                rows = rows[:1]
            for row_id, _ in rows:
                conn.execute(text(f"DELETE FROM `{self.table}` WHERE id = :id"), {"id": row_id})
            return DeleteResult(len(rows))

        return self._store.with_retry(work)

    def delete_one(self, filter: dict, **kwargs) -> DeleteResult:
        return self._delete(filter, many=False)

    def delete_many(self, filter: dict, **kwargs) -> DeleteResult:
        return self._delete(filter, many=True)

    # Indexes are declared in INDEXES and created with the table.
    def create_index(self, *args, **kwargs) -> str:
        self._ensure()
        return ""

    def drop(self) -> None:
        with self._store.tx() as conn:
            conn.execute(text(f"DROP TABLE IF EXISTS `{self.table}`"))
        self._store._created.discard(self.name)


def _restore_id(row_id: str) -> Any:
    if len(row_id) == 24 and ObjectId.is_valid(row_id):
        return ObjectId(row_id)
    if row_id.startswith("~"):
        return _loads(row_id[1:])["v"]
    return row_id


def _dup(exc: IntegrityError) -> Exception:
    code = getattr(getattr(exc, "orig", None), "args", [None])[0]
    if code == 1062:
        return DuplicateKeyError(str(exc.orig))
    return exc


# --------------------------------------------------------------------------- #
# Store
# --------------------------------------------------------------------------- #
class DocStore:
    def __init__(self, url: str):
        self.engine: Engine = create_engine(
            url,
            pool_pre_ping=True,
            pool_recycle=1800,
            pool_size=10,
            max_overflow=20,
            future=True,
        )
        self._created: set[str] = set()
        self._collections: dict[str, Collection] = {}

    def ping(self) -> None:
        with self.engine.connect() as conn:
            conn.execute(text("SELECT 1"))

    def tx(self):
        return self.engine.begin()

    def with_retry(self, work, attempts: int = 4):
        for attempt in range(attempts):
            try:
                with self.engine.begin() as conn:
                    return work(conn)
            except OperationalError as exc:
                code = getattr(getattr(exc, "orig", None), "args", [None])[0]
                if code in (1213, 1205) and attempt < attempts - 1:  # deadlock / lock wait timeout
                    time.sleep(0.05 * (attempt + 1))
                    continue
                raise

    def _ensure_table(self, name: str) -> None:
        if name in self._created:
            return
        specs = INDEXES.get(name, [])
        cols, keys = [], []
        uniques: dict[str, list[str]] = {}
        for path, group in specs:
            col = _col(path)
            jp = _json_path(path)
            expr = (
                f"LEFT(COALESCE(JSON_UNQUOTE(JSON_EXTRACT(doc, '{jp}.\"$oid\"')), "
                f"JSON_UNQUOTE(JSON_EXTRACT(doc, '{jp}'))), {_IX_LEN})"
            )
            cols.append(f"`{col}` VARCHAR({_IX_LEN}) GENERATED ALWAYS AS ({expr}) STORED")
            if group:
                uniques.setdefault(group, []).append(col)
            else:
                keys.append(f"KEY `k_{col}` (`{col}`)")
        for group, gcols in uniques.items():
            keys.append(f"UNIQUE KEY `{group}` ({', '.join(f'`{c}`' for c in gcols)})")
            if len(gcols) > 1:
                keys.append(f"KEY `k_{gcols[0]}` (`{gcols[0]}`)")
        ddl = (
            f"CREATE TABLE IF NOT EXISTS `doc_{name}` ("
            "`id` VARCHAR(64) NOT NULL PRIMARY KEY, "
            "`seq` BIGINT NOT NULL AUTO_INCREMENT UNIQUE, "
            "`doc` JSON NOT NULL, "
            "`created_at` TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), "
            "`updated_at` TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6)"
            + "".join(", " + c for c in cols)
            + "".join(", " + k for k in keys)
            + ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci"
        )
        with self.engine.begin() as conn:
            conn.execute(text(ddl))
        self._created.add(name)

    def ensure_all(self) -> None:
        for name in INDEXES:
            self._ensure_table(name)

    def get_collection(self, name: str) -> Collection:
        col = self._collections.get(name)
        if col is None:
            col = self._collections[name] = Collection(self, name)
        return col

    def __getitem__(self, name: str) -> Collection:
        return self.get_collection(name)

    def __getattr__(self, name: str) -> Collection:
        if name.startswith("_"):
            raise AttributeError(name)
        return self.get_collection(name)

    def list_collection_names(self) -> list[str]:
        with self.engine.connect() as conn:
            rows = conn.execute(text("SHOW TABLES LIKE 'doc\\_%'"))
            return [r[0][4:] for r in rows]

    def close(self) -> None:
        self.engine.dispose()
