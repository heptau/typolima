#!/usr/bin/env python3
"""
typolima – conservative typographic fixer for HTML/text
"""

import argparse
import difflib
import os
import re
import shutil
import sys
import tempfile
from importlib.metadata import version as get_package_version
from pathlib import Path
from typing import Dict, Any, List, Optional

try:
    from bs4 import BeautifulSoup, NavigableString
    from bs4.element import PreformattedString
    import yaml
except ImportError:
    print("Error: missing dependencies", file=sys.stderr)
    print("Run: pip install beautifulsoup4 lxml pyyaml 'soupsieve>=4.0.0'", file=sys.stderr)
    sys.exit(1)

from functools import lru_cache

try:
    from tqdm import tqdm
except ImportError:
    tqdm = None

LANG_CODE_MAP = {
    "cs": "cs", "cz": "cs",
    "sk": "sk",
    "en": "en", "en-us": "en-US", "en-gb": "en-GB",
    "fr": "fr",
    "de": "de",
    "it": "it",
    "es": "es",
    "pt": "pt", "pt-br": "pt-BR", "pt-pt": "pt-PT",
    "pl": "pl",
    "nl": "nl",
    "hu": "hu",
    "ro": "ro",
    "bg": "bg",
    "uk": "uk",
    "ru": "ru",
    "tr": "tr",
    "vi": "vi",
    "sv": "sv",
    "fi": "fi",
    "no": "no", "nb": "no",
    "da": "da",
    "hr": "hr",
    "sl": "sl",
    "et": "et",
    "ca": "ca",
    "el": "el",
    "id": "id",
    "tl": "tl",
    "sw": "sw",
    "eo": "eo",
}

SUPPORTED_LANGS = set(LANG_CODE_MAP.values())


def normalize_lang(raw: Any) -> Optional[str]:
    """
    Map a user/document supplied language tag to a supported rules name.

    Accepts any case and both separators ("EN_us" -> "en-US") and falls back
    to the primary subtag for regional variants without their own rules
    ("cs-CZ" -> "cs", "de-AT" -> "de"). Returns None for unknown languages.
    """
    if not raw or not isinstance(raw, str):
        return None
    tag = raw.strip().lower().replace("_", "-")
    if tag in LANG_CODE_MAP:
        return LANG_CODE_MAP[tag]
    primary = tag.split("-", 1)[0]
    return LANG_CODE_MAP.get(primary)


def detect_lang_from_html(content: str) -> str:
    """Detect language from <html lang=""> attribute."""
    # \s before "lang" so that data-lang="" / hreflang="" are not picked up.
    match = re.search(r'<html\b[^>]*\slang\s*=\s*["\']([^"\']+)["\']', content, re.IGNORECASE)
    if match:
        return normalize_lang(match.group(1))
    return None


def detect_lang_from_filename(path: Path) -> str:
    """Detect language from filename pattern like article.cs.html or article.en-US.md"""
    name = path.stem.lower()

    match = re.search(r'\.([a-z]{2}(?:[-_][a-z]{2})?)$', name)
    if match:
        return normalize_lang(match.group(1))

    # A translation dictionary named after its language: lang/cs.js,
    # locales/en-US.js. Restricted to JavaScript in a locale directory so that
    # "no.txt" or "docs/it.md" are not mistaken for Norwegian and Italian.
    if (path.suffix.lower() in _JS_EXTENSIONS and path.parent.name.lower() in _LOCALE_DIRS
            and re.fullmatch(r'[a-z]{2,3}(?:[-_][a-z]{2,4})?', name)):
        return normalize_lang(name)

    return None


def _config_search_dirs(path: Path) -> List[Path]:
    """
    Directories to look for .typolimarc in: the given directory (or the
    directory of the given file) and up to four of its parents.

    The path is made absolute first - a relative "page.html" has "." as its
    only parent, so the project root above the current directory would
    otherwise never be reached.
    """
    try:
        path = path.resolve()
    except OSError:
        path = path.absolute()
    return ([path] + list(path.parents))[:5]


def detect_lang_from_config(path: Path) -> str:
    """Detect language from .typolimarc config file in same or parent directory."""
    return normalize_lang(load_config_from_file(path).get("language"))


def auto_detect_language(path: Path, content: str = None) -> str:
    """
    Auto-detect language from multiple sources, most specific first.

    What the document says about itself wins over the project-wide default:
    the .typolimarc language is only a fallback, otherwise a single config
    file would force one language onto every page of a multilingual site.
    """
    # 1. From HTML lang attribute
    if content:
        lang = detect_lang_from_html(content)
        if lang:
            return lang

    # 2. From filename pattern
    lang = detect_lang_from_filename(path)
    if lang:
        return lang

    # 3. From config file (.typolimarc)
    return detect_lang_from_config(path)


def load_config_from_file(path: Path, warnings: Optional[List[str]] = None) -> Dict[str, Any]:
    """
    Load full configuration from .typolimarc file. An unreadable or invalid
    file is ignored; the reason is appended to `warnings` when given.
    """
    for sp in _config_search_dirs(path):
        config_file = sp / ".typolimarc"
        if config_file.is_file():
            try:
                with config_file.open(encoding="utf-8") as f:
                    config = yaml.safe_load(f)
                if config and isinstance(config, dict):
                    return config
                if config and warnings is not None:
                    warnings.append(f"Warning: ignoring {config_file}: not a list of 'key: value' settings")
            except (OSError, UnicodeDecodeError, yaml.YAMLError) as e:
                if warnings is not None:
                    warnings.append(f"Warning: ignoring {config_file}: {e}")
        if (sp / ".git").exists():
            break
    return {}


UNICODE_NBSP = "\u00A0"
UNICODE_NNBSP = "\u202F"  # narrow NBSP – optional


def validate_rules(rules: Dict[str, Any], lang: str) -> None:
    """
    Validate YAML rules schema and raise ValueError on invalid config.
    """
    if not isinstance(rules, dict):
        raise ValueError(f"Rules for '{lang}' must be a dictionary")

    if "language" not in rules:
        raise ValueError(f"Rules for '{lang}' missing required 'language' field")
    if "locale" not in rules:
        raise ValueError(f"Rules for '{lang}' missing required 'locale' field")

    q = rules.get("quotes")
    if q is not None:
        if not isinstance(q, dict):
            raise ValueError(f"Rules for '{lang}': 'quotes' must be a dict")
        primary = q.get("primary")
        if primary is not None:
            if not isinstance(primary, list) or len(primary) != 2:
                raise ValueError(f"Rules for '{lang}': 'quotes.primary' must be [open, close]")

    dashes = rules.get("dashes")
    if dashes is not None:
        if not isinstance(dashes, list):
            raise ValueError(f"Rules for '{lang}': 'dashes' must be a list")
        for i, d in enumerate(dashes):
            if not isinstance(d, dict):
                raise ValueError(f"Rules for '{lang}': dashes[{i}] must be a dict")
            if "pattern" not in d or "replacement" not in d:
                raise ValueError(f"Rules for '{lang}': dashes[{i}] missing 'pattern' or 'replacement'")

    nbp = rules.get("non_breaking_prepositions")
    if nbp is not None and not isinstance(nbp, list):
        raise ValueError(f"Rules for '{lang}': 'non_breaking_prepositions' must be a list")

    numbers = rules.get("numbers")
    if numbers is not None:
        if not isinstance(numbers, dict):
            raise ValueError(f"Rules for '{lang}': 'numbers' must be a dict")
        labels = numbers.get("identifier_labels")
        if labels is not None and not isinstance(labels, list):
            raise ValueError(f"Rules for '{lang}': 'numbers.identifier_labels' must be a list")

    punc = rules.get("punctuation")
    if punc is not None and not isinstance(punc, dict):
        raise ValueError(f"Rules for '{lang}': 'punctuation' must be a dict")

    custom = rules.get("custom_regex")
    if custom is not None:
        if not isinstance(custom, list):
            raise ValueError(f"Rules for '{lang}': 'custom_regex' must be a list")
        for i, cr in enumerate(custom):
            if not isinstance(cr, dict):
                raise ValueError(f"Rules for '{lang}': custom_regex[{i}] must be a dict")
            if "pattern" not in cr or "replacement" not in cr:
                raise ValueError(f"Rules for '{lang}': custom_regex[{i}] missing 'pattern' or 'replacement'")


@lru_cache(maxsize=None)
def _load_rules_cached(lang: str, rules_dir_str: str) -> Dict[str, Any]:
    """Cached implementation - rules_dir must be hashable (string)."""
    rules_dir = Path(rules_dir_str)
    path = rules_dir / f"{lang}.yaml"
    if not path.is_file():
        raise FileNotFoundError(f"Rules file for language '{lang}' not found at {path}")

    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_rules(lang: str, rules_dir: Path = None) -> Dict[str, Any]:
    """
    Load typographic rules from a YAML file.
    Uses caching to avoid repeated file I/O.
    """
    if rules_dir is None:
        rules_dir = Path(__file__).parent / "rules"

    rules = _load_rules_cached(lang, str(rules_dir.resolve()))
    validate_rules(rules, lang)
    # Hand out a copy: callers add run-time flags ("_aggressive_active") and
    # those must not leak into the cached rules of later load_rules() calls.
    return dict(rules)


