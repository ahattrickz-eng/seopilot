"""SEO analysis logic: scoring, language-aware word counts, Google pixel widths,
<html lang> checks, content issues and Google Business detection."""

import pytest

from app.seo_analyzer.content_analyzer import analyze_content
from app.seo_analyzer.offpage_analyzer import _detect_google_business_signals
from app.seo_analyzer.seo_scorer import (
    calculate_category_scores,
    calculate_page_score,
    get_seo_grade,
)
from app.seo_analyzer.text_metrics import (
    count_words,
    dominant_script,
    lang_matches_content,
    serp_pixel_width,
)

TAMIL = "தேடுபொறி உகப்பாக்கம் சேவைகள் உங்கள் வணிகத்தை வளர்க்க உதவுகின்றன " * 5
JAPANESE = "私たちはウェブサイトのSEOを改善します。検索エンジン最適化のサービスです。" * 3
CHINESE = "我们为企业提供专业的搜索引擎优化服务帮助网站获得更多流量" * 4
HINDI = "हम आपकी वेबसाइट के लिए खोज इंजन अनुकूलन सेवाएं प्रदान करते हैं " * 5
ENGLISH = "We help businesses grow their website traffic with practical SEO audits and fixes. " * 6


# ---------- Word counts (item 9) ----------

def test_word_count_english_and_spaced_scripts():
    assert count_words("Hello world, this is SEO Pilot.") == 6
    assert count_words("தேடுபொறி உகப்பாக்கம் சேவைகள்") == 3
    assert count_words("") == 0
    assert count_words(None) == 0
    assert count_words(" - | ... ") == 0  # punctuation only


def test_word_count_chinese_japanese_counts_characters():
    assert count_words("我们提供专业的搜索引擎优化服务") == 15
    # Before the fix this whole sentence counted as 1 word
    assert count_words(JAPANESE) > 50


def test_word_count_thai_is_estimated_not_one():
    thai = "บริการปรับแต่งเว็บไซต์สำหรับธุรกิจ"
    assert count_words(thai) >= 5


def test_mixed_language_text():
    assert count_words("SEO 服务 for 企业") == 2 + 4


# ---------- Pixel widths (item 10) ----------

def test_pixel_width_grows_with_text_and_wide_scripts():
    assert serp_pixel_width("") == 0
    assert serp_pixel_width("iiii") < serp_pixel_width("WWWW")  # narrow vs wide letters
    # 30 Chinese characters are as wide as ~60 English characters
    assert serp_pixel_width("优" * 30) == 600


def test_title_limits_use_pixels_not_characters():
    # 30 Chinese characters = 600px: within the limit
    zh_ok = analyze_content({"url": "u", "title": "优" * 30, "content": CHINESE, "html_lang": "zh"})
    assert not any(i["title"] == "Page title too long" for i in zh_ok)
    # 40 Chinese characters = 800px: too wide although only 40 characters
    zh_long = analyze_content({"url": "u", "title": "优" * 40, "content": CHINESE, "html_lang": "zh"})
    assert any(i["title"] == "Page title too long" for i in zh_long)
    # 64 narrow English characters fit even though they exceed a 60-character rule
    narrow = "illusion fill little bill till jill mill kill sill will hill it"
    en = analyze_content({"url": "u", "title": narrow, "content": ENGLISH, "html_lang": "en"})
    assert not any(i["title"] == "Page title too long" for i in en)


def test_thin_content_not_flagged_for_real_chinese_page():
    issues = analyze_content({"url": "u", "title": "搜索引擎优化服务", "content": CHINESE * 2, "html_lang": "zh"})
    assert not any(i["title"] in ("Low word count", "Empty page content") for i in issues)


# ---------- <html lang> checks (item 11) ----------

@pytest.mark.parametrize("lang, text, expected", [
    ("ta", TAMIL, "match"),
    ("en", TAMIL, "mismatch"),
    ("hi-IN", HINDI, "match"),
    ("en", HINDI, "mismatch"),
    ("ja", JAPANESE, "match"),
    ("zh", JAPANESE, "mismatch"),
    ("zh-CN", CHINESE, "match"),
    ("en", ENGLISH, "match"),
    ("fr", ENGLISH, "match"),        # Latin-script languages cannot be told apart
    ("ta", ENGLISH, "mismatch"),
    ("", TAMIL, "missing"),
    ("en", "short", "unknown"),      # too little text to decide
])
def test_lang_matches_content(lang, text, expected):
    assert lang_matches_content(lang, text)["status"] == expected


def test_lang_suggestion_and_script_detection():
    assert lang_matches_content("", TAMIL)["suggested_lang"] == "ta"
    script, share, _ = dominant_script(HINDI)
    assert script == "devanagari" and share > 0.9


