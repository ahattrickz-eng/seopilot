"""Insights Studio: engine, formulas, connectors, blends, dashboards, sharing, schedules."""

from datetime import date, datetime, timedelta, timezone
import io
import json

import httpx
from openpyxl import Workbook, load_workbook
import pytest

from app.analytics import scheduler, sources
from app.analytics.connectors import base, google_api
from app.analytics.connectors.files import parse_csv, parse_json, parse_xlsx
from app.analytics.connectors.mysql_db import build_sql
from app.analytics.engine import Dataset, previous_range, resolve_range, run_query, truncate
from app.analytics.formula import compile_formula, evaluate, result_type
from app.analytics.types import AnalyticsError, build_fields, detect, to_date, to_number
from app.database.ids import ObjectId
from tests.test_saas_platform import _register_and_headers, client, fake_db  # noqa: F401 (fixtures)

SALES = b"""Day,Region,Product,Units,Price
2026-01-01,North,Pen,10,1.5
2026-01-01,South,Pen,5,1.5
2026-01-03,North,Book,2,12
2026-02-10,South,Book,4,10
2026-02-11,,Pen,1,2
"""


def dataset(body=SALES, extra=()):
    table = parse_csv(body)
    return sources._dataset(build_fields(table) + list(extra), table.columns, table.rows)


def formula_field(name, formula):
    return {"id": name.lower(), "name": name, "formula": formula, "type": "number", "agg": "auto"}


@pytest.fixture(autouse=True)
def clean_cache():
    sources.forget()
    yield
    sources.forget()


# --------------------------------------------------------------------------- #
# Types
# --------------------------------------------------------------------------- #
def test_numbers_dates_and_detection():
    assert to_number("1,234.5") == 1234.5 and to_number("$ 40") == 40 and to_number("12%") == 12
    assert to_number("1,23") is None and to_number("abc") is None and to_number("-") is None
    assert to_date("2026-03-04T23:30:00-02:00") == "2026-03-05T01:30:00"
    assert to_date("31/12/2025") == "2025-12-31" and to_date("12/31/2025", "mdy") == "2025-12-31"
    assert to_date("2026-02-30") is None
    assert detect(["1", "", "2.5"]) == ("number", "dmy")
    assert detect(["00123", "00456"])[0] == "text"  # postcodes keep their zeros
    assert detect(["12/31/2025", "01/02/2026"]) == ("date", "mdy")
    assert detect(["yes", "no"])[0] == "boolean" and detect(["1", "x"])[0] == "text"


def test_csv_json_and_excel_give_the_same_table():
    assert parse_csv("a;b\n1;x\n".encode("utf-16")).rows == [["1", "x"]]
    assert parse_csv(b"a,a,\n1,2,3\n").columns == ["a", "a (2)", "Column 3"]
    table = parse_json(b'{"data":{"items":[{"a":1,"user":{"city":"Oslo"}},{"a":2,"tags":[1]}]}}', "data.items")
    assert table.columns == ["a", "user.city", "tags"] and table.rows == [[1, "Oslo", None], [2, None, "[1]"]]
    book = Workbook()
    book.active.append(["Day", "Units"])
    book.active.append([datetime(2026, 1, 1), 10])
    out = io.BytesIO()
    book.save(out)
    table = parse_xlsx(out.getvalue())
    assert build_fields(table)[0]["type"] == "date" and table.rows == [["2026-01-01T00:00:00", 10]]
    for bad in (lambda: parse_json(b"{oops"), lambda: parse_xlsx(b"PK nope"), lambda: parse_csv(b"  ")):
        with pytest.raises(AnalyticsError):
            bad()


# --------------------------------------------------------------------------- #
# Formulas
# --------------------------------------------------------------------------- #
def test_formulas():
    data = dataset()
    row = data.rows[0]

    def value(text, r=row):
        return evaluate(compile_formula(text, data.fields), r)

    assert value("1 + 2 * 3 - -4") == 11 and value("(1 + 2) * 3") == 9 and value("10 % 4") == 2
    assert value("Units * Price") == 15 and value("[Units] / 0") is None
    assert value('IF(Units >= 10 AND Region = "North", "big", "small")') == "big"
    assert value('CASE WHEN Units > 50 THEN "a" WHEN NOT Units > 50 THEN "b" END') == "b"
    assert value('CONCAT(UPPER(Region), "-", YEAR(Day))') == "NORTH-2026"
    assert value('COALESCE(Region, "none")', data.rows[4]) == "none"
    assert result_type(compile_formula("SUM(Units)", data.fields)) == "number"