# A period directly followed by an ASCII uppercase letter - the only place
# where fix_text() has to decide whether to insert a space.
_PERIOD_BEFORE_UPPER = re.compile(r"\.([A-Z])")
_CALL_RE = re.compile(r"[A-Za-z_]\w*\(")


def _fix_period_spacing(text: str) -> str:
    """
    Add a space after a period that is glued to the next sentence
    ("končí.Nová věta" -> "končí. Nová věta"), but leave dotted
    abbreviations alone.

    Dotted abbreviations are the reason this cannot be a plain regex: the
    parts are short and separated by periods, so "Ph.D." would be torn into
    "Ph. D.", "LL.M." into "LL. M." and "B.S." into "B. S." - all of which
    are wrong (and destructive) spellings of Czech/international academic
    titles. The rule therefore looks at the word in front of the period:

    * a short (<= 3 letters) token that is itself preceded by a period is
      the tail of a dotted abbreviation ("Ph.D." -> "D", "LL.M." -> "M"),
    * a short token followed by "<uppercase><period>" is its head
      ("B.S." -> "B.", "M.A." -> "M.").

    Anything else is treated as a sentence break and gets the space.
    """
    def repl(match: "re.Match") -> str:
        i = match.start()  # index of the period
        j = i
        while j > 0 and text[j - 1].isascii() and text[j - 1].isalpha():
            j -= 1
        token = text[j:i]
        # A period that does not end a word (" .NET", start of the string) is
        # not a sentence end, so there is nothing to separate.
        if i == 0 or text[i - 1].isspace():
            return match.group(0)
        # "obj.Method()" is a method call, not two sentences.
        if _CALL_RE.match(text, i + 1):
            return match.group(0)
        if token and len(token) <= 3:
            # tail of a dotted abbreviation: "…Ph.D.", "…LL.M.", "…J.A."
            if j > 0 and text[j - 1] == ".":
                return match.group(0)
            # head of a dotted abbreviation: "B.S.", "M.A.", "Ph.D."
            if i + 2 < len(text) and text[i + 2] == ".":
                return match.group(0)
        return ". " + match.group(1)

    return _PERIOD_BEFORE_UPPER.sub(repl, text)


_ISO_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
# Private-use character that no typographic rule produces, used to freeze the
# hyphens of ISO dates while the dash rules run.
_ISO_DATE_SENTINEL = "\uE000"


def _protect_iso_dates(text: str) -> str:
    """
    Freeze the hyphens in ISO dates (2026-10-29).

    The range rule turns "-" between digits into an en-dash ("10-20" ->
    "10–20"), which is right for ranges but wrong for ISO dates: those are
    machine-readable stamps (article metadata, sitemaps, API examples) and
    must keep their hyphens. Restoring happens in _restore_iso_dates().
    """
    return _ISO_DATE_RE.sub(
        lambda m: m.group(0).replace("-", _ISO_DATE_SENTINEL), text
    )


def _restore_iso_dates(text: str) -> str:
    return text.replace(_ISO_DATE_SENTINEL, "-")


# Private-use character standing in for a span that must come through
# fix_text() byte-for-byte (see _protect_spans()).
_SPAN_SENTINEL = "\uE001"

_PROTECTED_SPAN_RE = re.compile(
    "|".join([
        _SPAN_SENTINEL,                                   # a literal sentinel in the input
        r"<\?.*?(?:\?>|\Z)",                              # PHP / processing instructions
        r"\{\{.*?\}\}",                                   # Hugo, Handlebars, Liquid, Jinja output
        r"\{%.*?%\}",                                     # Liquid / Jinja tags
        r"\{[^\s{}][^{}\n]*\}",                            # Latte / single-brace macros
        r"&(?:[a-zA-Z][a-zA-Z0-9]{1,31}|#\d{1,7}|#[xX][0-9a-fA-F]{1,6});",  # HTML entities
        r"\b(?:https?|ftp)://[^\s<>\"]+(?<![.,;:!?)\]])",   # URLs
        r"\bwww\.[^\s<>\"]+(?<![.,;:!?)\]])",
        # The lookbehind starts a match only at the beginning of a word, so a
        # very long word is not rescanned from each of its characters.
        r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+",      # e-mail addresses
    ]),
    re.DOTALL,
)


def _protect_spans(text: str, pattern: "re.Pattern" = _PROTECTED_SPAN_RE) -> tuple:
    """
    Replace everything that is code rather than prose - template tags, PHP
    blocks, HTML entities, URLs, e-mail addresses - with a sentinel character.

    The typographic rules are plain regexes and cannot tell `{{ if eq .Lang
    "cs" }}` or "https://example.com/a--b" from a sentence, so these spans
    are taken out before the rules run and put back afterwards by
    _restore_spans(). Returns (text_with_sentinels, list_of_spans).
    """
    spans: List[str] = []

    def _stash(match: "re.Match") -> str:
        spans.append(match.group(0))
        return _SPAN_SENTINEL

    return pattern.sub(_stash, text), spans


def _restore_spans(text: str, spans: List[str]) -> Optional[str]:
    """
    Put protected spans back in order. Returns None when the number of
    sentinels no longer matches (a custom rule ate or duplicated one) - the
    caller then leaves the text untouched rather than risk misplacing code.
    """
    if text.count(_SPAN_SENTINEL) != len(spans):
        return None
    it = iter(spans)
    return re.sub(_SPAN_SENTINEL, lambda _m: next(it), text)


# Units that are glued to a number on purpose: English ordinals (1st, 2nd)
# and labels such as 3D, 5G, 4K, 10k, 2x, 1080p. Only consulted when the
# source has no space between the number and the letters.
_GLUED_NUMBER_SUFFIXES = {"st", "nd", "rd", "th", "D", "G", "K", "k", "x", "X", "p", "i"}

# French ordinals (1er, 1re, 2e, 3es, 2nd) are written without a space too.
_GLUED_LOCALE_SUFFIXES = {"fr": {"er", "re", "e", "es", "ers", "res", "nd", "nde", "nds", "ndes"}}


def fix_text(text: str, rules: Dict[str, Any], context: str = "") -> str:
    """
    Apply typographic rules to a plain text string, leaving template tags,
    PHP blocks, HTML entities, URLs and e-mail addresses untouched.

    `context` is the text immediately preceding the string in the document
    (previous text nodes/siblings). It is only used to recognise identifier
    labels that live in a different element ("IČO: <b>44361751</b>").
    """
    if not text.strip():
        return text

    protected, spans = _protect_spans(text)
    fixed = _restore_spans(_apply_rules(protected, rules, context), spans)
    return text if fixed is None else fixed