def test_lang_issues_raised_by_content_analyzer():
    mismatch = analyze_content({"url": "u", "title": "SEO", "content": TAMIL, "html_lang": "en"})
    hit = [i for i in mismatch if i["title"] == "Page language does not match the lang attribute"]
    assert hit and 'lang="ta"' in hit[0]["suggested_fix"]

    missing = analyze_content({"url": "u", "title": "SEO", "content": ENGLISH, "html_lang": ""})
    assert any(i["title"] == "Missing lang attribute on <html>" for i in missing)

    ok = analyze_content({"url": "u", "title": "SEO", "content": TAMIL, "html_lang": "ta"})
    assert not any("lang" in i["title"].lower() for i in ok)


# ---------- Scoring ----------

def test_scores_and_grades():
    assert calculate_page_score([]) == 100
    assert calculate_page_score([{"severity": "Critical"}, {"severity": "Info"}]) == 82
    assert calculate_page_score([{"severity": "Critical"}] * 10) == 0  # never negative

    perfect = calculate_category_scores([])
    assert perfect["overall"] == 100 and perfect["technical"] == 100

    scores = calculate_category_scores([{"severity": "High", "category": "Technical SEO", "affected_count": 1}])
    assert scores["technical"] == 89 and scores["on_page"] == 100
    assert scores["overall"] < 100

    assert get_seo_grade(95) == "Excellent"
    assert get_seo_grade(80) == "Good"
    assert get_seo_grade(65) == "Average"
    assert get_seo_grade(45) == "Poor"
    assert get_seo_grade(10) == "Critical"


# ---------- Google Business detection ----------

def test_google_business_signals():
    pages = [
        {"url": "https://a.com/contact",
         "external_links": ["https://maps.app.goo.gl/abc", "https://facebook.com/a"],
         "html": '<iframe src="https://www.google.com/maps/embed?pb=1"></iframe><a href="tel:+91 98400 12345">Call</a>'},
        {"url": "https://a.com/", "external_links": [], "html": "<p>Home</p>"},
    ]
    found = _detect_google_business_signals(pages)
    assert found["has_gbp_link"] and found["has_maps_embed"]
    assert found["click_to_call_numbers"] == ["+91 98400 12345"]

    none = _detect_google_business_signals([{"url": "x", "external_links": [], "html": ""}])
    assert not none["has_gbp_link"] and not none["has_maps_embed"]


# ---------- Technology detection ----------

from app.seo_analyzer.tech_detector import detect_technologies  # noqa: E402

WP_PAGE = {
    "url": "https://shop.example/", "depth": 0,
    "html": (
        '<meta name="generator" content="WordPress 6.4.2">'
        "<!-- This site is optimized with the Yoast SEO plugin v21.7 - https://yoast.com/ -->"
        '<link rel="stylesheet" href="/wp-content/plugins/elementor/assets/css/frontend.min.css">'
        '<script src="/wp-includes/js/jquery/jquery.min.js?ver=3.7.1"></script>'
        '<script async src="https://www.googletagmanager.com/gtag/js?id=G-ABC123"></script>'
    ),
    "response_headers": {"server": "cloudflare", "cf-ray": "abc", "x-powered-by": "PHP/8.1.27"},
    "cookie_names": ["woocommerce_cart_hash"],
}


def _names(result):
    return {t["name"]: t for t in result["technologies"]}


def test_detects_wordpress_stack_with_versions():
    r = detect_technologies([WP_PAGE])
    t = _names(r)
    assert t["WordPress"]["version"] == "6.4.2"
    assert t["Yoast SEO"]["version"] == "21.7"
    assert t["PHP"]["version"] == "8.1.27"
    assert t["jQuery"]["version"] == "3.7.1"
    for name in ("WooCommerce", "Elementor", "Cloudflare", "Google Analytics 4"):
        assert name in t
    assert t["MySQL"]["confidence"] == 70  # implied, not seen
    assert r["primary_platform"] == "WordPress"
    assert r["autofix_level"] == "wordpress"


def test_detects_nextjs_on_vercel_needs_code_access():
    r = detect_technologies([{
        "url": "https://app.example", "html": '<div id="__next"></div><script src="/_next/static/chunks/main.js"></script>',
        "response_headers": {"x-vercel-id": "bom1::abc", "x-powered-by": "Next.js"},
    }])
    t = _names(r)
    assert {"Next.js", "React", "Vercel", "Node.js"} <= set(t)
    assert r["primary_platform"] == "Next.js"
    assert r["autofix_level"] == "code_access"


def test_detects_shopify_and_laravel():
    shop = detect_technologies([{"url": "s", "html": '<link href="https://cdn.shopify.com/s/files/x.css">', "cookie_names": ["_shopify_y"]}])
    assert shop["primary_platform"] == "Shopify" and shop["autofix_level"] == "shopify"
    lara = _names(detect_technologies([{"url": "l", "html": "<p>x</p>", "cookie_names": ["laravel_session", "XSRF-TOKEN"]}]))
    assert "Laravel" in lara and "PHP" in lara


def test_plain_site_detects_nothing_and_is_manual():
    r = detect_technologies([{"url": "p", "html": "<html><body><h1>Hello</h1></body></html>", "response_headers": {}}])
    assert r["total"] == 0
    assert r["primary_platform"] is None and r["autofix_level"] == "manual"
    assert detect_technologies([])["total"] == 0
