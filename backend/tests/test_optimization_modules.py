"""VSO, VEO, SMO and E-E-A-T modules, and the request limits that must allow every module."""

import pytest

from app.routers.admin_module_routes import AdminModuleAuditRequest
from app.routers.crawler_routes import CrawlRequest
from app.seo_analyzer import optimization_modules as om
from app.seo_analyzer.html_extractor import extract_html_data

NEW = ["vso", "veo", "smo", "eeat"]
SITE = "https://shop.example"

GOOD = """<html lang="en"><head><title>Acme Windows</title>
<meta name="description" content="Windows made in Chennai.">
<meta property="og:title" content="Acme"><meta property="og:description" content="Windows">
<meta property="og:image" content="https://shop.example/a.jpg"><meta name="twitter:card" content="summary_large_image">
<script type="application/ld+json">{"@context":"https://schema.org","@graph":[
{"@type":"LocalBusiness","name":"Acme","telephone":"+91 1","sameAs":["https://www.facebook.com/acme"]},
{"@type":"Person","name":"A Kumar"},{"@type":"FAQPage"},
{"@type":"VideoObject","name":"Demo","thumbnailUrl":"https://shop.example/t.jpg","uploadDate":"2026-01-01"}]}</script></head>
<body><h1>Acme</h1><h2>How much do windows cost?</h2><p>Most windows cost between 400 and 900 rupees per square foot.</p>
<p>We have 12 years of experience. We are ISO 9001 certified. Read our testimonials below.</p><p class="author">By A Kumar</p>
<iframe src="https://www.youtube.com/embed/abc" title="Demo" loading="lazy"></iframe>
<a href="/about">About</a><a href="/contact">Contact</a><a href="/privacy-policy">Privacy</a><a href="/terms">Terms</a>
<a href="tel:+911">Call</a><a href="https://www.facebook.com/acme">F</a><a href="https://www.instagram.com/acme">I</a>
<a href="https://www.youtube.com/@acme">Y</a><a href="https://wa.me/?text=hi">Share</a></body></html>"""
BARE = "<html><head><title>x</title></head><body><p>Hello.</p></body></html>"


def run(monkeypatch, html, selected=None):
    monkeypatch.setattr(om, "_fetch_text", lambda client, url: "")
    page = extract_html_data(f"{SITE}/", html, 200)
    page["ttfb_ms"] = 200
    return om.run_optimization_modules([page], {}, f"{SITE}/", selected)


def statuses(result, module):
    return {c["id"]: c["status"] for c in result["results"][module]["checks"]}


def test_every_module_has_a_runner_and_runs(monkeypatch):
    assert set(om.RUNNERS) == set(om.MODULE_IDS)
    assert len(om.MODULE_IDS) == len(set(om.MODULE_IDS)) == 14
    for html in (GOOD, BARE):
        result = run(monkeypatch, html)
        assert list(result["results"]) == om.MODULE_IDS
        assert not [m for m, r in result["results"].items() if any(c["id"] == "error" for c in r["checks"])]


@pytest.mark.parametrize("module", NEW)
def test_good_page_passes_new_modules(monkeypatch, module):
    found = statuses(run(monkeypatch, GOOD, [module]), module)
    assert not {k: v for k, v in found.items() if v in ("fail", "warn")}


def test_bare_page_is_reported(monkeypatch):
    result = run(monkeypatch, BARE, NEW)
    assert statuses(result, "vso")["voice_questions"] == "fail"
    assert statuses(result, "smo")["og_text"] == "fail"
    assert statuses(result, "eeat")["policies"] == "fail"
    assert result["results"]["veo"]["score"] is None  # no video: not scored


def test_share_links_are_not_counted_as_profiles(monkeypatch):
    html = BARE.replace("</body>", '<a href="https://www.facebook.com/sharer/sharer.php?u=x">s</a></body>')
    found = statuses(run(monkeypatch, html, ["smo"]), "smo")
    assert found["social_profiles"] == "fail"
    assert found["share_buttons"] == "pass"


def test_snippets_escape_page_text(monkeypatch):
    html = BARE.replace("<title>x</title>", "<title>5\" &lt;b&gt; pipe</title>")
    checks = run(monkeypatch, html, ["smo"])["results"]["smo"]["checks"]
    assert "5&quot; &lt;b&gt; pipe" in next(c for c in checks if c["id"] == "og_text")["snippet"]


def test_requests_accept_every_module():
    assert CrawlRequest(website_id="x", modules=om.MODULE_IDS).modules == om.MODULE_IDS
    assert AdminModuleAuditRequest(modules=om.MODULE_IDS).modules == om.MODULE_IDS
