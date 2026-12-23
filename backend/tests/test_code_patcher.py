"""The customer pastes a page's code and gets it back with one fix in it."""

import time

import pytest

from app.auto_fixer.code_patcher import MAX_CODE, SHARED, patch_code
from app.auto_fixer.fix_generator import RULES
from tests.test_platform_guide import PAGES, SITE
from tests.test_saas_platform import _register_and_headers, client, fake_db  # noqa: F401 (fixtures)

ABOUT = f"{SITE}/about.php"
PAGE = """<?php $a = ["x" => 1]; if ($a > 1) { echo "<h1>no</h1>"; } ?>
<!DOCTYPE html>
<html class="js">
<head>
  <title>Acme</title>
  <!-- <meta name="description" content="old note"> -->
</head>
<body>
<header><a href="/gone.php"><i class="i"></i></a></header>
<main class="<?= $cls ?>"><p>Text with 'quotes" and 3 < 4</p>
<img src="/img/blue-door.png"><img src="<?php echo $p; ?>" alt="">
</main>
</body>
</html>
"""


def patch(title, code=PAGE, page=ABOUT, sizes=None, pages=None, **issue):
    raw = {"title": title, "severity": "High", "affected_pages": pages or [ABOUT], "page_url": ABOUT, **issue}
    return patch_code(raw, code, page, SITE, PAGES, {}, sizes)


def only_new_lines(result, before=PAGE):
    old = before.splitlines()
    return [line for line in result["code"].splitlines() if line not in old]


def test_missing_tag_goes_before_the_end_of_head_and_nothing_else_changes():
    result = patch("Missing meta description")
    assert len(only_new_lines(result)) == 1 and result["brackets"]
    lines = result["code"].splitlines()
    at = result["changes"][0]["line"] - 1
    assert lines[at].startswith('  <meta name="description"') and lines[at + 1] == "</head>"
    assert "\n".join(lines[:at] + lines[at + 1:]) + "\n" == PAGE


def test_fixing_twice_changes_nothing_more():
    for title in ("Missing canonical URL", "Missing Open Graph type", "Missing viewport", "Missing H1 heading",
                  "Links have empty anchor text", "Missing image alt text", "Missing Twitter Card metadata"):
        once = patch(title)
        assert once["changes"], title
        again = patch(title, code=once["code"])
        assert again["code"] == once["code"] and not again["changes"] and again["notes"], title


def test_title_is_replaced_but_never_when_php_fills_it():
    result = patch("Duplicate page titles")
    assert "<title>Acme</title>" in PAGE
    changed = patch("Page title too long", code=PAGE.replace("Acme</title>", PAGES[1]["title"] + "</title>"))
    title = changed["code"].split("<title>")[1].split("</title>")[0]
    assert len(title) <= 60 and changed["changes"][0]["line"] == 5
    dynamic = PAGE.replace("Acme</title>", "<?php echo $title; ?></title>")
    kept = patch("Page title too long", code=dynamic)
    assert kept["code"] == dynamic and "$title" in kept["notes"][0]
    assert result["notes"]  # already differs from the title the audit saw


def test_multiple_tags_keep_one():
    code = PAGE.replace("  <title>Acme</title>\n", "  <title>First</title>\n  <title>Second</title>\n")
    result = patch("Multiple title tags", code=code, problematic_html="<title>First</title><title>Second</title>")
    assert "First" in result["code"] and "Second" not in result["code"]


def test_shared_header_gets_one_value_per_page():
    header = PAGE.split("<main")[0]
    result = patch("Missing canonical URL", code=header, page=SHARED, pages=[f"{SITE}/", ABOUT])
    assert "'/about.php' => 'https://acme.example/about.php'" in result["code"] and "'/index.php'" in result["code"]
    assert "endif" in result["code"]
    plain = "<html><head><title>Acme</title></head>"
    refused = patch("Missing canonical URL", code=plain, page=SHARED, pages=[f"{SITE}/", ABOUT])
    assert refused["code"] == plain and "Every page needs its own" in refused["notes"][0]


def test_page_without_head_names_the_file_to_paste():
    code = "<?php include 'inc/header.php'; ?>\n<p>Hi</p>"
    result = patch("Missing meta description", code=code)
    assert result["code"] == code and "inc/header.php" in result["notes"][0]


def test_headings():
    code = "<h1>A</h1><h4>B</h4><h4>C <?php echo '</h4>'; ?></h4><h5>D</h5><h2>E</h2>"
    assert patch("Improper heading hierarchy", code=code)["code"] == \
        "<h1>A</h1><h2>B</h2><h2>C <?php echo '</h4>'; ?></h2><h3>D</h3><h2>E</h2>"
    assert patch("Multiple H1 headings", code='<h1>A</h1><h1 class="x">B</h1>')["code"] == '<h1>A</h1><h2 class="x">B</h2>'
    assert patch("Empty heading tags", code="<h2> &nbsp;</h2><h3><?= $x ?></h3><h4><img src='a'></h4>")["code"] == \
        "<h3><?= $x ?></h3><h4><img src='a'></h4>"


def test_images():
    assert 'src="/img/blue-door.png" alt="Blue door"' in patch("Missing image alt text")["code"]
    first = patch("Missing image dimensions")
    assert first["measure"] == [f"{SITE}/img/blue-door.png"] and "[Image width]" in first["brackets"]
    sized = patch("Missing image dimensions", sizes={f"{SITE}/img/blue-door.png": (640, 480)})
    assert 'blue-door.png" width="640" height="480"' in sized["code"]
    part = patch("Missing image dimensions", code='<img src="/a.png" width="320">', sizes={f"{SITE}/a.png": (640, 480)})
    assert part["code"] == '<img src="/a.png" width="320" height="240">'