@pytest.mark.parametrize("bad", [
    "", "Units +", "Nope * 2", "SUM(Units) + Price", "SUM(AVG(Units))", "__import__('os')", "IF(1,2)",
    "(" * 60 + "1" + ")" * 60, "EVAL(1)", "Units Units", "1" * 1001])
def test_bad_formulas_are_refused(bad):
    with pytest.raises(AnalyticsError):
        compile_formula(bad, dataset().fields)


def test_formula_cycles_and_growth_are_refused():
    with pytest.raises(AnalyticsError, match="itself"):
        compile_formula("[A]", [formula_field("A", "[B] + 1"), formula_field("B", "[A] + 1")])
    grow = [formula_field("F0", "1 + 1")] + [formula_field(f"F{i}", " + ".join([f"[F{i - 1}]"] * 8)) for i in range(1, 9)]
    with pytest.raises(AnalyticsError, match="too large"):
        compile_formula("[F8]", grow)


# --------------------------------------------------------------------------- #
# Engine
# --------------------------------------------------------------------------- #
def test_grouping_totals_and_ratio_formulas():
    data = dataset(extra=[formula_field("Revenue", "Units * Price"), formula_field("Avg", "SUM(Units * Price) / SUM(Units)")])
    out = run_query(data, {"dimensions": [{"field": "region"}],
                           "metrics": [{"field": "units", "agg": "sum"}, {"field": "avg"}, {"field": "*"},
                                       {"field": "revenue", "agg": "sum"}]})
    north, south, empty = out["rows"]
    assert (north["d0"], north["m0"], north["m2"], north["m3"]) == ("North", 12, 2, 39)
    assert north["m1"] == pytest.approx(39 / 12) and south["m3"] == 47.5
    assert empty["d0"] is None  # empty last, even when sorted by value
    assert out["totals"]["m0"] == 22 and out["totals"]["m1"] == pytest.approx(88.5 / 22)  # not an average of averages


def test_dates_gaps_and_comparison():
    data = dataset()
    by_day = {"dimensions": [{"field": "day", "grain": "day"}], "metrics": [{"field": "units"}], "fill_gaps": True}
    january = {**by_day, "date_field": "day", "date_range": {"preset": "custom", "start": "2026-01-01", "end": "2026-01-31"}}
    assert [(r["d0"], r["m0"]) for r in run_query(data, january)["rows"]] == [
        ("2026-01-01", 15), ("2026-01-02", None), ("2026-01-03", 2)]
    monthly = run_query(data, {**by_day, "dimensions": [{"field": "day", "grain": "month"}]})
    assert [(r["d0"], r["m0"]) for r in monthly["rows"]] == [("2026-01-01", 17), ("2026-02-01", 5)]
    out = run_query(data, {"metrics": [{"field": "units"}], "compare": True, "date_field": "day",
                           "date_range": {"preset": "custom", "start": "2026-02-01", "end": "2026-02-28"}})
    assert out["totals"]["m0"] == 5 and out["previous"]["totals"]["m0"] is None
    assert out["previous"]["date_range"] == ["2026-01-04", "2026-01-31"]
    today = date(2026, 3, 31)
    assert resolve_range({"preset": "last_month"}, today) == (date(2026, 2, 1), date(2026, 2, 28))
    assert resolve_range({"preset": "last_12_months"}, today) == (date(2025, 4, 1), today)
    assert resolve_range({"preset": "last_7"}, today) == (date(2026, 3, 25), today)
    assert previous_range((date(2026, 3, 25), today)) == (date(2026, 3, 18), date(2026, 3, 24))
    assert truncate("2026-05-17", "week") == "2026-05-11" and truncate("2026-05-17", "quarter") == "2026-04-01"