def _apply_rules(text: str, rules: Dict[str, Any], context: str = "") -> str:
    """The rule pipeline behind fix_text(); expects protected spans removed."""
    text = _protect_iso_dates(text)

    # ──────────────────────────────────────
    # 1. Quotes – simple version first
    # ──────────────────────────────────────
    q = rules.get("quotes", {})
    if q.get("primary"):
        open_p, close_p = q["primary"]
        # Very conservative – only replace "..." when looks like direct speech
        text = re.sub(r'(?<!\w)"([^"]+)"(?!\w)', rf"{open_p}\1{close_p}", text)

    # secondary / nested – skip for now (can be added later)

    # ──────────────────────────────────────
    # 2. Non-breaking spaces – prepositions
    # ──────────────────────────────────────
    preps = rules.get("non_breaking_prepositions", [])
    if preps and isinstance(preps, list):
        # Filter for strings only to avoid TypeError in re.escape
        preps_strs = [re.escape(str(p)) for p in preps if p and isinstance(p, (str, int, float))]
        if preps_strs:
            # The next character is only looked at, not consumed: otherwise
            # the first letter of a following preposition ("for the") is eaten
            # by this match and that preposition waits for the next run.
            pat = r"\b(" + "|".join(preps_strs) + r") +(?=\S)"
            text = re.sub(pat, rf"\1{UNICODE_NBSP}", text, flags=re.IGNORECASE)

    # ──────────────────────────────────────
    # 3. Apostrophes – smart ones
    # ──────────────────────────────────────
    apo = rules.get("apostrophe")
    if apo:
        # Replace straight ' with smart apostrophe (usually ’)
        # Only if between words or at the end of a word (e.g. users')
        text = re.sub(r"(\w)'(\w)", rf"\1{apo}\2", text)

        def trailing_apostrophe(match):
            # A straight ' that closes a single-quoted phrase ('hello') is a
            # quotation mark, not an apostrophe - leave the pair alone.
            line = text[text.rfind("\n", 0, match.start()) + 1:match.start() + 1]
            if re.search(r"(?<!\w)'(?=\w)[^']*$", line):
                return match.group(0)
            return f"{match.group(1)}{apo}{match.group(2)}"

        text = re.sub(r"(\w)'(\s|$)", trailing_apostrophe, text)

    # ──────────────────────────────────────
    # 3. Numbers & units
    # ──────────────────────────────────────
    num = rules.get("numbers", {})
    thousands_sep = num.get("thousands_sep", "")
    unit_nnbsp = num.get("unit_nnbsp", False)

    if thousands_sep:
        # 1234567 → 1 234 567   (very simple – can be improved)
        def group(match):
            digits = match.group(0)
            head = len(digits) % 3
            groups = [digits[:head]] if head else []
            groups.extend(digits[i:i + 3] for i in range(head, len(digits), 3))
            return thousands_sep.join(groups)

        # Numbers that are identifiers, not quantities, must keep their digits
        # together: an IČO ("IČO: 44361751"), a document/act number ("č. 86327")
        # or a fragment of a URL/query ("?G=86327"). The languages declare the
        # labels that introduce an identifier in `numbers.identifier_labels`.
        identifier_labels = [
            str(lab) for lab in (num.get("identifier_labels") or []) if str(lab).strip()
        ]

        def group_unless_identifier(match):
            start, end = match.span()
            before = text[start - 1] if start else ""
            after = text[end] if end < len(text) else ""
            if (before and before in "/?&=_#@-") or (after and after in "/?&=_#@-"):
                return match.group(0)
            # A label stands right before the number; a short window is enough.
            head = (context if start < 80 else "") + text[max(0, start - 80):start]
            for lab in identifier_labels:
                if re.search(rf"(?:^|[^\w]){re.escape(lab)}[.:]?\s*$", head, re.IGNORECASE):
                    return match.group(0)
            return group(match)

        text = re.sub(r"\b\d{5,}\b", group_unless_identifier, text)

    # Inline whitespace only (space/tab/NBSP) - deliberately excludes \n so a
    # paragraph or list-item break never gets glued to the next line.
    _INLINE_WS = rf"[ \t{UNICODE_NBSP}]"

    # Common units or currency symbols that may follow a number
    units = r"(?:%|[a-zA-Z°]{1,4}|[€$£¥₽₪₺₹]|K[čc])"

    # number + unit → number&nbsp;unit
    if unit_nnbsp:
        def bind_unit(match):
            gap, unit = match.group(2), match.group(3)
            if not gap:
                if unit in _GLUED_NUMBER_SUFFIXES or unit in _GLUED_LOCALE_SUFFIXES.get(
                        rules.get("locale"), ()):
                    return match.group(0)
                # Letters on both sides of the number: an identifier such
                # as H2O or B2B, not a quantity with a unit.
                k = match.start()
                while k > 0 and (text[k - 1].isdigit() or text[k - 1] in ".,"):
                    k -= 1
                if k > 0 and text[k - 1].isalpha():
                    return match.group(0)
            return f"{match.group(1)}{UNICODE_NBSP}{unit}"

        text = re.sub(rf"(\d)({_INLINE_WS}*)({units})(?!\w)", bind_unit, text)
        # Prefix currencies like $ or £: keep an existing space from breaking,
        # but never add one - "$100" is the correct English spelling.
        text = re.sub(rf"([$£¥]){_INLINE_WS}+(\d)", rf"\1{UNICODE_NBSP}\2", text)

    # Price rounding: 100,- -> 100,– (using en-dash)
    text = re.sub(r"(\d),-", rf"\1,{UNICODE_NBSP}–", text)
    # Currency after price dash: , [NBSP] – Kč -> , [NBSP] – [NBSP] Kč
    # We use [\s\u00A0] to match both regular and non-breaking spaces
    text = re.sub(rf",({_INLINE_WS}*)(–|—){_INLINE_WS}*({units})(?!\w)", rf",\1\2{UNICODE_NBSP}\3", text)

    # ──────────────────────────────────────
    # 4. Spaces around punctuation (esp. French)
    # ──────────────────────────────────────
    punc = rules.get("punctuation", {})
    before = [str(c) for c in punc.get("space_before", []) if c]
    after = [str(c) for c in punc.get("space_after", []) if c]

    if before:
        # Filter to ensure we only try to escape strings (to avoid TypeError with bools etc)
        before_strs = [re.escape(str(c)) for c in before if c and isinstance(c, (str, int, float))]
        if before_strs:
            pat_before = r"(\S)(" + _INLINE_WS + r"*)(" + "|".join(before_strs) + r")"

            def space_before(match):
                # "10:30" / "16:9" - a colon between digits is not punctuation.
                nxt = text[match.end()] if match.end() < len(text) else ""
                if (match.group(3) == ":" and not match.group(2)
                        and match.group(1).isdigit() and nxt.isdigit()):
                    return match.group(0)
                return f"{match.group(1)}{UNICODE_NBSP}{match.group(3)}"

            text = re.sub(pat_before, space_before, text)

    if after:
        after_strs = [re.escape(str(c)) for c in after if c and isinstance(c, (str, int, float))]
        if after_strs:
            pat_after = r"(" + "|".join(after_strs) + r")" + _INLINE_WS + r"*(\S)"
            text = re.sub(pat_after, rf"\1{UNICODE_NBSP}\2", text)

    # ──────────────────────────────────────
    # 5. Dashes & ellipsis
    # ──────────────────────────────────────
    # Custom dash rules from YAML
    dash_rules = rules.get("dashes", [])
    if dash_rules:
        for dr in dash_rules:
            pat = dr.get("pattern")
            if not pat:
                continue
            # Enhance pattern to handle NBSP if it was already inserted by prepositions.
            # Deliberately NOT \s: that also matches newlines, which would let this
            # eat the line break before a Markdown list item ("\n- foo") and merge
            # it into the previous line.
            pat = pat.replace(" ", _INLINE_WS)
            rep = dr.get("replacement")
            if rep is not None:
                rep = rep.replace("[NBSP]", UNICODE_NBSP).replace("[NNBSP]", UNICODE_NNBSP)
                text = re.sub(pat, rep, text)
    else:
        # Default fallback (conservative)
        text = re.sub(rf"{_INLINE_WS}--?{_INLINE_WS}", rf"{UNICODE_NBSP}– ", text)
        text = re.sub(r"\.{3,}", "…", text)

    # ──────────────────────────────────────
    # 6. Punctuation & Space cleanup (General)
    # ──────────────────────────────────────
    # Clean up spaces inside brackets () [] {} - within a line only, so a
    # line break next to a bracket is never swallowed.
    text = re.sub(r"(\(|\[|\{)[ \t]+(?=\S)", r"\1", text)
    text = re.sub(r"(?<=\S)[ \t]+(\)|\]|\})", r"\1", text)

    # Cleanup spaces inside smart quotes ONLY if they are NOT French/optional style
    if q.get("primary"):
        o, c = q["primary"]
        if o not in after and o not in before:
            text = re.sub(rf"{re.escape(o)}[ \t]+(?=\S)", o, text)
        if c not in before and c not in after:
            text = re.sub(rf"(?<=\S)[ \t]+{re.escape(c)}", c, text)

    # Slash cleanup: A / B -> A/B (conservative for short words/numbers)
    # Disabled with `punctuation.compact_slash: false` (e.g. French "16 A / 250 V").
    if punc.get("compact_slash", True):
        text = re.sub(r"(\w) +/ +(\w)", r"\1/\2", text)

    # Degree symbol: 20°C -> 20 °C (common in CS, SK, DE, FR)
    if rules.get("locale") in ["cs", "sk", "de", "fr"]:
        text = re.sub(r"(\d)°([CF])", rf"\1{UNICODE_NBSP}°\2", text)

    # Avoid spaces before comma, period (always safe)
    # A period that starts a word (".NET", ".gitignore") is not punctuation.
    text = re.sub(r"(?<! ) +(,|\.(?!\w))", r"\1", text)

    # Avoid spaces before !?; ONLY if not required by language (like French)
    if not before:
        text = re.sub(r"(?<! ) +([!?;])", r"\1", text)

    # Ensure space after comma and semicolon (always safe)
    text = re.sub(r"([,;])([A-Za-z])", r"\1 \2", text)

    # Ensure space after period only if followed by an uppercase letter
    # to avoid splitting URLs, hostnames, or lowercase abbreviations.
    # Dotted abbreviations (Ph.D., LL.M., B.S.) are left untouched - see
    # _fix_period_spacing().
    text = _fix_period_spacing(text)

    # Multiple spaces to single space - only between words. Leading spaces
    # are indentation (nested Markdown lists, HTML source layout) and two
    # trailing spaces are a Markdown hard line break.
    text = re.sub(r"(?<=\S) {2,}(?=\S)", " ", text)

    # ──────────────────────────────────────
    # 7. Symbols & Common units (Conservative)
    # ──────────────────────────────────────
    # m2 -> m², m3 -> m³ (matched after digits)
    text = re.sub(r"(?<=\d)(m|cm|mm|km)2\b", r"\1²", text)
    text = re.sub(r"(?<=\d)(m|cm|mm|km)3\b", r"\1³", text)

    # ──────────────────────────────────────
    # 8. Custom Regex rules from YAML
    # ──────────────────────────────────────
    custom_rules = rules.get("custom_regex", [])
    if custom_rules:
        for cr in custom_rules:
            pat = cr.get("pattern")
            rep = cr.get("replacement")
            if pat and rep is not None:
                rep = rep.replace("[NBSP]", UNICODE_NBSP).replace("[NNBSP]", UNICODE_NNBSP)
                text = re.sub(pat, rep, text)

    # ──────────────────────────────────────
    # 9. Aggressive mode – optional symbols
    # ──────────────────────────────────────
    if rules.get("_aggressive_active"):
        text = re.sub(r"\(c\)", "©", text, flags=re.IGNORECASE)
        text = re.sub(r"\(r\)", "®", text, flags=re.IGNORECASE)
        text = re.sub(r"\(tm\)", "™", text, flags=re.IGNORECASE)
        text = re.sub(r"\(p\)", "℗", text, flags=re.IGNORECASE)
        text = re.sub(r" \+- ", " ± ", text)
        text = re.sub(r"->", "→", text)
        text = re.sub(r"<-", "←", text)
        text = re.sub(r"==>", "⟹", text)
        text = re.sub(r"<=>", "⇔", text)

    return _restore_iso_dates(text)


