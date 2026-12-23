"""Fixes written for the website's own technology."""

import pytest

from app.auto_fixer.fix_generator import RULES, generate_fixes_from_issues
from app.auto_fixer.platform_guide import build_guide, guide_for_check, resolve_platform, to_jsx
from app.auto_fixer.platforms import PLATFORMS
from tests.test_saas_platform import _register_and_headers, client, fake_db  # noqa: F401 (fixtures)

SITE = "https://acme.example"
PAGES = [
    {"url": f"{SITE}/", "status_code": 200, "title": "Acme", "meta_description": "Short."},
    {"url": f"{SITE}/about.php", "status_code": 200, "title": "About our workshop and the people | Acme Windows and Doors of Chennai", "meta_description": ""},
]


def tech(*names):
    return {"technologies": [{"name": n, "version": "", "evidence": "x"} for n in names]}


def fix_for(title, **issue):
    raw = {"title": title, "severity": "High", "affected_pages": [f"{SITE}/about.php"], "page_url": f"{SITE}/about.php", **issue}
    return generate_fixes_from_issues([raw], SITE, PAGES)[0]


def guide(title, platform, plugin=None, **issue):
    stack = tech(*(PLATFORMS[platform]["tech"][:1] + ([plugin] if plugin else [])))
    return build_guide(fix_for(title, **issue), resolve_platform(stack, platform))


def test_platform_is_found_and_can_be_corrected():
    assert resolve_platform(tech("jQuery", "PHP", "WordPress", "Yoast SEO"))["id"] == "wordpress"
    assert resolve_platform(tech("WordPress", "Yoast SEO"))["plugin"] == "Yoast SEO"
    assert resolve_platform(tech("React", "Next.js"))["id"] == "nextjs"
    assert resolve_platform(tech("PHP", "Laravel"))["id"] == "laravel"
    assert resolve_platform(tech("PHP"))["id"] == "php"
    assert resolve_platform(None)["id"] == "" and resolve_platform(tech("Cloudflare"))["id"] == ""
    corrected = resolve_platform(tech("PHP"), "laravel")
    assert corrected["id"] == "laravel" and corrected["chosen"] and corrected["detected_id"] == "php"
    assert resolve_platform(tech("PHP"), "nonsense")["id"] == "php"


@pytest.mark.parametrize("key", [*PLATFORMS, ""])
def test_every_fix_works_on_every_platform(key):
    platform = resolve_platform(None, key)
    for words, _ in RULES:
        fix = fix_for(" ".join(words), current_value="404",
                      problematic_html='<a href="/x"><i class="i"></i></a><img src="/a-b-c.png"><h1>A</h1><h1>B</h1>',
                      affected_links=["http://acme.example/a.png"])
        result = build_guide(fix, platform)
        if fix["kind"] == "code":
            assert result["recommended"] and result[result["recommended"]], (key, words)
        for method in (result["source"], result["paste"]):
            if method:
                assert method["steps"] and "{path}" not in str(method) and "{name}" not in str(method)


def test_php_site_gets_its_own_file_and_plain_values():
    result = guide("Page title too long", "php")
    assert result["recommended"] == "source"
    assert result["source"]["files"][0]["file"] == "about.php"
    assert result["source"]["files"][0]["code"].startswith("<title>About our workshop")
    field = result["paste"]["fields"][0]
    assert field["label"] == "SEO title" and "<" not in field["value"]


def test_wordpress_uses_the_seo_plugin_that_is_installed():
    result = guide("Missing meta description", "wordpress", "Rank Math")
    assert result["recommended"] == "paste" and "Rank Math" in result["paste"]["steps"][0]
    assert "rank_math/frontend/description" in result["source"]["files"][0]["code"]
    # A second set of social tags next to the plugin's own would be a new issue
    assert guide("Missing Twitter Card", "wordpress", "Yoast SEO")["source"] is None
    assert "wp_head" in guide("Missing Twitter Card", "wordpress")["source"]["files"][0]["code"]


def test_framework_syntax():
    def code(title, key, **issue):
        return guide(title, key, **issue)["source"]["files"][0]["code"]

    assert "export const metadata = {" in code("Page title too long", "nextjs")
    assert "dangerouslySetInnerHTML" in code("Missing Organization", "nextjs")
    assert "useHead({" in code("Page title too long", "nuxt")
    assert "@section('title'" in code("Page title too long", "laravel")
    assert "@verbatim" in code("Missing Organization", "laravel")  # Blade has its own @context
    assert '"@@context"' in code("Missing Organization", "aspnet")
    assert "{% block title %}" in code("Page title too long", "django")
    gone = {"affected_pages": [f"{SITE}/old"], "page_url": f"{SITE}/old", "current_value": "404"}
    assert "Route::permanentRedirect('/old'" in code("HTTP status error", "laravel", **gone)
    assert "permanent: true" in code("HTTP status error", "nextjs", **gone)


def test_hosted_builders_have_no_source_files():
    result = guide("Missing meta description", "wix")
    assert result["source"] is None and result["paste"]["fields"][0]["label"] == "Meta description"
    assert "by itself" in guide("Missing XML Sitemap", "shopify")["paste"]["steps"][0]


def test_jsx():
    assert to_jsx('<img class="a" src="x.png" style="margin-top: 4px">') == '<img className="a" src="x.png" style={{ marginTop: "4px" }} />'


def test_module_checks_get_a_guide_only_for_real_values():
    platform = resolve_platform(tech("PHP"))
    schema = {"id": "org_schema", "status": "fail", "title": "t", "snippet": '<script type="application/ld+json">{"@type":"Organization"}</script>'}
    assert guide_for_check(schema, platform)["source"]["files"][0]["file"] == "index.php"
    llms = guide_for_check({"id": "llms_txt", "status": "fail", "snippet": "# Acme"}, platform)
    assert llms["source"]["files"][0]["file"].startswith("llms.txt")
    assert guide_for_check({**schema, "status": "pass"}, platform) is None
    assert guide_for_check({"id": "canonical", "status": "fail", "snippet": "<link>"}, platform) is None


def test_choice_is_saved_and_private(client):  # noqa: F811
    _, headers = _register_and_headers(client, "Stack User", "stack@example.com")
    site = client.post("/api/websites/", json={"name": "A", "url": "https://example.com"}, headers=headers).json()["website"]["id"]
    assert client.post("/api/crawler/start", json={"website_id": site, "async_mode": False}, headers=headers).status_code == 200
    assert client.put(f"/api/fixes/{site}/platform", json={"platform": "bad"}, headers=headers).status_code == 400
    assert client.put(f"/api/fixes/{site}/platform", json={"platform": "shopify"}, headers=headers).status_code == 200
    data = client.post("/api/fixes/generate", json={"website_id": site}, headers=headers).json()
    assert data["platform"]["id"] == "shopify" and all("guide" in f for f in data["fixes"])
    assert client.put(f"/api/fixes/{site}/platform", json={"platform": "wix"}).status_code in (401, 403)


def test_paste_lists_only_values_that_change():
    html = '<a href="https://www.facebook.com/acme"><i class="fab"></i></a>'
    fields = guide("Links have empty anchor text", "php", problematic_html=html, affected_links=["https://www.facebook.com/acme"])["paste"]["fields"]
    assert [(f["label"], f["value"]) for f in fields] == [("Link name (aria-label)", "Facebook")]
    steps_only = guide("Improper heading hierarchy", "php", current_value="H1 -> H3")
    assert steps_only["paste"] is None and steps_only["source"]["steps"]
