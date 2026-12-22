# Changelog

All notable changes to TypoLima are documented in this file.
Format loosely follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

## [1.4.1] - 2026-12-22

### Changed
- Python 3.11.5 or newer is required for pip and source installs (3.9 is end-of-life and `soupsieve` without known vulnerabilities needs 3.11.5). The standalone binary is not affected.
- The exit code is 1 when a file could not be read, processed or written. Files skipped because their language is unknown do not count as errors.
- `--recursive` skips symbolic links with a warning, so files outside the given directory are never modified. A symlink given directly on the command line is still followed.
- `--backup` never overwrites an existing `.bak`; later backups are numbered (`.bak.1`, `.bak.2`, ...).
- CI tests Python 3.11, 3.13, 3.14 and 3.15, and linting errors fail the build.

### Fixed
- **Attributes were corrupted in PHP, templates, fragments and with `--preserve-format`** when a tag contained `>` in a value, a PHP block or a template tag: `<a href="<?= $url ?>" title="Hello">` became `title=„Hello“`. The end of a tag is now found by a scanner that understands them.
- Text inside `<script>`, `<style>` and `<textarea>` is skipped up to its own end tag, also when it contains `<`.
- Line endings (CRLF, also mixed) are kept with `--in-place`; they were converted to LF.
- Files are replaced atomically, so an interrupted write no longer leaves a truncated file.
- Markdown: indented code blocks, table delimiter rows (`| -- | -- |`), thematic breaks (`- - -`), link reference definitions and link targets containing parentheses are left alone.
- `obj.Method()` is no longer split into `obj. Method()`, and no space is inserted into `$100`.
- Very long runs of digits, spaces or letters no longer take quadratic time.
- An invalid `.typolimarc` is reported instead of being silently ignored.

## [1.4.0] - 2026-12-07

### Added
- **JavaScript support** (`.js`, `.mjs`, `.cjs`): the texts that are values of object properties - translation dictionaries such as `"hero.title": "Data z vaší váhy"` - are fixed in place, without wrapping them in HTML first. Values are processed like HTML fragments (markup, entities and URLs untouched); keys, code, comments, regular expressions and strings that are not property values are never touched, nor are properties named like code (`selector`, `class`, `href`, `src`, `url`, ...). Escape sequences are kept as written and added non-breaking spaces are written as `\u00a0` / `\u202f`. `node_modules` and `*.min.js` are skipped in recursive runs unless `--include` is given.
- `--auto-detect` recognises a translation file named after its language inside a locale directory (`lang/cs.js`, `locales/en-US.js`, `i18n/de.mjs`).

### Fixed
- Consecutive non-breaking-space prepositions needed several runs to settle (`for the whole` got its second space only on the second run); one run is enough now.

## [1.3.4] - 2026-12-05

### Added
- `--jobs N|auto` / `-j` (and `jobs:` in `.typolimarc`): opt-in parallel processing in worker processes. The default stays sequential; `auto` uses all available CPUs and N is capped at the CPU and file count. Results, messages and `--verbose` statistics are identical to a sequential run and keep input order. A 300-page site (34 MB) went from 28 s to 5.6 s on 10 cores.