_FRONTMATTER_RE = re.compile(
    r"\A(---|\+\+\+)[ \t]*\r?\n(?:.*?\r?\n)?\1[ \t]*(?:\r?\n|\Z)", re.DOTALL
)

# Markdown constructs that are code or markup, not prose: fenced code blocks
# (``` and ~~~), table delimiter rows, thematic breaks, link reference
# definitions, inline code spans, link/image targets and raw HTML tags.
_MARKDOWN_CODE_RE = re.compile(
    "|".join([
        _SPAN_SENTINEL,
        r"^[ \t]*(?P<fence>```|~~~).*?(?:^[ \t]*(?P=fence)[ \t]*$|\Z)",  # fenced code blocks
        r"^[ \t]*\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)*\|?[ \t]*$",  # | --- | :-: |
        r"^ {0,3}(?P<rule>[-*_])(?:[ \t]*(?P=rule)){2,}[ \t]*$",  # thematic break: - - -
        # link reference definition: [label]: url "title" (not a [^footnote])
        r"^ {0,3}\[(?!\^)[^\]\n]+\]:[ \t]*\S+"
        r"(?:[ \t]+(?:\"[^\"\n]*\"|'[^'\n]*'|\([^)\n]*\)))?[ \t]*$",
        r"```.*?```",                                     # inline triple-backtick spans
        r"`[^`\n]+`",                                     # inline code
        # link target: [text](url "title"), the URL may contain one level of (...)
        r"(?<=\])\((?:[^()\s]|\([^()\s]*\))*(?:[ \t]+(?:\"[^\"\n]*\"|'[^'\n]*'))?[ \t]*\)",
        r"<!--.*?-->",                                    # HTML comments
        r"</?[a-zA-Z](?:=[ \t]*\"[^\"\n]*\"|=[ \t]*'[^'\n]*'|[^<>\n])*>",  # raw HTML tags
    ]),
    re.DOTALL | re.MULTILINE,
)

# Lines that open a container whose indented content is prose, not code:
# list items and footnote definitions.
_MARKDOWN_CONTAINER_RE = re.compile(r" {0,3}(?:[-*+][ \t]|\d{1,9}[.)][ \t]|\[\^[^\]\n]+\]:)")
_MARKDOWN_INDENT_RE = re.compile(r"(?: {4}| {0,3}\t)")


def _protect_indented_code(text: str) -> tuple:
    """
    Replace the lines of indented code blocks with sentinels; same contract
    as _protect_spans(). Expects fenced blocks to be protected already.

    A block indented by four spaces or a tab is code when it follows a blank
    line, unless it belongs to a list item or a footnote - there the same
    indentation marks an ordinary continuation paragraph.
    """
    spans: List[str] = []
    out: List[str] = []
    in_container = False
    after_blank = True      # the previous line is blank, code or the start
    for line in text.splitlines(keepends=True):
        if not line.strip():
            out.append(line)
            after_blank = True
            continue
        if _MARKDOWN_INDENT_RE.match(line):
            if after_blank and not in_container:
                body = line.rstrip("\r\n")
                spans.append(body)
                out.append(_SPAN_SENTINEL + line[len(body):])
                continue
        elif _MARKDOWN_CONTAINER_RE.match(line):
            in_container = True
        elif after_blank and not line.startswith((" ", _SPAN_SENTINEL)):
            in_container = False
        # Sentinels already present are spans of their own.
        spans.extend([_SPAN_SENTINEL] * line.count(_SPAN_SENTINEL))
        out.append(line)
        after_blank = False
    return "".join(out), spans


def _protect_frontmatter(content: str) -> tuple:
    """
    Extract and protect YAML frontmatter (---...---) at the start of a file.
    Returns (body, frontmatter_block) where frontmatter_block is None if not found.
    """
    # The delimiters must stand on lines of their own: a "---" inside a value
    # ("title: a --- b") does not end the block. Hugo's TOML flavour (+++) is
    # recognised as well.
    match = _FRONTMATTER_RE.match(content)
    if not match:
        return content, None
    return content[match.end():], match.group(0)


# A leading "- " list marker, indented or not. fix_text()'s dash rule turns a
# lone hyphen between two spaces into an en-dash (for parenthetical thoughts),
# which is correct for prose but would also fire on a nested list item like
# "  - text" (the indent before the marker counts as the "space before"),
# rewriting the marker itself into "  – text" and breaking the list.
_LIST_MARKER_RE = re.compile(r"^([ \t]*)-(?=[ \t])", re.MULTILINE)
_LIST_MARKER_PLACEHOLDER = "\x00LISTMARKER\x00"


def _protect_list_markers(content: str) -> str:
    """Replace leading '-' list markers with a placeholder immune to dash rules."""
    return _LIST_MARKER_RE.sub(rf"\1{_LIST_MARKER_PLACEHOLDER}", content)


def _restore_list_markers(content: str) -> str:
    """Restore list marker placeholders back to '-'."""
    return content.replace(_LIST_MARKER_PLACEHOLDER, "-")


def fix_markdown(content: str, rules: Dict[str, Any]) -> str:
    """
    Apply typographic rules to Markdown content while protecting:
    - YAML/TOML frontmatter (---...--- / +++...+++)
    - Fenced code blocks (```...``` and ~~~...~~~) and inline `code`
    - Link/image targets and raw HTML tags
    - Indented code blocks, table delimiter rows, thematic breaks and link
      reference definitions
    - Leading '-' list markers (incl. nested/indented ones)
    """
    body, frontmatter = _protect_frontmatter(content)
    protected, code_spans = _protect_spans(body, _MARKDOWN_CODE_RE)
    protected, indented_spans = _protect_indented_code(protected)
    protected = _protect_list_markers(protected)
    protected = fix_text(protected, rules)
    protected = _restore_list_markers(protected)
    restored = _restore_spans(protected, indented_spans)
    if restored is not None:
        restored = _restore_spans(restored, code_spans)
    if restored is not None:
        body = restored
    return (frontmatter or "") + body


SKIP_TAGS = {"script", "style", "code", "pre", "samp", "var", "kbd", "tt", "textarea"}


def _text_before(node, limit: int = 80) -> str:
    """Text of the preceding siblings (same parent), for rules that need context.

    Text nodes are processed one by one, yet some decisions depend on what
    stands just before them - "IČO:" in <strong>IČO:</strong> 44361751 is a
    separate node from the number, and the number must not be regrouped to
    "44 361 751".
    """
    parts: List[str] = []
    length = 0
    for sibling in node.previous_siblings:
        text = sibling.get_text() if hasattr(sibling, "get_text") else str(sibling)
        parts.append(text)
        length += len(text)
        if length >= limit:
            break
    return "".join(reversed(parts))[-limit:]


def process_soup(soup: BeautifulSoup, rules: Dict[str, Any]):
    """
    Recursively process a BeautifulSoup object, skipping code and script tags.
    """
    def recurse(node, context: str = ""):
        # Comments, doctypes, CDATA sections and processing instructions
        # (<?php ... ?>) are not prose.
        if isinstance(node, PreformattedString):
            return
        if isinstance(node, NavigableString):
            if node.parent and node.parent.name in SKIP_TAGS:
                return
            new = fix_text(str(node), rules, context)
            if new != str(node):
                node.replace_with(new)
        else:
            for child in list(node.children):
                recurse(child, _text_before(child))

    recurse(soup)


