"""Markup scanning, Markdown blocks, safe file writing and pathological input."""
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
import typolima.core as core  # noqa: E402

NBSP = "\u00a0"


def run_cli(*args):
    env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONIOENCODING="utf-8")
    return subprocess.run(
        [sys.executable, "-m", "typolima", *map(str, args)],
        env=env, capture_output=True, text=True, encoding="utf-8",
    )


class TestMarkupScanner(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cs = core.load_rules("cs")

    def fix(self, html):
        return core.process_html_preserve_format(html, self.cs)

    def test_tags_containing_gt_are_untouched(self):
        for tag in (
            '<a href="<?= $url ?>" title="Hello">',
            '<a href="<?php echo $this->url ?>" class="btn, big">',
            '<img alt="a > b" title="foo">',
            "<img alt='a > b' title=\"foo\">",
            '<option <?= $a ? "selected" : "" ?> value="10">',
            '<div {{ if gt .A 1 }}class="x"{{ end }} title="foo">',
            '<div {{ if $a->b > 1 }}class="x"{{ end }} title="foo">',
            '<a href="{{ "x>y" | relURL }}" title="foo">',
            '<a {if $a > 5}class="x"{/if} title="foo">',
            '<a {% if a > 5 %}class="x"{% endif %} title="foo">',
            '<a data-x = "a > b" title="foo">',
        ):
            self.assertEqual(self.fix(tag + '"ahoj"</a>'), tag + "„ahoj“</a>")

    def test_apostrophe_outside_a_value_does_not_open_a_string(self):
        self.assertEqual(self.fix("<p don't>\"ahoj\"</p>"), "<p don't>„ahoj“</p>")

    def test_unterminated_value_falls_back_to_first_gt(self):
        self.assertEqual(self.fix('<p title="x>k lesu</p>'), f'<p title="x>k{NBSP}lesu</p>')

    def test_raw_text_ends_at_its_own_end_tag(self):
        src = '<script>if (a<b) x = "k lesu";</script><p>k lesu</p>'
        self.assertEqual(self.fix(src), src.replace("<p>k ", f"<p>k{NBSP}"))

    def test_loose_lt_does_not_hide_a_following_script(self):
        src = 'a < c <script>x = "k lesu";</script>'
        self.assertIn('x = "k lesu";', self.fix(src))

    def test_tokens_always_join_back(self):
        for src in ("", "<", "<a", "<a b='", "<!--", "<!", "<?php x", "<![CDATA[ x", "a<b>c",
                    "<a x={{ y>z", "<script>", "<script>x", "<a b=\"{{\">c</a>", "{{< f x=\"a\" >}}"):
            tokens = core._MarkupScanner(src).split()
            self.assertEqual("".join(tokens), src)
            self.assertEqual(len(tokens) % 2, 1)


class TestText(unittest.TestCase):
    def test_method_call_and_prefix_currency(self):
        en = core.load_rules("en")
        self.assertEqual(core.fix_text("obj.Method()", en), "obj.Method()")
        self.assertEqual(core.fix_text("end.New one", en), "end. New one")
        self.assertEqual(core.fix_text("costs $100", en), "costs $100")
        self.assertEqual(core.fix_text("costs $ 100", en), f"costs ${NBSP}100")

    def test_thousands_grouping(self):
        en = core.load_rules("en")
        for src, out in (("12345", "12,345"), ("123456", "123,456"), ("1234567", "1,234,567")):
            self.assertEqual(core.fix_text(src, en), out)

    def test_long_runs_are_linear(self):
        en = core.load_rules("en")
        n = 200_000     # took minutes with quadratic patterns
        for src in ("1" * n, "a" + " " * n + "\n", "a" * n):
            start = time.perf_counter()
            core.fix_text(src, en)
            self.assertLess(time.perf_counter() - start, 5)


class TestMarkdownBlocks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.en = core.load_rules("en")

    def test_markup_untouched(self):
        for src in (
            'Text\n\n    x = "a" -- b\n\n    y = "c" -- d\n\nEnd\n',
            '\tx = "a" -- b\n',
            "| x | y |\n| -- | -- |\n",
            "x | y\n:--|--:\n",
            "Text\n\n- - -\n\n* * *\n",
            '[r]: /url--x "Title"\n',
            '[l](http://x.cz/a_(b)--c "t")\n',
            '<img alt="x > y" title="foo">\n',
        ):
            self.assertEqual(core.fix_markdown(src, self.en), src)

    def test_list_and_footnote_continuation_is_prose(self):
        for head in ("- item", "1. item", "[^1]: note"):
            out = core.fix_markdown(f'{head}\n\n    "quoted" text\n', self.en)
            self.assertIn("“quoted”", out)

    def test_code_after_list_and_with_inline_code(self):
        src = 'Use `x` here\n\n    `a` "b"\n\nand "c"\n'
        self.assertEqual(core.fix_markdown(src, self.en), src.replace('"c"', "“c”"))


class TestFiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_line_endings_kept(self):
        for name in ("a.html", "a.txt", "a.md"):
            path = self.root / name
            path.write_bytes(b'<html>\r\n"x"\r\n"y"\n</html>\r\n')
            self.assertEqual(run_cli("--lang", "cs", "-i", "--preserve-format", path).returncode, 0)
            self.assertEqual(path.read_bytes().decode(), "<html>\r\n„x“\r\n„y“\n</html>\r\n")

    def test_restore_newlines_with_changed_line_count(self):
        self.assertEqual(core._restore_newlines("a\nb\nc", "a\r\nb"), "a\r\nb\r\nc")

    def test_backup_is_never_overwritten(self):
        path = self.root / "a.txt"
        for text in ('"one"\n', '"two"\n'):
            path.write_text(text, encoding="utf-8")
            run_cli("--lang", "cs", "-i", "-b", path)
        self.assertEqual((self.root / "a.txt.bak").read_text(encoding="utf-8"), '"one"\n')
        self.assertEqual((self.root / "a.txt.bak.1").read_text(encoding="utf-8"), '"two"\n')

    @unittest.skipIf(os.name == "nt", "symlinks and modes")
    def test_symlinks(self):
        tree = self.root / "tree"
        tree.mkdir()
        outside = self.root / "outside.txt"
        outside.write_text('"x"\n', encoding="utf-8")
        link = tree / "link.txt"
        link.symlink_to(outside)
        r = run_cli("--lang", "cs", "-r", "-i", tree)
        self.assertIn("skipping symbolic link", r.stderr)
        self.assertEqual(outside.read_text(encoding="utf-8"), '"x"\n')
        # Named explicitly it is followed, and stays a link.
        run_cli("--lang", "cs", "-i", link)
        self.assertTrue(link.is_symlink())
        self.assertEqual(outside.read_text(encoding="utf-8"), "„x“\n")

    @unittest.skipIf(os.name == "nt", "symlinks and modes")
    def test_mode_and_hard_links_kept_and_no_temporary_left(self):
        path, other = self.root / "a.txt", self.root / "b.txt"
        path.write_text("x", encoding="utf-8")
        path.chmod(0o640)
        core._write_file(path, "y")
        self.assertEqual(path.stat().st_mode & 0o777, 0o640)
        os.link(path, other)
        core._write_file(path, "z")
        self.assertEqual(other.read_text(encoding="utf-8"), "z")
        self.assertEqual({p.name for p in self.root.iterdir()}, {"a.txt", "b.txt"})

    def test_exit_codes(self):
        bad = self.root / "bad.txt"
        bad.write_bytes(b"\xff\xfe\x00bad")
        self.assertEqual(run_cli("--lang", "cs", "--dry-run", bad).returncode, 1)
        unknown = self.root / "unknown.txt"
        unknown.write_text("x\n", encoding="utf-8")
        self.assertEqual(run_cli("-a", "--dry-run", unknown).returncode, 0)

    def test_invalid_config_is_reported(self):
        (self.root / ".typolimarc").write_text("language: [cs\n", encoding="utf-8")
        path = self.root / "a.txt"
        path.write_text("x\n", encoding="utf-8")
        r = run_cli("--lang", "cs", "--dry-run", path)
        self.assertIn("ignoring", r.stderr)
        self.assertEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