### Fixed
- French (`--lang fr`, issue #1): standard numbers such as `IEC 60906-1` are no longer split into thousands groups or given an en dash; the hyphen→en-dash rule between digits is removed for French; ordinals (`1er`, `2e`, `3es`) stay glued to the number; `»` now gets a non-breaking space before it (idempotent); `A / B` slash spacing is left alone (new `punctuation.compact_slash: false`, default `true` for other languages). Thousands grouping is also skipped for digit runs touching a hyphen in all languages.

## [1.3.3] - 2026-11-13

### Changed
- Documentation site (`docs/index.html`) redesigned: Source Serif 4 / Inter / JetBrains Mono fonts, light and dark theme, before/after demo, quote specimen section, filterable language table, copy buttons, and new feature descriptions (`--preserve-format`, Markdown protection, numbers and prices).

### Fixed
- **PHP and template files were corrupted in the default mode.** Every HTML-like file went through a BeautifulSoup parse/serialize round-trip, which turned `<?php ... ?>` into `<!--?php ... ?-->` and wrapped fragments/partials in `<html><body>`. The round-trip is now used only for complete, static `.html`/`.htm` documents; `.php`, `.hbs`, `.liquid`, `.latte`, fragments and anything containing `<?`, `{{` or `{%` are edited in place by the `--preserve-format` tokenizer.
- The `--preserve-format` tokenizer ended a PHP block at the first `>` (`$a > $b`, `->`) and then "fixed" the rest of the PHP code as prose. PHP blocks (also unterminated ones at the end of a file) and CDATA sections are now single tokens.
- `fix_text()` rewrote code-like spans inside prose: template tags (`{{ if eq .Lang "cs" }}`, `{% ... %}`, `{$latte}`), HTML entities (`AT&amp;T` -> `AT&amp; T`), URLs and e-mail addresses (`John.Doe@example.com` -> `John. Doe@...`, French `https ://`). These spans are now taken out before the rules run and restored afterwards.
- The unit rule joined lines (`2020\nByl` -> `2020 Byl`) and split identifiers and ordinals (`H2O` -> `H2 O`, `3D` -> `3 D`, `1st` -> `1 st`).
- Collapsing multiple spaces removed indentation (nested Markdown lists lost their nesting, HTML source lost its layout) and Markdown hard line breaks; bracket/quote cleanup could swallow line breaks. These rules now work within a line and between words only.
- Markdown: inline code, `~~~` fences, link targets and raw HTML tags are protected; frontmatter is no longer cut at a `---` inside a value, and TOML (`+++`) frontmatter is recognised.
- A space before a period was removed even when the period starts a word (`framework .NET` -> `framework. NET`).
- Languages without a `dashes` section (pt) turned every double space into a dash.
- French spacing split times (`10:30` -> `10 :30`); a closing single quote was turned into an apostrophe (`'hello'` -> `'hello’`).
- `fix_text()` raised `NameError` for rules with `numbers.unit_nnbsp: false`.
- `load_rules()` returned the cached dict itself, so `--aggressive` leaked into later loads; the cache also held only one language.
- CLI: `--lang` and the config language are normalized (`CZ`, `en-us`, `cs-CZ`); `.typolimarc` is found from a relative path; a missing path is reported and exits with status 1 (it was silently ignored); a directory without `--recursive` prints a warning; `--recursive` honours `--include` patterns outside the default extensions; `node_modules/*`-style excludes match nested directories; broken rule files no longer end in a traceback; `--verbose` quote/dash statistics were always zero; the `--diff` header was printed twice.
- `<html lang="cs-CZ">` is detected (falls back to the primary subtag); `data-lang` is no longer mistaken for `lang`.
- The "Supported Languages" table on the docs site listed wrong quotes for several languages (English shown as straight `" "`, Polish and Hungarian as `„ “`) and covered only 14 of 34 rule files. It is now generated from `typolima/rules/*.yaml` by `scripts/gen_docs_languages.py`.

### Changed (behaviour)
- Auto-detection order is now HTML `lang` -> filename -> `.typolimarc`, so the config language is the fallback its documentation describes; with `--auto-detect`, `--lang` is used when nothing is detected.
- Without `--in-place`/`--dry-run` the text is written to stdout as-is (unchanged files too, no extra newline) and status messages go to stderr.
- `<textarea>` content is skipped; `make test` runs every file in `tests/`.

## [1.3.2] - 2026-10-29

### Fixed
- The `darwin-amd64` release archive contained an arm64 binary: `make build-bin` ran PyInstaller once with the build host's architecture, and GoReleaser packed that single file into both archives. Intel Macs therefore got an unexecutable binary from Homebrew or a manual download (`bad CPU type in executable`). The standalone binary is now a universal2 Mach-O (x86_64 + arm64), so both archives carry a file that runs natively on either Mac.
- `make build-bin` no longer borrows the dev virtualenv for PyInstaller. It creates `build-venv` from a universal2 CPython (`BUILD_PYTHON`, by default the python.org install at `/usr/local/bin/python3`) and stops with an explanatory error when that interpreter is single-arch, instead of silently producing an arm64-only bundle. PyYAML is installed from source in that venv, because its wheels ship a single architecture only.

## [1.3.1] - 2026-10-29

### Fixed
- Space-insertion rule after a period (`\.([A-Z])` -> `". "`) tore dotted abbreviations apart: `Ph.D.` became `Ph. D.`, `LL.M.` became `LL. M.`, `B.S.` became `B. S.` and `J.A.Komenský` became `J. A. Komenský`. The rule is now a context-aware replacement (`_fix_period_spacing()`) that leaves a period alone when the token in front of it is the head or the tail of a dotted abbreviation. Normal sentence breaks (`končí.Nová věta` -> `končí. Nová věta`) and abbreviations glued to a name (`Ing.Jiří` -> `Ing. Jiří`) still get their space.
- The range rule (`(?<=\d)-(?=\d)`) rewrote the hyphens of ISO dates - `2026-10-29` came out as `2026–10–29`, which silently breaks machine-readable date stamps in article metadata. ISO dates (`YYYY-MM-DD`) are now frozen while the dash rules run and restored afterwards.
- The thousands-separator rule regrouped numbers that are identifiers rather than quantities: an IČO (`IČO: 44361751`) became `44 361 751`, a document number (`č. 86327`) became `86 327`, and a URL/query fragment (`?G=86327`) was regrouped as well. Numbers are now left alone when they follow a label declared in the new per-language `numbers.identifier_labels` list (cs: `IČO`, `IČ`, `DIČ`, `PSČ`, `ID`, `č`, `číslo`, `kód`, `tel`, `fax`, `vs`, `sp. zn`, ...) or when they are part of a URL/query/code token (`/ ? & = _ # @` next to them).
- `fix_text()` accepts an optional `context` argument with the text immediately preceding the processed string. `process_soup()` and `process_html_preserve_format()` fill it in, so an identifier label that lives in a sibling element (`<strong>IČO:</strong> 44361751`) is still recognised - text nodes used to be processed in isolation, which made the label invisible.

### Added
- Tests for period spacing around dotted abbreviations, ISO dates and identifier numbers (`test_period_spacing_keeps_dotted_abbreviations`, `test_iso_dates_keep_hyphens`, `test_identifiers_are_not_thousands_grouped`).
- `numbers.identifier_labels` added to `validate_rules()` (must be a list when present).

### Known issues
- `--preserve-format` (the regex tokenizer) runs the text rules on raw HTML, so an entity can be mistaken for punctuation: `S&amp;P` gets a space after the `;` (`S&amp; P`). The BeautifulSoup path decodes entities first and is not affected - prefer it for HTML with entities.

## [1.3.0] - 2026-07-27

### Added
- `--preserve-format` CLI flag (and matching `preserve_format` `.typolimarc` option) for HTML files. Processes text content only via a lightweight tag/comment/doctype tokenizer instead of round-tripping through BeautifulSoup/lxml, so attribute order, void-element self-closing style, and whitespace/indentation stay byte-for-byte identical outside of the actual typographic changes. Without this flag, `str(BeautifulSoup(...))` re-serializes the whole document as a side effect, burying real typographic fixes in a huge unrelated reformatting diff.

### Fixed
- `test_verbose_short_flag_not_filtered` asserted against `sys.argv` after the test's `finally` block had already restored it to the original value, so the assertion checked stale data and could never actually catch a regression in the `-v`/interpreter-flag filtering logic. Now asserts against the injected argv list itself.
- Add `permissions: contents: read` to GitHub Actions workflow to satisfy CodeQL `actions/missing-workflow-permissions` alerts.
- Markdown processing could merge list items (and the paragraph above them) into a single line. The dash rule's NBSP-aware pattern enhancement rewrote a literal space to `[\s ]`, and `\s` also matches newlines, so it could match the line break right before a `- ` list marker and swallow it. Now restricted to an inline-whitespace class (space/tab/NBSP) that never crosses a line break; same fix applied to the French-style punctuation spacing rules, which had the same issue.
- Nested/indented `- ` list markers (e.g. `  - text`) got their dash rewritten to an en-dash by the same dash rule, since the indentation in front of the marker counted as its "space before" - turning a valid nested bullet into invalid Markdown. `fix_markdown()` now protects leading list markers with a placeholder before running typographic rules, the same way it already protects frontmatter and code blocks.

## [1.2.7] - 2026-06-11

### Added
- Protect frontmatter and code blocks in Markdown files from typographic changes.

## [1.2.6] - 2026-06-02

### Changed
- Replace tqdm progress bar with custom microsecond-aware display.

## [1.2.5] - 2026-06-02

### Fixed
- Disable multiprocessing resource tracker in PyInstaller bundle.

## [1.2.4] - 2026-06-02

### Fixed
- Suppress spurious 'missing --lang' error from PyInstaller subprocesses.

## [1.2.3] - 2026-06-02

### Added
- GitHub funding configuration.

### Fixed
- Add hashlib modules to PyInstaller hidden imports.

## [1.2.2] - 2026-06-02

### Fixed
- Don't filter `-v` (TypoLima `--verbose` short alias).
- Add `array` and `multiprocessing` to PyInstaller hidden imports.

## [1.2.1] - 2026-06-02

### Fixed
- Filter PyInstaller isolation flags from `sys.argv`.

## [1.2.0] - 2026-04-28

### Added
- `--verbose` option with change statistics.
- `.typolimarc` config file support with full documentation and examples.
- `--auto-detect` for language detection from HTML `lang` attribute, filename patterns, or config.
- `--backup` option to create `.bak` files before in-place changes.
- `--include`/`--exclude` file filtering with tests and documentation.
- tqdm progress bar for processing many files.
- YAML schema validation and graceful error handling.
- Documentation website with SEO-friendly landing page.
- GitHub Actions workflow for automated testing.
- GitHub Actions CI badge to README.

### Fixed
- Use `importlib.metadata` for version from installed package.
- Use SPDX license expression instead of deprecated classifier.
- Correct entry point and add `MANIFEST.in` for package data.
- Use GitHub badges instead of missing PyPI data.
- Correct shields.io badge URLs in README.

### Changed
- Use lxml parser and cache rules loading for better performance.

## [1.1.2] - 2026-03-21

### Fixed
- Ensure non-breaking space before non-word symbols (%, °, $).

## [1.1.1] - 2026-03-19

### Fixed
- Prevent URL and hostname splitting by dots.

## [1.1.0] - 2026-03-06

### Added
- Global typographic engine overhaul.

### Fixed
- Call PyInstaller via python module to avoid broken shebang after rename.
- Make build-bin more robust using direct venv paths.

## [1.0.0] - 2026-03-05

### Added
- Initial release of TypoLima v1.0.0.