_TAG_NAME_RE = re.compile(r"^<\s*(/?)\s*([a-zA-Z][a-zA-Z0-9:-]*)")
_TAG_START_RE = re.compile(r"</?[a-zA-Z]")
# A "<" that does not start a tag, but is closed before the next one: the
# inside of a Hugo shortcode ({{< figure ... >}}), "< b >".
_LOOSE_MARKUP_RE = re.compile(r"<[^<>]*>")
_LATTE_TAG_RE = re.compile(r"\{[^\s{}][^{}\n]*\}")
# Stretches of a tag without any character _MarkupScanner has to look at.
_TAG_RUN_RE = re.compile(r"[^>\"'<{=]+")
_QUOTED_RUN_RE = {'"': re.compile(r'[^"<{]+'), "'": re.compile(r"[^'<{]+")}
# Elements whose content is raw text: nothing but their own end tag is markup.
_RAW_TEXT_TAGS = {"script", "style", "textarea"}


class _MarkupScanner:
    """
    Splits HTML into text and markup tokens (tags, comments, doctypes, CDATA,
    PHP blocks) without a full parser, so that --preserve-format can leave
    every byte of markup untouched.

    A plain regex is not enough to find the end of a tag: the ">" may belong
    to an attribute value (alt="a > b"), a PHP block (<?= $a->b ?>) or a
    template tag ({{ if gt .A 1 }}). Ending the tag there would turn the rest
    of it into "prose" and rewrite the quotes of its attributes.
    """

    def __init__(self, content: str):
        self.content = content
        self._found: Dict[str, int] = {}

    def _find(self, needle: str, pos: int) -> int:
        """content.find() that remembers its result, to stay linear on
        input with many opening and no closing delimiters."""
        known = self._found.get(needle)
        if known is None or (known != -1 and known < pos):
            known = self._found[needle] = self.content.find(needle, pos)
        return known

    def _block_end(self, i: int) -> int:
        """End of the PHP block or template tag starting at i, or -1."""
        content = self.content
        if content.startswith("<?", i):
            end = self._find("?>", i + 2)
            return len(content) if end < 0 else end + 2
        for opening, closing in (("{{", "}}"), ("{%", "%}")):
            if content.startswith(opening, i):
                end = self._find(closing, i + 2)
                return -1 if end < 0 else end + 2
        match = _LATTE_TAG_RE.match(content, i)
        return match.end() if match else -1

    def _quoted_end(self, i: int) -> int:
        """End of the attribute value whose opening quote is at i, or -1."""
        content, quote = self.content, self.content[i]
        run = _QUOTED_RUN_RE[quote]
        i += 1
        while i < len(content):
            match = run.match(content, i)
            if match:
                i = match.end()
                continue
            if content[i] == quote:
                return i + 1
            end = self._block_end(i)
            i = end if end > 0 else i + 1
        return -1

    def _tag_end(self, i: int) -> int:
        """End of the tag starting at i, or -1 when it is not terminated."""
        content = self.content
        i += 1
        expect_value = False    # just after "=": a quote opens a value
        while i < len(content):
            match = _TAG_RUN_RE.match(content, i)
            if match:
                if not match.group(0).isspace():
                    expect_value = False
                i = match.end()
                continue
            c = content[i]
            if c == ">":
                return i + 1
            if c in "<{":
                end = self._block_end(i)
                i = end if end > 0 else i + 1
                expect_value = False
            elif c in "\"'" and expect_value:
                i = self._quoted_end(i)
                if i < 0:
                    return -1
                expect_value = False
            else:
                expect_value = c == "="
                i += 1
        return -1

    def _token_end(self, i: int) -> int:
        """End of the markup token starting with the "<" at i, or -1."""
        content = self.content
        if content.startswith("<?", i):
            return self._block_end(i)
        for opening, closing in (("<!--", "-->"), ("<![CDATA[", "]]>")):
            if content.startswith(opening, i):
                end = self._find(closing, i + len(opening))
                if end >= 0:
                    return end + len(closing)
        if content.startswith("<!", i):
            return self._find(">", i) + 1 or -1
        if _TAG_START_RE.match(content, i):
            # Without any ">" ahead there is no tag; with one, a tag that
            # cannot be terminated properly ends at the first of them.
            first = self._find(">", i)
            if first < 0:
                return -1
            end = self._tag_end(i)
            return end if end > 0 else first + 1
        match = _LOOSE_MARKUP_RE.match(content, i)
        return match.end() if match else -1

    def _raw_text_end(self, tag: str, i: int) -> int:
        """Where the content of a just opened <script>-like element ends."""
        match = _TAG_NAME_RE.match(tag)
        if not match or match.group(1) or tag.endswith("/>"):
            return i
        name = match.group(2).lower()
        if name not in _RAW_TEXT_TAGS:
            return i
        end = re.compile(rf"</{name}(?![\w:-])", re.IGNORECASE).search(self.content, i)
        return end.start() if end else len(self.content)

    def split(self) -> List[str]:
        """Alternating tokens: text at even, markup at odd positions."""
        content = self.content
        tokens: List[str] = []
        text_start = i = 0
        while True:
            i = content.find("<", i)
            if i < 0:
                break
            end = self._token_end(i)
            if end < 0:
                i += 1
                continue
            tokens += [content[text_start:i], content[i:end]]
            text_start = end
            i = self._raw_text_end(tokens[-1], end)
        tokens.append(content[text_start:])
        return tokens


def process_html_preserve_format(content: str, rules: Dict[str, Any]) -> str:
    """
    Apply typographic fixes to HTML text nodes without re-parsing and
    re-serializing the document through BeautifulSoup/lxml.

    str(BeautifulSoup(...)) normalizes the whole document as a side effect
    (sorts/reflows attributes, rewrites void elements as self-closing,
    collapses inter-tag whitespace, ...), which produces a huge diff
    unrelated to typography. This tokenizes the raw string on tag/comment/
    doctype boundaries instead: every markup token is copied through
    byte-for-byte, and fix_text() only ever runs on the text between them
    (skipping text inside SKIP_TAGS, same as process_soup).

    Trade-off: _MarkupScanner is a small tokenizer, not a real HTML parser.
    It understands quoted attribute values, PHP blocks and template tags
    inside a tag, but does not repair broken markup.
    """
    tokens = _MarkupScanner(content).split()
    skip_stack = []
    out = []
    # Tail of the last ~80 characters of *text* seen so far, handed to
    # fix_text() as context (identifier labels often sit in a sibling
    # element, e.g. "<strong>IČO:</strong> 44361751").
    text_tail = ""

    for i, token in enumerate(tokens):
        if i % 2 == 1:
            # Markup token (tag/comment/doctype) - always passed through unchanged.
            out.append(token)
            if not token.startswith(("<!", "<?")):
                m = _TAG_NAME_RE.match(token)
                if m:
                    is_closing = bool(m.group(1))
                    name = m.group(2).lower()
                    if name in SKIP_TAGS:
                        if is_closing:
                            if skip_stack and skip_stack[-1] == name:
                                skip_stack.pop()
                        elif not token.rstrip().endswith("/>"):
                            skip_stack.append(name)
        else:
            if skip_stack:
                out.append(token)
            else:
                fixed = fix_text(token, rules, text_tail)
                out.append(fixed)
                text_tail = (text_tail + fixed)[-80:]

    return "".join(out)


_TEMPLATE_SYNTAX_RE = re.compile(r"<\?|\{\{|\{%")
_HTML_ROOT_RE = re.compile(r"<html[\s>]", re.IGNORECASE)


def _can_reserialize(content: str, suffix: str) -> bool:
    """
    Whether an HTML file may safely go through the BeautifulSoup round-trip.

    Parsing and re-serializing is only harmless for a complete, static HTML
    document. A fragment/partial would get wrapped in <html><body>, PHP
    blocks would be turned into comments ("<!--?php ... ?-->") and template
    control flow would be "repaired" as if it were broken markup - so PHP
    and template files are always edited in place by the tokenizer
    (process_html_preserve_format) instead.
    """
    if suffix not in (".html", ".htm"):
        return False
    if _TEMPLATE_SYNTAX_RE.search(content):
        return False
    return bool(_HTML_ROOT_RE.search(content))


_JS_EXTENSIONS = (".js", ".mjs", ".cjs")

# Directory names that conventionally hold translation dictionaries; a file
# called after a language inside one of them ("lang/cs.js") is detected as
# that language.
_LOCALE_DIRS = {"lang", "langs", "language", "languages", "locale", "locales",
                "i18n", "l10n", "translations", "messages"}

# Property names whose values are code, not prose. The value of `selector:`
# or `class:` must keep its single spaces and letters exactly as written.
_JS_NON_PROSE_KEYS = {
    "selector", "selectors", "query", "regex", "regexp", "pattern", "code",
    "class", "classname", "classes", "href", "src", "srcset", "url", "uri",
    "path", "id", "rel", "method", "event", "mime", "mimetype", "type", "locale",
}

# Tokens after which a "/" starts a regular expression instead of a division.
_JS_REGEX_PRECEDERS = set("(,=:[!&|?{};+-*%<>~^")
_JS_REGEX_KEYWORDS = {"return", "typeof", "instanceof", "in", "of", "new", "delete",
                      "void", "throw", "case", "do", "else", "yield", "await"}