@pytest.mark.parametrize("f,count", [
    ({"field": "region", "op": "eq", "value": "North"}, 2), ({"field": "region", "op": "neq", "value": "North"}, 3),
    ({"field": "region", "op": "in", "value": ["South", None]}, 3), ({"field": "region", "op": "is_null"}, 1),
    ({"field": "product", "op": "contains", "value": "OO"}, 2), ({"field": "units", "op": "between", "value": [2, 5]}, 3),
    ({"field": "units", "op": "gt", "value": "4"}, 2), ({"field": "day", "op": "lte", "value": "2026-01-03"}, 3)])
def test_filters(f, count):
    assert run_query(dataset(), {"metrics": [{"field": "*"}], "filters": [f]})["totals"]["m0"] == count


def test_small_series_become_other_and_still_add_up():
    body = "g,s,v\n" + "\n".join(f"{g},s{i},{i}" for g in "ab" for i in range(1, 11))
    out = run_query(dataset(body.encode()), {"dimensions": [{"field": "g"}, {"field": "s"}], "metrics": [{"field": "v"}], "series_limit": 7})
    assert out["series"] == ["s10", "s9", "s8", "s7", "s6", "s5", "s4", "Other"]
    assert sum(r["m0"] for r in out["rows"]) == 110 and [r["m0"] for r in out["rows"] if r["d1"] == "Other"] == [6, 6]


def test_percent_and_running_total():
    out = run_query(dataset(), {"dimensions": [{"field": "product"}], "metrics": [
        {"field": "units", "calc": "percent"}, {"field": "units", "calc": "running"}]})
    assert [r["m0"] for r in out["rows"]] == [pytest.approx(16 / 22), pytest.approx(6 / 22)]
    assert [r["m1"] for r in out["rows"]] == [16, 22]


# --------------------------------------------------------------------------- #
# Connectors
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("url", [
    "http://127.0.0.1/x", "http://localhost:8000/", "http://169.254.169.254/latest", "http://[::1]/", "http://10.0.0.5/a",
    "file:///etc/passwd", "ftp://example.com/a"])
def test_connectors_cannot_reach_the_servers_network(url):
    with pytest.raises(AnalyticsError):
        base.safe_get(url)


def test_web_redirects_are_checked_and_keys_stay_home(monkeypatch):
    real = base.public_ip
    monkeypatch.setattr(base, "public_ip", lambda host, port: "93.184.216.34" if host.endswith("example.com") else real(host, port))
    seen = []

    def answer(request):
        seen.append((request.headers["host"], request.headers.get("x-key")))
        target = {"/in": "http://127.0.0.1/secret", "/out": "https://other.example.com/data"}.get(request.url.path)
        return httpx.Response(302, headers={"location": target}) if target else httpx.Response(200, text="a\n1")

    transport = httpx.MockTransport(answer)
    with pytest.raises(AnalyticsError, match="not reachable"):
        base.safe_get("https://example.com/in", transport=transport)
    seen.clear()
    assert base.safe_get("https://example.com/out", {"X-Key": "s3cret"}, transport)[0] == b"a\n1"
    assert seen == [("example.com", "s3cret"), ("other.example.com", None)]


def test_mysql_only_reads():
    assert build_sql("shop.orders;") == "SELECT * FROM `shop`.`orders`"
    assert build_sql("SELECT 1") == "SELECT 1"
    for bad in ("DELETE FROM x", "drop table x", "SELECT 1 INTO OUTFILE '/tmp/x'", "select load_file('/etc/passwd')"):
        with pytest.raises(AnalyticsError):
            build_sql(bad)


