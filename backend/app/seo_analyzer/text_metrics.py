"""Language-aware text measurements used by the SEO analyzers.

- count_words():     word count that also works for Chinese, Japanese and Thai
                     (scripts that do not separate words with spaces).
- serp_pixel_width(): approximate rendered width of text in Google results,
                     which truncates titles/descriptions by pixels, not characters.
- dominant_script() / lang_matches_content(): compare <html lang> with the
                     script the page is actually written in.
"""

from __future__ import annotations

import re
import unicodedata

# ---------------------------------------------------------------------------
# Script ranges
# ---------------------------------------------------------------------------

# Characters that each count as one word (CJK ideographs & Japanese kana)
_CJK_RE = re.compile(
    "["
    "぀-ゟ"  # Hiragana
    "゠-ヿ"  # Katakana
    "ㇰ-ㇿ"  # Katakana phonetic extensions
    "㐀-䶿"  # CJK Extension A
    "一-鿿"  # CJK Unified Ideographs
    "豈-﫿"  # CJK Compatibility Ideographs
    "ｦ-ﾟ"  # Half-width Katakana
    "]"
)
# Scripts written without spaces between words (estimated by syllable length)
_NO_SPACE_RE = re.compile(
    "["
    "฀-๿"  # Thai
    "຀-໿"  # Lao
    "က-႟"  # Myanmar
    "ក-៿"  # Khmer
    "]+"
)
AVG_CHARS_PER_WORD_NO_SPACE = 5  # rough average for Thai/Lao/Khmer/Myanmar words