_JS_IDENT_RE = re.compile(r"[A-Za-z_$\u0080-\uffff][\w$\u0080-\uffff]*")
_JS_NUMBER_RE = re.compile(r"\d[\w.]*")

# One escape sequence of a string literal (or a literal sentinel character,
# which must survive the round trip like an escape does).
_JS_ESCAPE_RE = re.compile(
    r"\\(?:u\{[0-9a-fA-F]+\}|u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|\r\n|[\s\S])|" + _SPAN_SENTINEL
)
# Escapes that stand for a plain character the rules should see as such.
_JS_DECODED_ESCAPES = {
    "\\\\": "\\", '\\"': '"', "\\'": "'", "\\`": "`",
    "\\u00a0": UNICODE_NBSP, "\\u00A0": UNICODE_NBSP,
    "\\u202f": UNICODE_NNBSP, "\\u202F": UNICODE_NNBSP,
}
_HTML_TAG_RE = re.compile(r"</?[a-zA-Z!]")


def _js_value_strings(src: str):
    """
    Yield (start, end) of the string literals in `src` that are the *value of
    an object property* - `"key": "text"` / `key: 'text'` / `` key: `text` ``.

    That is the shape of translation dictionaries and UI message tables, and
    nearly the only place in JavaScript where a string is reliably prose.
    Strings elsewhere (selectors, URLs, paths, event names, comparisons,
    `import` specifiers ...) are never touched. Comments and regular
    expression literals are skipped, template literals with `${}` are
    scanned through (their static parts are not yielded).

    This is a small scanner, not a JavaScript parser: it only has to keep
    track of where strings and comments begin and end. Whenever it is unsure
    (an unterminated string, a "/" it cannot classify) it yields less, never more.
    """
    n = len(src)
    i = 0
    toks: List[tuple] = []     # the last three significant tokens: (kind, text)
    templates: List[int] = []  # brace depth at each open "${" of a template literal
    depth = 0

    def push(kind: str, text: str) -> None:
        toks.append((kind, text))
        del toks[:-3]

    def is_value_position() -> bool:
        if len(toks) < 3 or toks[-1] != ("p", ":"):
            return False
        kind, key = toks[-2]
        if kind not in ("str", "id", "num") or toks[-3] not in (("p", "{"), ("p", ",")):
            return False
        if kind == "str":
            key = key[1:-1]
        return key.lower() not in _JS_NON_PROSE_KEYS

    def scan_template(j: int) -> tuple:
        """From inside a template literal: (index after the end, opened a "${")."""
        while j < n:
            ch = src[j]
            if ch == "\\":
                j += 2
            elif ch == "`":
                return j + 1, False
            elif ch == "$" and src.startswith("${", j):
                return j + 2, True
            else:
                j += 1
        return n, False

    while i < n:
        c = src[i]
        if c.isspace() or c == "\ufeff":
            i += 1
        elif src.startswith("//", i):
            j = src.find("\n", i)
            i = n if j < 0 else j
        elif src.startswith("/*", i):
            j = src.find("*/", i + 2)
            i = n if j < 0 else j + 2
        elif c in "\"'":
            j = i + 1
            while j < n and src[j] not in (c, "\n"):
                j += 2 if src[j] == "\\" else 1
            if j >= n or src[j] != c:      # unterminated: give up on this line
                nl = src.find("\n", i)
                i = n if nl < 0 else nl
                continue
            j += 1
            if is_value_position():
                yield i, j
            push("str", src[i:j])
            i = j
        elif c == "`":
            j, opened = scan_template(i + 1)
            if opened:
                templates.append(depth)
            elif is_value_position():
                yield i, j
            push("str", "``")
            i = j
        elif c == "}" and templates and depth == templates[-1]:
            templates.pop()
            j, opened = scan_template(i + 1)
            if opened:
                templates.append(depth)
            push("str", "``")
            i = j
        elif c == "/":
            prev = toks[-1] if toks else ("p", "(")
            regex_allowed = (prev[0] == "p" and prev[1] in _JS_REGEX_PRECEDERS) or \
                            (prev[0] == "id" and prev[1] in _JS_REGEX_KEYWORDS)
            end = -1
            if regex_allowed:
                j, in_class = i + 1, False
                while j < n and src[j] != "\n":
                    ch = src[j]
                    if ch == "\\":
                        j += 1
                    elif ch == "[":
                        in_class = True
                    elif ch == "]":
                        in_class = False
                    elif ch == "/" and not in_class:
                        end = j + 1
                        break
                    j += 1
            if end > 0:
                m = _JS_IDENT_RE.match(src, end)   # flags
                i = m.end() if m else end
                push("regex", "")
            else:
                push("p", "/")
                i += 1
        else:
            m = _JS_IDENT_RE.match(src, i) if not c.isdigit() else None
            if m:
                push("id", m.group(0))
                i = m.end()
                continue
            m = _JS_NUMBER_RE.match(src, i)
            if m:
                push("num", m.group(0))
                i = m.end()
                continue
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
            push("p", c)
            i += 1


def _fix_js_string(literal: str, rules: Dict[str, Any]) -> str:
    """
    Fix the prose of one string literal (quotes included) and return the
    literal again. The value is usually an HTML fragment ("<strong>Status:</strong>
    works in a browser"), so markup is left alone and only the text between
    the tags is fixed, exactly like in an HTML file.

    Escape sequences are opaque (\\n, \\u00e1, \\/ come back as written); only
    the ones that stand for a plain character are decoded so the rules see
    it: \\" \\' \\\\ and the non-breaking spaces \\u00a0 / \\u202f. Whatever
    the rules add is written back the same way - visible as \\u00a0 / \\u202f,
    never as an invisible character in the source. A literal the rules do not
    change is returned byte for byte.
    """
    quote, body = literal[0], literal[1:-1]
    if quote == "`" and "${" in body.replace("\\${", ""):
        return literal

    escapes: List[str] = []

    def decode(match: "re.Match") -> str:
        text = match.group(0)
        if text in _JS_DECODED_ESCAPES:
            return _JS_DECODED_ESCAPES[text]
        escapes.append(text)
        return _SPAN_SENTINEL

    decoded = _JS_ESCAPE_RE.sub(decode, body)
    if _HTML_TAG_RE.search(decoded):
        fixed = process_html_preserve_format(decoded, rules)
    else:
        fixed = fix_text(decoded, rules)
    if fixed == decoded:
        return literal

    encoded = (fixed.replace("\\", "\\\\").replace(quote, "\\" + quote)
               .replace(UNICODE_NBSP, "\\u00a0").replace(UNICODE_NNBSP, "\\u202f"))
    restored = _restore_spans(encoded, escapes)
    return literal if restored is None else quote + restored + quote


def fix_javascript(content: str, rules: Dict[str, Any]) -> str:
    """
    Apply typographic rules to the texts in a JavaScript file - the values of
    object properties such as the entries of a translation dictionary:

        window.APP_TRANSLATIONS.cs = {
            "hero.title": "Data z vaší váhy zůstávají u vás",
        };

    Code, comments, regular expressions, keys and every string that is not a
    property value stay as they are (see _js_value_strings()).
    """
    out: List[str] = []
    last = 0
    for start, end in _js_value_strings(content):
        literal = content[start:end]
        fixed = _fix_js_string(literal, rules)
        if fixed != literal:
            out.append(content[last:start])
            out.append(fixed)
            last = end
    out.append(content[last:])
    return "".join(out)


def _matches_pattern(path: Path, patterns: list) -> bool:
    """
    Check if path matches any of the glob patterns. A pattern is tried
    against the file name, the whole path and every trailing part of it, so
    "node_modules/*" also excludes "site/node_modules/pkg/readme.md".
    """
    import fnmatch
    parts = path.parts
    candidates = {path.name, str(path), path.as_posix()}
    candidates.update("/".join(parts[i:]) for i in range(len(parts)))
    for pattern in patterns:
        pattern = str(pattern)
        if any(fnmatch.fnmatch(c, pattern) for c in candidates):
            return True
    return False


_HTML_EXTENSIONS = (".html", ".htm", ".php", ".hbs", ".liquid", ".latte")


def _available_cpus() -> int:
    """CPUs this process may actually use (respects affinity/cgroup limits where known)."""
    try:
        return max(1, len(os.sched_getaffinity(0)))
    except AttributeError:  # macOS, Windows
        return max(1, os.cpu_count() or 1)


def parse_jobs(value: Any) -> Optional[int]:
    """Parse a --jobs / config value: "auto" or a positive integer."""
    if isinstance(value, str) and value.strip().lower() == "auto":
        return _available_cpus()
    try:
        jobs = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"invalid jobs value {value!r} (use a number or 'auto')")
    if jobs < 1:
        raise ValueError("jobs must be at least 1")
    return jobs


def effective_jobs(requested: int, file_count: int) -> int:
    """Never run more workers than there are CPUs or files."""
    return max(1, min(requested, _available_cpus(), file_count))