def test_google_connectors(monkeypatch):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    pem = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    key = json.dumps({"client_email": "a@b.iam", "private_key": pem, "token_uri": "http://127.0.0.1/steal"})
    asked = []

    def answer(request):
        asked.append(str(request.url))
        if "oauth2" in str(request.url):
            return httpx.Response(200, json={"access_token": "t"})
        if "searchAnalytics" in str(request.url):
            return httpx.Response(200, json={"rows": [
                {"keys": ["2026-01-01", "pens"], "clicks": 10, "impressions": 100, "position": 2},
                {"keys": ["2026-01-01", "books"], "clicks": 0, "impressions": 300, "position": 10}]})
        if "999" in str(request.url):
            return httpx.Response(403, json={"error": {"message": "no access"}})
        return httpx.Response(200, json={"rowCount": 1, "rows": [{
            "dimensionValues": [{"value": "20260101"}, {"value": "Organic"}, {"value": "mobile"}],
            "metricValues": [{"value": "7"}, {"value": "5"}, {"value": "20"}, {"value": "1"}]}]})

    monkeypatch.setattr(google_api, "_client", lambda: httpx.Client(transport=httpx.MockTransport(answer)))
    ctx = base.Context(db=None, user_id="u")
    gsc = base.REGISTRY["search_console"]
    table = gsc.fetch(gsc.clean({"site": "sc-domain:x.com", "key": key}, ctx), ctx)
    fields = build_fields(table)
    data = sources._dataset(fields, table.columns, table.rows)
    totals = run_query(data, {"metrics": [{"field": f["id"]} for f in fields if f.get("formula")]})["totals"]
    assert totals == {"m0": 10 / 400, "m1": (2 * 100 + 10 * 300) / 400}  # weighted, as in Search Console itself
    ga = base.REGISTRY["ga4"]
    assert ga.fetch(ga.clean({"property_id": "123", "key": key}, ctx), ctx).rows == [["2026-01-01", "Organic", "mobile", 7, 5, 20, 1]]
    with pytest.raises(AnalyticsError, match="no access"):
        ga.fetch(ga.clean({"property_id": "999", "key": key}, ctx), ctx)
    assert all("127.0.0.1" not in url for url in asked)


