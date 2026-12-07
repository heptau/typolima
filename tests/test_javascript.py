"""Tests for JavaScript support: texts in object property values (translation dictionaries)."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
import typolima.core as typolima  # noqa: E402


def run_cli(*args, cwd=None):
    env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONIOENCODING="utf-8")
    return subprocess.run(
        [sys.executable, "-m", "typolima", *args],
        cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8",
    )


class TestFixJavascript(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cs = typolima.load_rules("cs")
        cls.en = typolima.load_rules("en")

    def fix(self, src, rules=None):
        return typolima.fix_javascript(src, rules or self.cs)

    def test_dictionary_value_is_fixed_and_nbsp_stays_visible(self):
        out = self.fix('window.T.cs = {\n\t"hero": "Data z vaší váhy",\n};\n')
        self.assertEqual(out, 'window.T.cs = {\n\t"hero": "Data z\\u00a0vaší váhy",\n};\n')

    def test_unquoted_and_single_quoted_forms(self):
        out = self.fix("const m = { title: 'Jdu k lékaři', 'sub': \"Byl v lese\" };")
        self.assertEqual(out, "const m = { title: 'Jdu k\\u00a0lékaři', 'sub': \"Byl v\\u00a0lese\" };")

    def test_keys_are_never_touched(self):
        src = 'const m = { "a z b": "x" };'
        self.assertEqual(self.fix(src), src)

    def test_strings_outside_property_values_are_never_touched(self):
        src = (
            'el.querySelector("a b");\n'
            'const s = ok ? "v lese" : "k lesu";\n'
            'if (x === "v lese") go("a b c");\n'
            'import x from "./a b.js";\n'
            'const arr = ["v lese", "k lesu"];\n'
        )
        self.assertEqual(self.fix(src), src)

    def test_code_like_keys_are_skipped(self):
        src = 'const c = { selector: "a b", "class": "v lese", href: "k lesu" };'
        self.assertEqual(self.fix(src), src)

    def test_comments_and_regex_are_skipped(self):
        src = (
            '// { msg: "v lese" }\n'
            '/* { msg: "v lese" } */\n'
            'const r = /{ msg: "v lese" }/g;\n'
            'const d = a / b; const o = { msg: "Jdu k lesu" };\n'
        )
        out = self.fix(src)
        self.assertEqual(out, src.replace('"Jdu k lesu"', '"Jdu k\\u00a0lesu"'))

    def test_html_fragment_keeps_markup_and_escaped_quotes(self):
        src = r'const m = { s: "<a href=\"#v lese\">Jdu k lesu</a> a v lese" };'
        out = self.fix(src)
        self.assertEqual(
            out, r'const m = { s: "<a href=\"#v lese\">Jdu k\u00a0lesu</a> a\u00a0v\u00a0lese" };')

    def test_script_inside_value_is_not_touched(self):
        src = 'const m = { s: "<script>var a = \\"v lese\\";<\\/script>" };'
        self.assertEqual(self.fix(src), src)

    def test_opaque_escapes_survive(self):
        out = self.fix(r'const m = { s: "Řádek 1\nJdu k lesu \u00e1 <\/b>" };')
        self.assertEqual(out, r'const m = { s: "Řádek 1\nJdu k\u00a0lesu \u00e1 <\/b>" };')

    def test_quotes_become_typographic_and_are_escaped_correctly(self):
        out = self.fix(r'const m = { s: "Říká \"ahoj\" světu" };')
        self.assertEqual(out, 'const m = { s: "Říká „ahoj“ světu" };')

    def test_apostrophe_in_single_quoted_string_is_escaped(self):
        out = self.fix(r"const m = { s: 'It\'s a test' };", self.en)
        self.assertEqual(out, "const m = { s: 'It’s a\\u00a0test' };")

    def test_simple_template_literal_is_fixed(self):
        out = self.fix("const m = { s: `Jdu k lesu` };")
        self.assertEqual(out, "const m = { s: `Jdu k\\u00a0lesu` };")

    def test_template_with_expression_is_left_alone_but_scanning_continues(self):
        src = 'const m = { s: `Jdu k ${n} lesu`, t: "Jdu k lesu" };'
        out = self.fix(src)
        self.assertEqual(out, 'const m = { s: `Jdu k ${n} lesu`, t: "Jdu k\\u00a0lesu" };')

    def test_object_inside_template_expression_is_still_scanned(self):
        src = 'f(`a ${ {x: "v lese"} } b`); const m = { t: "k lesu" };'
        out = self.fix(src)
        self.assertEqual(out, 'f(`a ${ {x: "v\\u00a0lese"} } b`); const m = { t: "k\\u00a0lesu" };')

    def test_existing_escaped_nbsp_is_recognised_and_idempotent(self):
        src = 'const m = { s: "Jdu k\\u00a0lesu a\\u202f v lese" };'
        once = self.fix(src)
        self.assertEqual(self.fix(once), once)
        self.assertIn("\\u00a0lesu", once)

    def test_unchanged_literal_is_byte_identical(self):
        src = 'const m = { s: "Hotovo\\u00e1\\n" , t: \'x\' };'
        self.assertEqual(self.fix(src), src)

    def test_consecutive_prepositions_settle_in_one_pass(self):
        out = self.fix('const m = { s: "Šel v a k lesu" };')
        self.assertEqual(self.fix(out), out)

    def test_template_tags_urls_and_entities_in_values_untouched(self):
        src = 'const m = { s: "Viz https://a.cz/a--b a AT&amp;T" };'
        out = self.fix(src)
        self.assertIn("https://a.cz/a--b", out)
        self.assertIn("AT&amp;T", out)

    def test_unterminated_string_does_not_break_the_rest(self):
        src = 'const x = "broken\nconst m = { s: "Jdu k lesu" };'
        self.assertIn("k\\u00a0lesu", self.fix(src))

    def test_shebang_and_non_ascii_identifiers(self):
        src = '#!/usr/bin/env node\nconst m = { zpráva: "Jdu k lesu" };\n'
        self.assertIn("k\\u00a0lesu", self.fix(src))


class TestLanguageDetection(unittest.TestCase):
    def test_locale_file_in_locale_directory(self):
        self.assertEqual(typolima.detect_lang_from_filename(Path("docs/lang/cs.js")), "cs")
        self.assertEqual(typolima.detect_lang_from_filename(Path("src/locales/en-US.js")), "en-US")
        self.assertEqual(typolima.detect_lang_from_filename(Path("i18n/pt_BR.mjs")), "pt-BR")

    def test_language_named_file_elsewhere_is_not_a_language(self):
        self.assertIsNone(typolima.detect_lang_from_filename(Path("src/no.js")))
        self.assertIsNone(typolima.detect_lang_from_filename(Path("lang/no.txt")))
        self.assertIsNone(typolima.detect_lang_from_filename(Path("lang/index.js")))

    def test_dotted_pattern_still_works(self):
        self.assertEqual(typolima.detect_lang_from_filename(Path("messages.cs.js")), "cs")


class TestJavascriptCli(unittest.TestCase):
    SRC = 'window.T.cs = {\n\t"a": "Jdu k lesu",\n};\n'
    FIXED = 'window.T.cs = {\n\t"a": "Jdu k\\u00a0lesu",\n};\n'

    def test_explicit_file_with_lang(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "strings.js"
            f.write_text(self.SRC, encoding="utf-8")
            r = run_cli(str(f), "--lang", "cs", "--in-place")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(f.read_text(encoding="utf-8"), self.FIXED)

    def test_auto_detect_from_locale_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "lang"
            d.mkdir()
            f = d / "cs.js"
            f.write_text(self.SRC, encoding="utf-8")
            r = run_cli(str(tmp), "--recursive", "--auto-detect", "--in-place")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(f.read_text(encoding="utf-8"), self.FIXED)

    def test_recursive_skips_node_modules_and_minified_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            nm = Path(tmp) / "node_modules" / "pkg"
            nm.mkdir(parents=True)
            vendored = nm / "index.js"
            minified = Path(tmp) / "app.min.js"
            for f in (vendored, minified):
                f.write_text(self.SRC, encoding="utf-8")
            r = run_cli(str(tmp), "--recursive", "--lang", "cs", "--in-place")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(vendored.read_text(encoding="utf-8"), self.SRC)
            self.assertEqual(minified.read_text(encoding="utf-8"), self.SRC)

    def test_dry_run_diff(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "m.mjs"
            f.write_text(self.SRC, encoding="utf-8")
            r = run_cli(str(f), "--lang", "cs", "--dry-run", "--diff")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("k\\u00a0lesu", r.stdout)
            self.assertEqual(f.read_text(encoding="utf-8"), self.SRC)


if __name__ == "__main__":
    unittest.main()