def _count_stats(orig: str, new: str) -> Dict[str, int]:
    """Count the changes between two versions of a file (for --verbose)."""
    def _count(text, chars):
        return sum(text.count(c) for c in chars)

    # Straight quotes that disappeared were replaced by typographic
    # ones; en/em dashes and NBSPs that appeared were inserted.
    return {
        "quotes": max(0, orig.count('"') - new.count('"')),
        "dashes": max(0, _count(new, "–—") - _count(orig, "–—")),
        "nbsp": max(0, _count(new, "  ") - _count(orig, "  ")),
    }


_NEWLINE_RE = re.compile(r"\r\n|\r|\n")


def _restore_newlines(text: str, raw: str) -> str:
    """
    Give `text` (which uses "\\n" only) the line endings of `raw`. They are
    copied line by line; if the number of lines differs, the most frequent
    ending of `raw` is used throughout.
    """
    if "\r" not in raw:
        return text
    endings = _NEWLINE_RE.findall(raw)
    lines = text.split("\n")
    if len(lines) != len(endings) + 1:
        endings = [max(set(endings), key=endings.count)] * (len(lines) - 1)
    return "".join(line + end for line, end in zip(lines, endings + [""]))


def _create_backup(path: Path) -> Path:
    """
    Copy `path` to "<name>.bak". An existing backup is never overwritten - it
    may hold the only copy of the original - so later ones are numbered
    (".bak.1", ".bak.2", ...).
    """
    number = 0
    while True:
        backup = Path(f"{path}.bak" + (f".{number}" if number else ""))
        try:
            # "x" creates the file or fails, it never follows a symlink.
            target = backup.open("xb")
        except FileExistsError:
            number += 1
            continue
        with target, path.open("rb") as source:
            shutil.copyfileobj(source, target)
        shutil.copystat(path, backup)
        return backup


def _write_file(path: Path, text: str) -> None:
    """
    Replace the content of `path` atomically: an interrupted write leaves the
    original file intact, not a truncated one.

    Falls back to writing in place where replacing the file would lose
    something: other hard links to it, its owner, or a directory in which no
    new file may be created.
    """
    data = text.encode("utf-8")
    path = path.resolve()   # keep a symlink given on the command line a symlink
    info = path.stat()
    if not os.access(path, os.W_OK):
        raise PermissionError(f"{path} is read-only")

    tmp_name = None
    try:
        if info.st_nlink == 1:
            fd, tmp_name = tempfile.mkstemp(prefix=".typolima-", dir=path.parent)
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            tmp_info = os.stat(tmp_name)
            if (tmp_info.st_uid, tmp_info.st_gid) != (info.st_uid, info.st_gid):
                os.chown(tmp_name, info.st_uid, info.st_gid)
            shutil.copymode(path, tmp_name)
            os.replace(tmp_name, path)
            return
    except PermissionError:
        pass
    finally:
        if tmp_name and os.path.exists(tmp_name):
            os.unlink(tmp_name)
    path.write_bytes(data)


def process_file(path: Path, opts: Dict[str, Any]) -> Dict[str, Any]:
    """
    Read and fix one file without touching any shared state or the output
    streams, so it can run in a worker process. Everything the caller needs
    to report is returned: `status` ("ok", "skipped" for an unknown language
    or "error"), the `warnings` to print to stderr (in order), `orig`/`new`
    text with "\\n" line endings, `output` (`new` with the line endings of the
    file) and, for --verbose, `stats`.
    """
    result = {"path": path, "status": "error", "warnings": [], "orig": None, "new": None,
              "output": None, "stats": None}

    try:
        raw = path.read_bytes().decode("utf-8")
    except (UnicodeDecodeError, OSError) as e:
        result["warnings"].append(f"Warning: cannot read {path}: {e}")
        return result

    orig = raw.replace("\r\n", "\n").replace("\r", "\n")
    suffix = path.suffix.lower()

    # Determine which rules to use
    if opts["auto_detect"]:
        detected_lang = auto_detect_language(path, orig if suffix in _HTML_EXTENSIONS else None)
        # An explicit --lang (or config language) is the fallback.
        if not detected_lang:
            detected_lang = normalize_lang(opts["lang"])
        if not detected_lang:
            result["warnings"].append(f"Warning: could not detect language for {path}, skipping")
            result["status"] = "skipped"
            return result
        try:
            rules = load_rules(detected_lang)
        except (FileNotFoundError, ValueError, yaml.YAMLError) as e:
            result["warnings"].append(
                f"Warning: cannot load rules for detected language '{detected_lang}' for {path}: {e}"
            )
            return result
    else:
        rules = load_rules(opts["default_lang"])
    if opts["aggressive"]:
        rules["_aggressive_active"] = True

    try:
        if suffix in _HTML_EXTENSIONS:
            if opts["preserve_format"] or not _can_reserialize(orig, suffix):
                new = process_html_preserve_format(orig, rules)
            else:
                soup = BeautifulSoup(orig, "lxml")
                process_soup(soup, rules)
                new = str(soup)
        elif suffix in _JS_EXTENSIONS:
            new = fix_javascript(orig, rules)
        elif suffix == ".md":
            new = fix_markdown(orig, rules)
        else:
            new = fix_text(orig, rules)
    except Exception as e:
        result["warnings"].append(f"Warning: failed to process {path}: {e}")
        return result

    result["status"] = "ok"
    result["orig"] = orig
    result["new"] = new
    result["output"] = _restore_newlines(new, raw)
    if opts["verbose"] and new != orig:
        result["stats"] = _count_stats(orig, new)
    return result


def _process_file_args(args: tuple) -> Dict[str, Any]:
    """Top-level (picklable) adapter for ProcessPoolExecutor.map()."""
    return process_file(*args)


