# AI Context – TypoLima

## Project Overview
**TypoLima** is a conservative typographic fixer for HTML, PHP, and text files. The name comes from the Latin "lima" (file/polish), representing the final meticulous polishing of a text. It aims to improve text readability while being extremely careful not to break code fragments or technical text.

## Core Principles
1. **Conservative:** If in doubt, do nothing. Do not break HTML tags, scripts, or templates (Hugo, PHP).
2. **Language-Specific:** Rules are defined in YAML files per language code (e.g., `cs.yaml`, `en.yaml`).
3. **Transparent:** Dry-run and diff modes show exactly what would change before any file is modified.
4. **Auto-detection:** Can detect language from HTML `lang` attribute, filename patterns (e.g., `article.cs.html`), or `.typolimarc` config.

## Tech Stack
- **Python 3.11.5+**
- **BeautifulSoup4:** For robust HTML parsing and manipulation.
- **lxml:** Fast HTML parser (replaces html.parser).
- **PyYAML:** For loading language-specific rules.
- **difflib:** Standard library for generating diffs.
- **tqdm:** Progress bar for processing many files.

## Project Structure
- `pyproject.toml`: Modern Python package configuration.
- `MANIFEST.in`: Specifies package data files (rules/*.yaml, VERSION) to include in distributions.
- `typolima/`: Core package folder.
  - `core.py`: Main typographic fixing logic.
  - `rules/`: Language-specific YAML rules.
  - `__main__.py`: CLI entry point.
- `tests/`: Unittest-based test suite (`test_typolima.py`, `test_regressions.py`, `test_url_fix.py`, `test_parallel.py`, `test_javascript.py`, `test_robustness.py`).
- `docs/`: Documentation website (SEO-friendly HTML).
- `CONTRIBUTING.md`: Guidelines for contributors (code style, English comments, rules).
- `Makefile`: Build and release automation.
- `VERSION`: Single source of truth for versioning.
- `.goreleaser.yaml`: Release configuration.
- `.github/FUNDING.yml`: GitHub Sponsors / funding links.

## Key Rules & logic
- **Quotes:** Replaces straight quotes with language-specific ones (e.g., „“ for Czech, «» for French).
- **Non-breaking spaces (NBSP):** Inserted after single-letter prepositions and before units.
- **Punctuation:** Adds or fixes spaces around punctuation as required by the language (e.g., French spacing before `!`, `?`, `:`, `;`).
- **Dashes & Ellipsis:** Converts `--` to `–`, `---` to `—`, and `...` to `…`.
- **Aggressive mode:** Optional conversion of symbols like `(c)` to `©`, `+-` to `±`.
- **JavaScript (`.js`/`.mjs`/`.cjs`):** `fix_javascript()` fixes only string values of object properties (`"key": "text"`, translation dictionaries), found by a small scanner (`_js_value_strings()`) that skips comments, regexes and non-value strings; values go through the HTML fragment path, escapes stay opaque and NBSP is written as `\u00a0`. Keys such as `selector`/`href`/`class` are skipped (`_JS_NON_PROSE_KEYS`); `node_modules` and `*.min.js` are skipped in recursive runs.

## Roadmap / Improvements
- [x] Add robust testing suite (87 tests).
- [x] Implement basic `--aggressive` mode (symbols, etc.).
- [x] Add more languages (33+ languages supported).
- [x] Automate builds and releases (Makefile + GoReleaser).
- [x] Better CLI progress indicators for large projects (tqdm).
- [x] GitHub Actions CI for automated testing.
- [x] Add CLI options: `--include`, `--exclude`, `--backup`, `--auto-detect`, `--verbose`.
- [x] Add `.typolimarc` config file support.
- [x] PyInstaller --onefile binary with PyInstaller flag filter workaround.
- [ ] Support for LaTeX or Markdown-specific enhanced typography.

## Rules for AI Agents
- **Strictly follow `CONTRIBUTING.md`** for code style, documentation, and mandatory English comments.
- Always run `make test` (or `pytest tests/`) before pushing any changes to the rules or core logic.
- Available CLI options: `--lang`, `--auto-detect`, `--in-place`, `--backup`, `--dry-run`, `--diff`, `--recursive`, `--aggressive`, `--include`, `--exclude`, `--verbose`, `--jobs`
- Use `lxml` parser for HTML files (faster than html.parser)
- `--preserve-format`, PHP and templates go through `_MarkupScanner`; never find the end of a tag with a plain `<[^>]*>` regex (`>` occurs in attribute values, PHP blocks and template tags)
- Files are written only through `_write_file()` (atomic) and backed up through `_create_backup()` (never overwrites); line endings are restored by `_restore_newlines()`
- Rules loading uses caching (`@lru_cache`) for performance
- Per-file work lives in `process_file()` and must stay free of shared state and output (it runs in worker processes for `--jobs`); all printing and writing happens in `main()`, in input order, so parallel output equals sequential output
- PyInstaller builds need `multiprocessing.freeze_support()` at the start of `main()` for `--jobs` workers
- PyInstaller --onefile bundles must filter interpreter flags (`-B`, `-S`, `-I`, `-c`) from `sys.argv` to avoid argparse errors
- NEVER include `-v` in the PyInstaller flag filter — TypoLima uses it as `--verbose` short alias