def count_words(text: str | None) -> int:
    """Word count for any language.

    Space-separated scripts (English, Tamil, Hindi, Arabic, Russian, Korean ...)
    are counted by whitespace. Each Chinese/Japanese character counts as one word
    (the convention used by word processors). Thai, Lao, Khmer and Myanmar runs are
    estimated at ~5 characters per word because they have no word separators.
    """
    if not text:
        return 0
    cjk_count = len(_CJK_RE.findall(text))
    no_space_chars = sum(len(m) for m in _NO_SPACE_RE.findall(text))
    no_space_words = -(-no_space_chars // AVG_CHARS_PER_WORD_NO_SPACE) if no_space_chars else 0

    # Remove counted scripts, then count the remaining space-separated tokens
    rest = _NO_SPACE_RE.sub(" ", _CJK_RE.sub(" ", text))
    spaced = sum(1 for tok in rest.split() if any(ch.isalnum() for ch in tok))
    return spaced + cjk_count + no_space_words


# ---------------------------------------------------------------------------
# Google SERP pixel width (Arial / Helvetica metrics, units per 1000 em)
# ---------------------------------------------------------------------------

_ARIAL_WIDTHS = {
    " ": 278, "!": 278, '"': 355, "#": 556, "$": 556, "%": 889, "&": 667, "'": 191,
    "(": 333, ")": 333, "*": 389, "+": 584, ",": 278, "-": 333, ".": 278, "/": 278,
    ":": 278, ";": 278, "<": 584, "=": 584, ">": 584, "?": 556, "@": 1015,
    "[": 278, "\\": 278, "]": 278, "^": 469, "_": 556, "`": 333, "{": 334, "|": 260,
    "}": 334, "~": 584,
    "A": 667, "B": 667, "C": 722, "D": 722, "E": 667, "F": 611, "G": 778, "H": 722,
    "I": 278, "J": 500, "K": 667, "L": 556, "M": 833, "N": 722, "O": 778, "P": 667,
    "Q": 778, "R": 722, "S": 667, "T": 611, "U": 722, "V": 667, "W": 944, "X": 667,
    "Y": 667, "Z": 611,
    "a": 556, "b": 556, "c": 500, "d": 556, "e": 556, "f": 278, "g": 556, "h": 556,
    "i": 222, "j": 222, "k": 500, "l": 222, "m": 833, "n": 556, "o": 556, "p": 556,
    "q": 556, "r": 333, "s": 500, "t": 278, "u": 556, "v": 500, "w": 722, "x": 500,
    "y": 500, "z": 500,
}
for _d in "0123456789":
    _ARIAL_WIDTHS[_d] = 556

GOOGLE_TITLE_FONT_PX = 20   # desktop result title
GOOGLE_DESC_FONT_PX = 14    # desktop result snippet


def _char_width_units(ch: str) -> int:
    if ch in _ARIAL_WIDTHS:
        return _ARIAL_WIDTHS[ch]
    if unicodedata.combining(ch):
        return 0  # combining marks (Tamil/Hindi vowel signs, accents) sit on the base letter
    if unicodedata.east_asian_width(ch) in ("W", "F"):
        return 1000  # full-width CJK, emoji
    if ch.isupper():
        return 690
    if ch.isspace():
        return 278
    return 560  # other letters (accented Latin, Cyrillic, Greek, Indic, Arabic, Thai ...)


def serp_pixel_width(text: str | None, font_px: int = GOOGLE_TITLE_FONT_PX) -> int:
    """Approximate rendered width in pixels of text in Google search results."""
    if not text:
        return 0
    units = sum(_char_width_units(ch) for ch in text)
    return round(units * font_px / 1000)


# ---------------------------------------------------------------------------
# Script detection & <html lang> matching
# ---------------------------------------------------------------------------

# Unicode-name prefix -> script label
_SCRIPT_PREFIXES = (
    ("CJK", "han"), ("HIRAGANA", "kana"), ("KATAKANA", "kana"), ("HANGUL", "hangul"),
    ("THAI", "thai"), ("LAO", "lao"), ("KHMER", "khmer"), ("MYANMAR", "myanmar"),
    ("CYRILLIC", "cyrillic"), ("GREEK", "greek"), ("ARABIC", "arabic"), ("HEBREW", "hebrew"),
    ("DEVANAGARI", "devanagari"), ("BENGALI", "bengali"), ("GURMUKHI", "gurmukhi"),
    ("GUJARATI", "gujarati"), ("ORIYA", "oriya"), ("TAMIL", "tamil"), ("TELUGU", "telugu"),
    ("KANNADA", "kannada"), ("MALAYALAM", "malayalam"), ("SINHALA", "sinhala"),
    ("GEORGIAN", "georgian"), ("ARMENIAN", "armenian"), ("ETHIOPIC", "ethiopic"),
    ("LATIN", "latin"),
)

# Language code -> scripts its text is normally written in
LANG_SCRIPTS = {
    "zh": {"han"}, "ja": {"han", "kana"}, "ko": {"hangul", "han"},
    "th": {"thai"}, "lo": {"lao"}, "km": {"khmer"}, "my": {"myanmar"},
    "ru": {"cyrillic"}, "uk": {"cyrillic"}, "bg": {"cyrillic"}, "be": {"cyrillic"},
    "mk": {"cyrillic"}, "kk": {"cyrillic"}, "ky": {"cyrillic"}, "mn": {"cyrillic"},
    "sr": {"cyrillic", "latin"}, "el": {"greek"},
    "ar": {"arabic"}, "fa": {"arabic"}, "ur": {"arabic"}, "ps": {"arabic"},
    "he": {"hebrew"}, "iw": {"hebrew"}, "yi": {"hebrew"},
    "hi": {"devanagari"}, "mr": {"devanagari"}, "ne": {"devanagari"}, "sa": {"devanagari"},
    "bn": {"bengali"}, "as": {"bengali"}, "pa": {"gurmukhi", "arabic"}, "gu": {"gujarati"},
    "or": {"oriya"}, "ta": {"tamil"}, "te": {"telugu"}, "kn": {"kannada"},
    "ml": {"malayalam"}, "si": {"sinhala"}, "ka": {"georgian"}, "hy": {"armenian"},
    "am": {"ethiopic"}, "ti": {"ethiopic"},
}

SCRIPT_NAMES = {
    "han": "Chinese/Japanese (Han)", "kana": "Japanese", "hangul": "Korean", "thai": "Thai",
    "lao": "Lao", "khmer": "Khmer", "myanmar": "Myanmar", "cyrillic": "Cyrillic",
    "greek": "Greek", "arabic": "Arabic", "hebrew": "Hebrew", "devanagari": "Devanagari (Hindi/Marathi)",
    "bengali": "Bengali", "gurmukhi": "Gurmukhi (Punjabi)", "gujarati": "Gujarati", "oriya": "Odia",
    "tamil": "Tamil", "telugu": "Telugu", "kannada": "Kannada", "malayalam": "Malayalam",
    "sinhala": "Sinhala", "georgian": "Georgian", "armenian": "Armenian", "ethiopic": "Ethiopic",
    "latin": "Latin",
}

# A likely language code to suggest for each script
SCRIPT_SUGGESTED_LANG = {
    "kana": "ja", "hangul": "ko", "thai": "th", "lao": "lo", "khmer": "km", "myanmar": "my",
    "cyrillic": "ru", "greek": "el", "arabic": "ar", "hebrew": "he", "devanagari": "hi",
    "bengali": "bn", "gurmukhi": "pa", "gujarati": "gu", "oriya": "or", "tamil": "ta",
    "telugu": "te", "kannada": "kn", "malayalam": "ml", "sinhala": "si", "georgian": "ka",
    "armenian": "hy", "ethiopic": "am", "han": "zh", "latin": "en",
}

MIN_LETTERS_FOR_DETECTION = 80
DOMINANT_SHARE = 0.6


def _script_of(ch: str) -> str | None:
    if not ch.isalpha():
        return None
    try:
        name = unicodedata.name(ch)
    except ValueError:
        return None
    for prefix, script in _SCRIPT_PREFIXES:
        if name.startswith(prefix):
            return script
    return None


def dominant_script(text: str | None, sample_chars: int = 20000) -> tuple[str | None, float, int]:
    """Return (script, share 0-1, letters_counted). Script is None when there is
    too little text to decide or no script reaches DOMINANT_SHARE."""
    counts: dict[str, int] = {}
    letters = 0
    for ch in (text or "")[:sample_chars]:
        s = _script_of(ch)
        if s:
            counts[s] = counts.get(s, 0) + 1
            letters += 1
    if letters < MIN_LETTERS_FOR_DETECTION:
        return None, 0.0, letters

    # Japanese mixes Han with kana: treat any meaningful kana share as Japanese
    if counts.get("kana", 0) >= 0.1 * (counts.get("kana", 0) + counts.get("han", 0)) and counts.get("kana"):
        counts["kana"] = counts.get("kana", 0) + counts.pop("han", 0)

    script, n = max(counts.items(), key=lambda kv: kv[1])
    share = n / letters
    if share < DOMINANT_SHARE:
        return None, share, letters
    return script, share, letters


def lang_matches_content(html_lang: str | None, text: str | None) -> dict:
    """Compare a page's <html lang> with the script its visible text is written in.

    Returns {"status": "match" | "mismatch" | "unknown" | "missing", ...}.
    Latin-script languages (en, fr, es, de ...) can only be confirmed as 'Latin';
    telling them apart would need a statistical language detector.
    """
    primary = (html_lang or "").strip().split("-")[0].split("_")[0].lower()
    script, share, letters = dominant_script(text)
    result = {
        "html_lang": html_lang or "",
        "detected_script": script,
        "detected_script_name": SCRIPT_NAMES.get(script, "") if script else "",
        "script_share": round(share, 2),
        "letters_checked": letters,
        "suggested_lang": SCRIPT_SUGGESTED_LANG.get(script, "") if script else "",
    }
    if not primary:
        result["status"] = "missing"
        return result
    if not script:
        result["status"] = "unknown"
        return result

    expected = LANG_SCRIPTS.get(primary, {"latin"})  # languages not listed are Latin-script
    result["status"] = "match" if script in expected else "mismatch"
    return result