# --------------------------------------------------------------------------- #
# API
# --------------------------------------------------------------------------- #
def upload(client, headers, body=SALES, filename="sales.csv", **params):
    r = client.post("/api/insights/sources/upload", params={"filename": filename, **params}, content=body, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["source"]


def widget(source, type_="bar", **extra):
    return {"id": extra.pop("id", "w1"), "type": type_, "x": 0, "y": 0, "w": 6, "h": 6, "source_id": source["id"],
            "dimensions": [{"field": "region"}], "metrics": [{"field": "units", "agg": "sum"}], **extra}


def ask(client, headers, w, page=(), **state):
    return client.post("/api/insights/query", json={"widget": w, "page": list(page), "state": state}, headers=headers)


@pytest.fixture
def me(client):
    return _register_and_headers(client, "Ann", "ann@example.com")


def test_sources_fields_refresh_and_ownership(client, fake_db, me):
    user, headers = me
    _, stranger = _register_and_headers(client, "Bob", "bob@example.com")
    source = upload(client, headers)
    assert [f["type"] for f in source["fields"]] == ["date", "text", "text", "number", "number"]
    url = f"/api/insights/sources/{source['id']}"
    assert client.get(url, headers=stranger).status_code == 404
    assert ask(client, stranger, widget(source)).status_code == 404
    assert client.get("/api/insights/sources").status_code in (401, 403)

    fields = source["fields"]
    fields[3]["name"] = "Quantity"
    fields.append({"id": "revenue", "name": "Revenue", "formula": "Quantity * Price", "agg": "sum"})
    assert client.put(f"{url}/fields", json={"fields": fields}, headers=headers).status_code == 200
    total = ask(client, headers, widget(source, "scorecard", metrics=[{"field": "revenue", "agg": "sum"}])).json()["totals"]["m0"]
    assert total == 88.5
    assert client.put(f"{url}/fields", json={"fields": fields[1:]}, headers=headers).status_code == 400
    assert "no field" in client.post(f"{url}/formula", json={"formula": "Nope"}, headers=headers).json()["detail"]
    assert client.post(f"{url}/formula", json={"formula": "SUM(Revenue)"}, headers=headers).json()["example"] == [88.5]

    # A new file keeps names and formulas, and the old rows are removed
    replaced = upload(client, headers, b"Day,Region,Product,Units,Price\n2026-03-01,East,Pen,3,2\n", replace=source["id"])
    assert replaced["id"] == source["id"] and replaced["fields"][3]["name"] == "Quantity"
    assert ask(client, headers, widget(source, "scorecard", metrics=[{"field": "revenue", "agg": "sum"}])).json()["totals"]["m0"] == 6
    assert len({c["version"] for c in fake_db.insight_chunks.find({})}) == 1
    assert client.delete(url, headers=headers).status_code == 200
    assert fake_db.insight_chunks.count_documents({}) == 0


def test_secrets_are_encrypted_and_never_returned(client, fake_db, me, monkeypatch):
    _, headers = me
    sent = []
    monkeypatch.setattr("app.analytics.connectors.files.safe_get", lambda url, h=None: (sent.append((url, h)), (b"a\n1", "text/csv"))[1])
    config = {"url": "https://example.com/a.csv", "header_name": "X-Key", "header_value": "top-secret"}
    r = client.post("/api/insights/sources", json={"connector": "web", "config": config, "name": "API"}, headers=headers)
    assert r.status_code == 200 and "top-secret" not in r.text and r.json()["source"]["saved_secrets"] == ["header_value"]
    assert "top-secret" not in str(fake_db.insight_sources.find_one({}))
    url = f"/api/insights/sources/{r.json()['source']['id']}"
    client.post(f"{url}/refresh", headers=headers)
    assert sent[-1][1] == {"X-Key": "top-secret"}
    client.patch(url, json={"config": {**config, "url": "https://example.com/b.csv", "header_value": ""}}, headers=headers)
    assert sent[-1] == ("https://example.com/b.csv", {"X-Key": "top-secret"})
    client.patch(url, json={"config": {**config, "url": "https://evil.com/b.csv", "header_value": ""}}, headers=headers)
    assert sent[-1] == ("https://evil.com/b.csv", {"X-Key": ""})  # a saved key does not follow to another site


def test_controls_cross_filters_and_exports(client, me):
    _, headers = me
    source = upload(client, headers)
    bar = widget(source, cross_filter=True)
    card = widget(source, "scorecard", id="w2", date_field="day")
    pick = {**widget(source, "ctl_select", id="c1"), "control_field": "product", "dimensions": [], "metrics": []}
    dates = {"id": "c2", "type": "ctl_date", "x": 0, "y": 0, "w": 3, "h": 2, "date_range": {"preset": "all"}}
    page = [bar, card, pick, dates]
    assert ask(client, headers, pick, page).json()["options"] == [{"value": "Pen", "count": 3}, {"value": "Book", "count": 2}]

    def total(**state):
        return ask(client, headers, card, page, **state).json()["totals"]["m0"]

    assert total() == 22 and total(controls={"c1": ["Book"]}) == 6
    assert total(cross={"widget_id": "w1", "value": "North"}) == 12
    assert total(controls={"c2": {"preset": "custom", "start": "2026-02-01", "end": "2026-02-28"}}) == 5
    both = total(controls={"c1": ["Pen"]}, cross={"widget_id": "w1", "value": None})
    assert both == 1

    body = {"widget": bar, "page": page, "state": {}}
    text = client.post("/api/insights/export/csv", json=body, headers=headers).content.decode("utf-8-sig")
    assert text.splitlines() == ["Region,Units", "North,12", "South,9", ",1"]
    book = load_workbook(io.BytesIO(client.post("/api/insights/export/xlsx", json=body, headers=headers).content))
    assert [c.value for c in book.active[2]] == ["North", 12]
    evil = upload(client, headers, b'region,units\n"=HYPERLINK(""http://x"")",1\n', "e.csv")
    text = client.post("/api/insights/export/csv", json={"widget": widget(evil), "page": []}, headers=headers).text
    assert "'=HYPERLINK" in text


def test_every_chart_type_answers(client, me):
    _, headers = me
    source = upload(client, headers)
    two = [{"field": "units", "agg": "sum"}, {"field": "price", "agg": "avg"}]
    for type_, extra in {"scorecard": {}, "gauge": {"target": 50}, "line": {"dimensions": [{"field": "day", "grain": "day"}]},
                         "area": {"dimensions": [{"field": "day", "grain": "month"}], "breakdown": {"field": "region"}},
                         "column": {"breakdown": {"field": "product"}}, "bar": {}, "donut": {}, "treemap": {},
                         "scatter": {"metrics": two}, "table": {"metrics": two}, "pivot": {"breakdown": {"field": "product"}}}.items():
        r = ask(client, headers, widget(source, type_, **extra))
        assert r.status_code == 200 and r.json()["totals"]["m0"] == 22, (type_, r.text)
    donut = ask(client, headers, widget(source, "donut", limit=1)).json()["rows"]
    assert [r["m0"] for r in donut] == [12, 10]  # the rest is kept, so the ring adds up
    assert ask(client, headers, widget(source, "pivot")).status_code == 400
    assert ask(client, headers, widget(source, metrics=[{"field": "gone"}])).status_code == 400


def test_blend(client, me):
    _, headers = me
    sales = upload(client, headers)
    goals = upload(client, headers, b"Area,Goal\nnorth,100\nEast,50\n", "goals.csv")

    def make(join):
        r = client.post("/api/insights/sources", headers=headers, json={"connector": "blend", "name": join, "config": {"join": join, "tables": [
            {"source_id": sales["id"], "keys": [{"field": "region"}], "metrics": [{"field": "units", "agg": "sum"}]},
            {"source_id": goals["id"], "keys": [{"field": "area"}], "metrics": [{"field": "goal", "agg": "sum"}]}]}})
        assert r.status_code == 200, r.text
        rows = client.get(f"/api/insights/sources/{r.json()['source']['id']}", headers=headers).json()["preview"]["rows"]
        return sorted(rows, key=str)

    # North has two sales rows, but its goal of 100 is counted once
    assert make("left") == sorted([["North", 12, 100], ["South", 9, None], [None, 1, None]], key=str)
    assert make("inner") == [["North", 12, 100]]
    assert ["East", None, 50] in make("full") and len(make("full")) == 4
    r = client.delete(f"/api/insights/sources/{goals['id']}", headers=headers)
    assert r.status_code == 400 and "Still used by" in r.json()["detail"]


def seed_audits(fake_db, user_id):
    site = ObjectId()
    fake_db.websites.insert_one({"_id": site, "user_id": user_id, "name": "Shop", "url": "https://shop.example"})
    for days, score in ((10, 60), (1, 80)):
        when = datetime.now(timezone.utc) - timedelta(days=days)
        report = fake_db.reports.insert_one({
            "user_id": user_id, "website_id": str(site), "score": score, "grade": "B", "seo_errors": 3, "total_pages_crawled": 2,
            "category_scores": {"on_page": score}, "created_at": when, "issues": [
                {"title": "Missing H1", "severity": "High", "category": "On-Page SEO", "affected_pages_count": 2, "total_occurrences": 2}]})
        for n in (1, 2):
            fake_db.report_pages.insert_one({"user_id": user_id, "website_id": str(site), "report_id": str(report.inserted_id),
                                             "url": f"https://shop.example/{n}", "score": score, "load_time_ms": 100 * n, "word_count": 50,
                                             "issue_count": n, "status_code": 200, "missing_alt_count": 0})


def test_templates_use_real_audits(client, fake_db, me):
    user, headers = me
    seed_audits(fake_db, user["user"]["id"])
    seed_audits(fake_db, "someone-else")
    for template in ("seo_overview", "page_health", "issue_tracker"):
        r = client.post("/api/insights/dashboards", json={"template": template}, headers=headers)
        assert r.status_code == 200, r.text
        page = r.json()["dashboard"]["pages"][0]["widgets"]
        answers = {w["title"]: ask(client, headers, w, page) for w in page}
        assert all(a.status_code == 200 for a in answers.values()), {t: a.text for t, a in answers.items() if a.status_code != 200}
        if template == "seo_overview":
            assert answers["Average score"].json()["totals"]["m0"] == 70  # only the owner's two audits
            assert [x["value"] for x in answers["Website"].json()["options"]] == ["Shop"]
        if template == "page_health":
            assert answers["Pages"].json()["totals"]["m0"] == 2  # the latest audit only
    assert fake_db.insight_sources.count_documents({}) == 3
    client.post("/api/insights/dashboards", json={"template": "seo_overview"}, headers=headers)
    assert fake_db.insight_sources.count_documents({}) == 3  # sources are reused


def test_templates_work_before_the_first_audit(client, me):
    for template in ("seo_overview", "page_health", "issue_tracker"):
        r = client.post("/api/insights/dashboards", json={"template": template}, headers=me[1])
        page = r.json()["dashboard"]["pages"][0]["widgets"]
        assert all(ask(client, me[1], w, page).status_code == 200 for w in page)


def saved_dashboard(client, headers, widgets):
    r = client.post("/api/insights/dashboards", json={"name": "Sales", "pages": [{"id": "p1", "name": "One", "widgets": widgets}]}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["dashboard"]


def test_dashboard_save_conflict_copy_and_limits(client, me):
    _, headers = me
    source = upload(client, headers)
    d = saved_dashboard(client, headers, [widget(source)])
    url = f"/api/insights/dashboards/{d['id']}"
    body = {"name": "Renamed", "pages": d["pages"], "revision": 1}
    assert client.put(url, json=body, headers=headers).json()["dashboard"]["revision"] == 2
    assert client.put(url, json=body, headers=headers).status_code == 409  # an older tab cannot overwrite it
    assert client.post(f"{url}/duplicate", headers=headers).json()["dashboard"]["name"] == "Renamed (copy)"
    d["pages"][0]["widgets"].append(widget(source, "image", id="i", url="javascript:alert(1)"))
    assert client.put(url, json={**body, "revision": 2}, headers=headers).status_code == 422
    assert client.delete(url, headers=headers).status_code == 200 and client.get(url, headers=headers).status_code == 404


def test_shared_link_shows_only_what_is_on_the_page(client, fake_db, me):
    user, headers = me
    source = upload(client, headers)
    secret = {"field": "product", "op": "eq", "value": "Pen"}
    d = saved_dashboard(client, headers, [widget(source, filters=[secret]), widget(source, "scorecard", id="w2")])
    url = f"/api/insights/dashboards/{d['id']}/share"
    token = client.post(url, json={"days": 7}, headers=headers).json()["share"]["token"]
    opened = client.get(f"/api/insights/shared/{token}")
    assert opened.status_code == 200 and opened.headers["cache-control"] == "no-store"
    assert "filters" not in opened.text and source["id"] not in opened.text and "ann@example.com" not in opened.text

    def query(**extra):
        return client.post(f"/api/insights/shared/{token}/query", json={"page_id": "p1", "widget_id": "w1", **extra})

    assert query().json()["totals"]["m0"] == 16  # the owner's filter holds
    # A visitor cannot send a chart or a field of their own: unknown parts are ignored
    sneaky = query(widget=widget(source, dimensions=[{"field": "price"}]),
                   state={"controls": {"w2": ["x"]}, "cross": {"widget_id": "w2", "field": "price", "value": 1}})
    assert sneaky.json() == query().json()
    assert query(widget_id="nope").status_code == 404
    assert client.post(f"/api/insights/shared/{token}/export/csv", json={"page_id": "p1", "widget_id": "w1"}).status_code == 200

    fake_db.insight_dashboards.update_one({}, {"$set": {"share.expires_at": datetime.now(timezone.utc) - timedelta(days=1)}})
    assert query().status_code == 404
    again = client.post(url, json={"days": None}, headers=headers).json()["share"]["token"]
    assert again != token and client.get(f"/api/insights/shared/{again}").status_code == 200
    fake_db.users.update_one({"_id": ObjectId(user["user"]["id"])}, {"$set": {"status": "suspended"}})
    assert client.get(f"/api/insights/shared/{again}").status_code == 404
    fake_db.users.update_one({"_id": ObjectId(user["user"]["id"])}, {"$set": {"status": "active"}})
    client.delete(url, headers=headers)
    assert client.get(f"/api/insights/shared/{again}").status_code == 404
    assert client.get("/api/insights/shared/" + "a" * 43).status_code == 404


def test_old_web_source_refreshes_in_the_background(client, fake_db, me, monkeypatch):
    _, headers = me
    monkeypatch.setattr("app.analytics.connectors.files.safe_get", lambda *a, **k: (b"region,units\nNorth,1", "text/csv"))
    source = client.post("/api/insights/sources", headers=headers, json={
        "connector": "web", "config": {"url": "https://example.com/a.csv"}, "refresh_hours": 1}).json()["source"]
    monkeypatch.setattr("app.analytics.connectors.files.safe_get", lambda *a, **k: (b"region,units\nNorth,9", "text/csv"))
    fake_db.insight_sources.update_one({}, {"$set": {"checked_at": datetime.now(timezone.utc) - timedelta(hours=2)}})
    sources.forget()

    class Now:  # run the thread's work at once
        def __init__(self, target, **_):
            self.start = target

    monkeypatch.setattr(sources.threading, "Thread", Now)
    sources.refresh_due(fake_db)
    assert ask(client, headers, widget(source)).json()["totals"]["m0"] == 9

    def fail(*a, **k):
        raise AnalyticsError("gone")

    monkeypatch.setattr("app.analytics.connectors.files.safe_get", fail)
    assert client.post(f"/api/insights/sources/{source['id']}/refresh", headers=headers).status_code == 400
    assert ask(client, headers, widget(source)).json()["totals"]["m0"] == 9  # the last good data stays
    assert client.get(f"/api/insights/sources/{source['id']}", headers=headers).json()["source"]["last_error"] == "gone"


# --------------------------------------------------------------------------- #
# Schedules
# --------------------------------------------------------------------------- #
def test_next_run():
    at = lambda *a: datetime(*a, tzinfo=timezone.utc)  # noqa: E731
    india = {"hour": 9, "offset": 330, "weekday": 0, "day": 31}
    assert scheduler.next_run({**india, "frequency": "daily"}, at(2026, 1, 1, 3, 30)) == at(2026, 1, 2, 3, 30)
    assert scheduler.next_run({**india, "frequency": "daily"}, at(2026, 1, 1, 3, 29)) == at(2026, 1, 1, 3, 30)
    assert scheduler.next_run({**india, "frequency": "weekly"}, at(2026, 1, 1, 0)) == at(2026, 1, 5, 3, 30)
    assert scheduler.next_run({**india, "frequency": "monthly"}, at(2026, 1, 31, 4)) == at(2026, 2, 28, 3, 30)
    assert scheduler.next_run({**india, "frequency": "monthly"}, at(2025, 12, 31, 4)) == at(2026, 1, 31, 3, 30)


def test_scheduled_email(client, fake_db, me, monkeypatch):
    _, headers = me
    source = upload(client, headers, b"region,units\n<b>North</b>,12\n")
    d = saved_dashboard(client, headers, [widget(source, title="Units by region")])
    url = f"/api/insights/dashboards/{d['id']}/schedule"
    plan = {"frequency": "daily", "hour": 8, "recipients": ["boss@example.com", "BOSS@example.com", "x@example.com"]}
    monkeypatch.setattr("app.routers.insights_routes.smtp_configured", lambda: False)
    assert client.put(url, json=plan, headers=headers).status_code == 503
    monkeypatch.setattr("app.routers.insights_routes.smtp_configured", lambda: True)
    monkeypatch.setattr(scheduler, "smtp_configured", lambda: True)
    mails = []
    monkeypatch.setattr(scheduler, "send_email", lambda to, subject, text, html, attachments: mails.append((to, subject, html, attachments)))
    assert client.put(url, json=plan, headers=headers).json()["schedule"]["recipients"] == ["boss@example.com", "x@example.com"]
    assert scheduler.run_due(fake_db) == 0
    later = datetime.now(timezone.utc) + timedelta(days=2)
    assert scheduler.run_due(fake_db, later) == 1 and scheduler.run_due(fake_db, later) == 0  # once, not twice
    assert [m[0] for m in mails] == ["boss@example.com", "x@example.com"] and mails[0][1] == "Sales report"
    assert "&lt;b&gt;North" in mails[0][2] and "<b>North" not in mails[0][2]
    name, content = mails[0][3][0]
    assert name == "report.xlsx" and load_workbook(io.BytesIO(content)).active["B2"].value == 12
    client.delete(f"/api/insights/dashboards/{d['id']}", headers=headers)
    assert fake_db.insight_schedules.count_documents({}) == 0
