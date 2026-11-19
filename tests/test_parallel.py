"""Parallel processing (--jobs) must give exactly the same result as a sequential run."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))


def run_cli(*args):
    env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONIOENCODING="utf-8")
    return subprocess.run(
        [sys.executable, "-m", "typolima", *args],
        env=env, capture_output=True, text=True, encoding="utf-8",
    )


def make_tree(root: Path, count: int = 24):
    """A mixed tree: HTML, Markdown, text, plus files that must be skipped."""
    for i in range(count):
        kind = i % 3
        if kind == 0:
            (root / f"p{i}.html").write_text(
                f'<html lang="cs"><body><p>Šel jsem "do" lesa -- v {i} h...</p></body></html>',
                encoding="utf-8")
        elif kind == 1:
            (root / f"p{i}.md").write_text(f'# Titulek {i}\n\nŘekl "ano" -- a šel.\n', encoding="utf-8")
        else:
            (root / f"p{i}.txt").write_text(f'Cena {i}000 Kč a v {i} hodin...\n', encoding="utf-8")
    # Not valid UTF-8 -> must be reported as skipped, in both modes.
    (root / "broken.txt").write_bytes(b"\xff\xfe\x00bad")


def read_tree(root: Path) -> dict:
    return {p.name: p.read_bytes() for p in sorted(root.iterdir()) if p.is_file()}


class TestJobs(unittest.TestCase):
    def test_in_place_identical_to_sequential(self):
        with tempfile.TemporaryDirectory() as tmp:
            seq, par = Path(tmp, "seq"), Path(tmp, "par")
            seq.mkdir(); par.mkdir()
            make_tree(seq); make_tree(par)
            r1 = run_cli("--lang", "cs", "-r", "-i", "-v", "--jobs", "1", str(seq))
            r2 = run_cli("--lang", "cs", "-r", "-i", "-v", "--jobs", "3", str(par))
            self.assertEqual(r1.returncode, r2.returncode)
            self.assertEqual(read_tree(seq), read_tree(par))
            # Same report (modulo the directory name), in the same order.
            norm = lambda r, d: r.stdout.replace(str(d), "X")
            self.assertEqual(norm(r1, seq), norm(r2, par))
            self.assertIn("Quotes fixed", r2.stdout)
            self.assertIn("1 file(s) skipped", r2.stderr)

    def test_stdout_filter_order_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_tree(root)
            files = sorted(str(p) for p in root.glob("p*.*"))
            r1 = run_cli("--lang", "cs", "--jobs", "1", *files)
            r2 = run_cli("--lang", "cs", "--jobs", "4", *files)
            self.assertEqual(r1.stdout, r2.stdout)

    def test_auto_detect_in_parallel(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.cs.txt").write_text('Šel "do" lesa.\n', encoding="utf-8")
            (root / "b.en.txt").write_text('He said "yes" -- and left.\n', encoding="utf-8")
            r1 = run_cli("-a", "--dry-run", "--diff", "--jobs", "1", str(root / "a.cs.txt"), str(root / "b.en.txt"))
            r2 = run_cli("-a", "--dry-run", "--diff", "--jobs", "2", str(root / "a.cs.txt"), str(root / "b.en.txt"))
            self.assertEqual(r1.stdout, r2.stdout)
            self.assertIn("„do“", r2.stdout)

    def test_invalid_jobs_rejected(self):
        for bad in ("0", "-2", "many"):
            r = run_cli("--lang", "cs", "--jobs", bad, "x.txt")
            self.assertEqual(r.returncode, 2, bad)
            self.assertIn("--jobs", r.stderr)

    def test_auto_matches_sequential(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_tree(root)
            files = sorted(str(p) for p in root.glob("p*.*"))
            r1 = run_cli("--lang", "cs", *files)
            r2 = run_cli("--lang", "cs", "--jobs", "auto", *files)
            self.assertEqual(r1.stdout, r2.stdout)

    def test_parse_and_cap(self):
        from typolima import core
        cpus = core._available_cpus()
        self.assertEqual(core.parse_jobs("auto"), cpus)
        self.assertEqual(core.parse_jobs("AUTO"), cpus)
        self.assertEqual(core.parse_jobs("3"), 3)
        with self.assertRaises(ValueError):
            core.parse_jobs("0")
        # Never more workers than CPUs or files, never fewer than one.
        self.assertEqual(core.effective_jobs(10_000, 10_000), cpus)
        self.assertEqual(core.effective_jobs(10_000, 2), min(cpus, 2))
        self.assertEqual(core.effective_jobs(4, 0), 1)

    def test_jobs_from_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".typolimarc").write_text("language: cs\njobs: 2\n", encoding="utf-8")
            (root / "a.txt").write_text('Šel "do" lesa.\n', encoding="utf-8")
            (root / "b.txt").write_text('Šel "do" lesa.\n', encoding="utf-8")
            r = run_cli("--dry-run", str(root / "a.txt"), str(root / "b.txt"))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("Would fix 2 file(s)", r.stdout)


if __name__ == "__main__":
    unittest.main()