def _iter_results(paths: List[Path], opts: Dict[str, Any], jobs: int):
    """
    Yield process_file() results in the order of `paths`. With jobs > 1 the
    files are fixed in worker processes (the GIL rules threads out); results
    are still yielded in input order, so the output is identical to a
    sequential run.
    """
    if jobs <= 1 or len(paths) <= 1:
        for path in paths:
            yield process_file(path, opts)
        return

    from concurrent.futures import ProcessPoolExecutor

    workers = effective_jobs(jobs, len(paths))
    # Chunks keep the IPC overhead low while still balancing uneven files.
    chunksize = max(1, min(32, len(paths) // (workers * 4)))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        yield from pool.map(_process_file_args, ((p, opts) for p in paths), chunksize=chunksize)


def main():
    # PyInstaller --onefile: a multiprocessing worker re-executes the binary;
    # this makes it run the worker and exit instead of parsing arguments.
    import multiprocessing
    multiprocessing.freeze_support()

    # Filter out PyInstaller isolation flags that leak into sys.argv[1:].
    # PyInstaller --onefile bundles add interpreter flags like -B -S -I -c
    # to argv, which argparse then mistakes for script arguments.
    # Note: -v is intentionally NOT in this set because TypoLima uses -v
    # as a short alias for --verbose.
    _PY_INTERPRETER_FLAGS = {"-B", "-S", "-I", "-c", "-q", "-O", "-OO", "-E", "-s", "-t"}
    sys.argv[1:] = [a for a in sys.argv[1:] if a not in _PY_INTERPRETER_FLAGS]

    parser = argparse.ArgumentParser(description="typolima – conservative typographic fixer")
    # nargs="*" allows us to handle PyInstaller subprocess invocations
    # silently (they typically have no path argument).
    parser.add_argument("path", nargs="*", help="file or directory")

    # Try to find VERSION file or use package metadata
    version = "unknown"
    # When running as PyInstaller bundle, sys._MEIPASS is the temp folder
    base_path = Path(getattr(sys, '_MEIPASS', Path(__file__).parent.parent))
    version_file = base_path / "VERSION"

    if version_file.is_file():
        version = version_file.read_text().strip()
    else:
        try:
            version = get_package_version("typolima")
        except Exception:
            pass

    parser.add_argument("--version", action="version", version=f"%(prog)s {version}")
    parser.add_argument("--lang", help="language: cs, sk, pl, en (en-US, en-GB), fr, de, it, es, pt (pt-PT, pt-BR), uk, hu, ro, nl, bg, vi, tr, ru, el, fi, sv, hr, da, no, sl, et, ca, id, tl, sw, eo")
    parser.add_argument("--auto-detect", "-a", action="store_true", help="auto-detect language from HTML lang attribute, filename, or .typolimarc config")
    parser.add_argument("--in-place", "-i", action="store_true", help="modify files in place")
    parser.add_argument("--backup", "-b", action="store_true", help="create .bak backup before modifying (requires --in-place)")
    parser.add_argument("--dry-run", action="store_true", help="do not write changes")
    parser.add_argument("--diff", action="store_true", help="show diff (requires --dry-run)")
    parser.add_argument("--recursive", "-r", action="store_true", help="process directories recursively")
    parser.add_argument("--aggressive", action="store_true", help="convert (c) to ©, +- to ±, etc.")
    parser.add_argument("--preserve-format", action="store_true", help="for HTML: edit text content only, without re-serializing the document through BeautifulSoup (keeps original attribute order, self-closing style, and whitespace byte-for-byte)")
    parser.add_argument("--include", metavar="PATTERN", action="append", default=[], help="include files matching pattern (glob). Can be used multiple times")
    parser.add_argument("--exclude", metavar="PATTERN", action="append", default=[], help="exclude files matching pattern (glob). Can be used multiple times")
    parser.add_argument("--verbose", "-v", action="store_true", help="show detailed statistics about changes")
    parser.add_argument("--jobs", "-j", metavar="N", default=None, help="process files in parallel with N worker processes, or 'auto' for all available CPUs. Capped at the CPU and file count. Default: 1 (sequential)")

    args = parser.parse_args()

    # Load config file to fill in defaults
    config = {}
    if args.path:
        config_warnings: List[str] = []
        config = load_config_from_file(Path(args.path[0]), config_warnings)
        for warning in config_warnings:
            print(warning, file=sys.stderr)

    # Override config with CLI arguments (CLI takes precedence)
    if args.lang is None and config.get("language"):
        args.lang = config.get("language")

    # Glob patterns may be given as a single string in the config file.
    for key in ("include", "exclude"):
        if isinstance(config.get(key), str):
            config[key] = [config[key]]

    if not args.recursive and config.get("recursive"):
        args.recursive = config.get("recursive")

    if not args.include and config.get("include"):
        args.include = config.get("include")

    if not args.exclude and config.get("exclude"):
        args.exclude = config.get("exclude")

    if not args.backup and config.get("backup"):
        args.backup = config.get("backup")

    if not args.aggressive and config.get("aggressive"):
        args.aggressive = config.get("aggressive")

    if not args.preserve_format and config.get("preserve_format"):
        args.preserve_format = config.get("preserve_format")

    if not args.auto_detect and config.get("auto_detect"):
        args.auto_detect = config.get("auto_detect")

    raw_jobs = args.jobs if args.jobs is not None else config.get("jobs")
    jobs_requested = 1
    if raw_jobs is not None:
        try:
            jobs_requested = parse_jobs(raw_jobs)
        except ValueError as e:
            print(f"Error: --jobs: {e}", file=sys.stderr)
            sys.exit(2)

    if not args.lang and not args.auto_detect:
        # Distinguish between a real user error and a spurious
        # invocation from a PyInstaller subprocess (bootloader
        # re-execution or multiprocessing child). Subprocesses
        # typically have no path argument.
        if not args.path:
            # Likely a subprocess - exit silently so it does not
            # pollute the user's build output.
            sys.exit(0)
        print("Error: either --lang or --auto-detect is required", file=sys.stderr)
        sys.exit(2)

    # If not auto-detect, load rules once
    default_lang = None
    if not args.auto_detect:
        try:
            # Accept "CS", "cz", "en-us", "cs-CZ"; unknown names are passed
            # on unchanged so the error names what the user typed.
            default_lang = normalize_lang(args.lang) or str(args.lang)
            load_rules(default_lang)  # fail fast, before any file is touched
        except (FileNotFoundError, ValueError, yaml.YAMLError) as e:
            print(f"Error: {e}", file=sys.stderr)
            sys.exit(2)

    default_extensions = [".html", ".htm", ".php", ".md", ".txt", ".hbs", ".liquid", ".latte",
                          *_JS_EXTENSIONS]

    def should_include(path: Path) -> bool:
        """Check if file should be included based on include/exclude patterns."""
        name = path.name.lower()

        if args.include:
            if not _matches_pattern(path, args.include):
                return False
        else:
            if not any(name.endswith(e) for e in default_extensions):
                return False
            # Third-party and generated JavaScript is not ours to polish.
            if name.endswith(_JS_EXTENSIONS) and (
                    name.endswith((".min.js", ".min.mjs", ".min.cjs")) or "node_modules" in path.parts):
                return False

        if args.exclude:
            if _matches_pattern(path, args.exclude):
                return False

        return True

    paths = []
    seen = set()
    missing = 0
    for p in args.path:
        path = Path(p)
        if path.is_dir():
            if not args.recursive:
                print(f"Warning: {path} is a directory, use --recursive to process it", file=sys.stderr)
                continue
            # Walk everything and let should_include() decide, so --include
            # patterns outside the default extensions are honoured too.
            candidates = []
            for f in sorted(f for f in path.rglob("*") if f.is_file()):
                # A symlink may lead out of the given directory; its target is
                # processed on its own when it lies inside.
                if not f.is_symlink():
                    candidates.append(f)
                elif should_include(f):
                    print(f"Warning: skipping symbolic link {f}", file=sys.stderr)
        elif path.is_file():
            candidates = [path]
        else:
            print(f"Error: {path}: no such file or directory", file=sys.stderr)
            missing += 1
            continue
        for f in candidates:
            if f not in seen and should_include(f):
                seen.add(f)
                paths.append(f)

    # Without --in-place/--dry-run the fixed text itself goes to stdout, so
    # status messages must stay out of it.
    to_stdout = not args.in_place and not args.dry_run
    status = sys.stderr if to_stdout else sys.stdout

    changed = 0
    skipped = 0
    errors = 0
    stats = {"quotes": 0, "dashes": 0, "nbsp": 0, "apostrophes": 0, "symbols": 0, "spaces": 0}

    opts = {
        "auto_detect": args.auto_detect,
        "lang": args.lang,
        "default_lang": default_lang,
        "aggressive": args.aggressive,
        "preserve_format": args.preserve_format,
        "verbose": args.verbose,
    }

    jobs = effective_jobs(jobs_requested, len(paths))

    iterator = _iter_results(paths, opts, jobs)

    # Show a simple progress indicator for larger batches.
    # For small file counts the per-file "Fixed: ..." output is
    # clearer than a flickering bar.
    show_progress = len(paths) > 5 and sys.stdout.isatty()

    if show_progress:
        import time as _time
        _progress_total = len(paths)
        _progress_start = _time.time()

        def _progress_iter(results):
            import sys as _sys
            n = 0
            for r in results:
                n += 1
                elapsed = _time.time() - _progress_start
                avg = elapsed / n if n else 0
                if avg < 0.001:
                    avg_str = f"{avg * 1_000_000:.0f}us"
                elif avg < 1:
                    avg_str = f"{avg * 1000:.1f}ms"
                else:
                    avg_str = f"{avg:.2f}s"
                # \r to overwrite, spaces to clear leftover chars
                _sys.stderr.write(
                    f"\rProcessing: {n}/{_progress_total} "
                    f"[{elapsed:.2f}s, avg {avg_str}/file]   "
                )
                _sys.stderr.flush()
                yield r
            # Clear the progress line at the end
            _sys.stderr.write("\r" + " " * 80 + "\r")
            _sys.stderr.flush()

        iterator = _progress_iter(iterator)

    for result in iterator:
        path = result["path"]
        for warning in result["warnings"]:
            print(warning, file=sys.stderr)
        if result["status"] == "skipped":
            skipped += 1
            continue
        if result["status"] != "ok":
            errors += 1
            continue

        orig, new = result["orig"], result["new"]

        if new == orig:
            # Filter mode still has to emit the (unchanged) text.
            if to_stdout:
                sys.stdout.write(new)
            continue

        changed += 1

        if result["stats"]:
            for key, value in result["stats"].items():
                stats[key] += value

        if args.dry_run:
            if args.diff:
                for line in difflib.unified_diff(
                    orig.splitlines(keepends=True),
                    new.splitlines(keepends=True),
                    fromfile=str(path),
                    tofile=f"{path} (fixed)",
                ):
                    sys.stdout.write(line)
            else:
                print(f"Would change: {path}")
        else:
            if args.in_place:
                try:
                    if args.backup:
                        _create_backup(path)
                    _write_file(path, result["output"])
                    print(f"Fixed: {path}")
                except OSError as e:
                    print(f"Warning: cannot write {path}: {e}", file=sys.stderr)
                    errors += 1
            else:
                sys.stdout.write(new)

    if args.dry_run:
        print(f"\nWould fix {changed} file(s)", file=status)
    else:
        print(f"\nFixed {changed} file(s)", file=status)

    if skipped > 0:
        print(f"\n{skipped} file(s) skipped, language not detected", file=sys.stderr)

    if errors > 0:
        print(f"\n{errors} file(s) skipped due to errors", file=sys.stderr)

    if args.verbose and changed > 0:
        print("\n--- Change Statistics ---", file=status)
        if stats["quotes"]:
            print(f"  Quotes fixed: {stats['quotes']}", file=status)
        if stats["dashes"]:
            print(f"  Dashes converted: {stats['dashes']}", file=status)
        if stats["nbsp"]:
            print(f"  Non-breaking spaces added: {stats['nbsp']}", file=status)

    # Files that could not be read, processed or written, and paths that do
    # not exist, must not look like success to scripts. A file whose language
    # is unknown is only skipped.
    if missing or errors:
        sys.exit(1)


if __name__ == "__main__":
    main()