def test_links_and_addresses():
    broken = patch("Broken internal links", affected_links=[f"{SITE}/gone.php"])
    assert 'href="[Correct address' in broken["code"]
    mixed = patch("Mixed HTTP content", code='<img src="http://a.example/x.png"><a href="http://a.example/x.png2">', affected_links=["http://a.example/x.png"])
    assert mixed["code"] == '<img src="https://a.example/x.png"><a href="http://a.example/x.png2">'
    found = patch("Large and unoptimized images", affected_links=[f"{SITE}/img/blue-door.png"])
    assert found["code"] == PAGE and found["found"][0]["line"] == 11


def test_jsx_keeps_its_components():
    code = 'export default function P() { return <><Link to="/x"/><a href="https://www.facebook.com/a" onClick={() => go(1)}><Icon /></a><img src={pic} /></>; }'
    assert 'onClick={() => go(1)} aria-label="Facebook">' in patch("Links have empty anchor text", code=code)["code"]
    assert '<img src={pic} alt="[What this image shows]" />' in patch("Missing image alt text", code=code)["code"]


def test_complete_files():
    assert "Sitemap:" in patch("Missing robots.txt", code="")["code"]
    opened = patch("robots.txt blocks the website", code="User-agent: *\nDisallow: /\n\nUser-agent: BadBot\nDisallow: /\n")["code"]
    assert opened.startswith("User-agent: *\nAllow: /\n\nUser-agent: BadBot\nDisallow: /") and "Sitemap:" in opened
    old = "# BEGIN WordPress\nRewriteEngine On\n# END WordPress\n"
    rules = patch("Caching header opportunity", code=old)
    assert rules["code"].endswith(old) and "mod_expires" in rules["code"] and not rules["brackets"]
    assert not patch("Caching header opportunity", code=rules["code"])["changes"]
    assert patch("Caching header opportunity", code=PAGE)["code"] == PAGE
    have = f'<urlset xmlns="x">\n  <url><loc>{SITE}/</loc></url>\n</urlset>'
    merged = patch("Missing XML sitemap", code=have)["code"]
    assert merged.count(f"<loc>{SITE}/</loc>") == 1 and "about.php" in merged


@pytest.mark.parametrize("code", ["x", "<", "<?php", "<a href='", "<!--", "{{", "<script>", PAGE, "<title>", "<h1><h1></h1>", "</head>", "<head></head>"])
def test_every_rule_survives_any_code(code):
    for words, _ in RULES:
        for page in (ABOUT, SHARED):
            result = patch(" ".join(words), code=code, page=page, current_value="404", affected_links=["http://acme.example/a.png"],
                           problematic_html='<a href="/x"><i></i></a><img src="/a.png"><h1>A</h1><h1>B</h1>')
            assert result["changes"] or result["notes"], words
            if not result["changes"]:
                assert result["code"] == code, words


@pytest.mark.parametrize("piece", ["<a ", '<a "', "<a '<", "<!--", "{{", "<?", "<a></a>", "<h1>", "<h6></h6><h1></h1>", "<img>", "<title>", "<picture><img src=x.png>", "<script"])
def test_huge_code_is_handled_quickly(piece):
    code = (piece * (MAX_CODE // len(piece) + 1))[:MAX_CODE]
    for title in ("Links have empty anchor text", "Improper heading hierarchy", "Missing image alt text", "WebP image"):
        started = time.perf_counter()
        patch(title, code=code)
        assert time.perf_counter() - started < 8, title


def test_endpoint(client, fake_db):  # noqa: F811
    _, headers = _register_and_headers(client, "Patch User", "patch@example.com")
    site = client.post("/api/websites/", json={"name": "Acme", "url": "https://example.com"}, headers=headers).json()["website"]["id"]
    assert client.post("/api/crawler/start", json={"website_id": site, "async_mode": False}, headers=headers).status_code == 200
    report = fake_db.reports.find_one({"website_id": site})
    fake_db.reports.update_one({"_id": report["_id"]}, {"$set": {"issues": [
        {"title": "Missing canonical URL", "severity": "High", "affected_pages": [ABOUT]}, {"title": "Missing robots.txt", "severity": "High"}]}})
    fixes = {f["issue_title"]: f for f in client.post("/api/fixes/generate", json={"website_id": site}, headers=headers).json()["fixes"]}
    canonical, robots = fixes["Missing canonical URL"], fixes["Missing robots.txt"]
    assert canonical["paste_target"] == {"file": "", "pages": [ABOUT]} and robots["paste_target"]["file"] == "robots.txt"

    address = f"/api/fixes/{canonical['id']}/patch"
    done = client.post(address, json={"code": PAGE, "page": ABOUT}, headers=headers)
    assert done.status_code == 200 and f'href="{ABOUT}"' in done.json()["code"]
    assert client.post(address, json={"code": " ", "page": ABOUT}, headers=headers).status_code == 400
    assert client.post(address, json={"code": PAGE, "page": "https://other.example/"}, headers=headers).status_code == 400
    assert client.post(address, json={"code": "x" * (MAX_CODE + 1)}, headers=headers).status_code == 422
    assert client.post(address, json={"code": PAGE}).status_code in (401, 403)
    _, other = _register_and_headers(client, "Other User", "other@example.com")
    assert client.post(address, json={"code": PAGE}, headers=other).status_code == 404
    assert client.post(f"/api/fixes/{robots['id']}/patch", json={}, headers=headers).status_code == 200
    assert "quotes" not in str(list(fake_db.fixes.find({})))  # the pasted code is not stored
