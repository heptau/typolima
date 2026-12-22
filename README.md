# TypoLima – Simple typographic fixer for HTML / text files

[![License](https://img.shields.io/badge/License-MIT-green)](LICENSE)
[![Tests](https://img.shields.io/badge/Tests-34%20passed-brightgreen)](https://github.com/heptau/typolima/actions)
[![CI](https://github.com/heptau/typolima/actions/workflows/test.yml/badge.svg)](https://github.com/heptau/typolima/actions)
[![Release](https://img.shields.io/github/v/tag/heptau/typolima?label=Release)](https://github.com/heptau/typolima/releases)

**TypoLima** is a tiny, conservative command-line tool that fixes common typographic issues in HTML, PHP, Hugo templates and plain text files according to language-specific rules.

> **Why the name?** *TypoLima* combines "Typo" with the Latin word **lima** (file/polish), which was used by classical authors to describe the final, meticulous polishing of a literary work (*labor limae*).

It only touches **text content** (never tags, attributes, scripts, style blocks, Hugo `{{ }}` shortcodes etc.) and prefers to do **nothing** rather than risk breaking something.

## Features

- Smart curly quotes („ “ for cs, « » for fr, etc.)
- Non-breaking spaces after single-letter prepositions (cs, de, fr …)
- NBSP before units (5&nbsp;kg, 20&nbsp;%)
- Intelligent dashes (en-dash `–` for ranges `10–20`, or parenthetical thoughts with NBSP)
- Common abbreviations (cs: `s. r. o.`, `tj.`, `tzn.`)
- Automatic units & symbols: `m2` → `m²`, `cm3` → `cm³`
- Smart prices: `100,-` → `100,–`
- Correct thousands / decimal separators per language
- Spaces around punctuation (especially French style: ? ! : ;)
- Aggressive mode: `(c)` → `©`, `+-` → `±`, `->` → `→` etc.
- Very conservative – skips uncertain cases
- Works on HTML, PHP, Hugo templates, Markdown, JavaScript translation files …

## Supported languages (33+ languages)

**European:** cs, sk, pl, en (en-US, en-GB), de, fr, it, es, pt (pt-PT, pt-BR), nl, hu, ro, bg, uk, ru, el, fi, sv, no, da, hr, sl, et, ca

**Other:** tr, vi, id, tl (Tagalog), sw (Swahili), eo (Esperanto)

Run `typolima --lang cs` (use any supported code) to process files.

## Installation

**Option A – via Homebrew (Recommended for macOS)**  
If you use Homebrew, you can install TypoLima directly from the heptau tap:

```bash
brew install heptau/tap/typolima
```

**Option B – via pip (from GitHub)**
```bash
pip install git+https://github.com/heptau/typolima.git
```

**Option C – From source**
```bash
git clone https://github.com/heptau/typolima.git
cd typolima
pip install .
```

## Usage

```bash
typolima --help

# Basic usage
typolima article.html --lang cs --in-place

# Show what would change (very useful!)
typolima public/**/*.html --lang fr --dry-run --diff

# Process whole Hugo output
typolima public/ --lang cs --recursive --in-place

# More aggressive mode (convert (c) to ©, +- to ± etc.)
typolima text.md --lang en --aggressive

# Include only specific file types
typolima content/ --lang cs --recursive --include "*.html" --include "*.md"

# Exclude certain files (e.g., partials, includes)
typolima public/ --lang de --recursive --exclude "_*"

# Combine include and exclude
typolima site/ --lang fr --recursive --include "*.html" --exclude "*.min.html"

# With backup (creates .bak files, never overwrites an existing one)
typolima *.html --lang cs --in-place --backup

# Auto-detect language from HTML lang attribute, filename, or .typolimarc
typolima site/ --recursive --auto-detect

# Show detailed statistics about changes (quotes, dashes, NBSP count)
typolima site/ --lang cs --verbose

# HTML only: edit text content without re-serializing the document, so
# attribute order, self-closing style, and whitespace stay byte-for-byte
# identical outside of the actual typographic changes
typolima site/ --lang cs --recursive --in-place --preserve-format
```

## Hugo integration example (package.json)
```json
{
  "scripts": {
    "postbuild": "typolima public/**/*.html --lang cs --in-place"
  }
}
```

## JavaScript translation files

`.js`, `.mjs` and `.cjs` files are supported for the common case of UI texts and translation dictionaries:

```js
window.APP_TRANSLATIONS.cs = {
	"hero.title": "Data z vaší váhy zůstávají u vás",
	"status.text": "<strong>Stav:</strong> pro macOS a Windows",
};
```

```bash
typolima docs/lang/ --recursive --auto-detect --in-place
```

- Only **string values of object properties** (`"key": "text"`, `key: 'text'`, `` key: `text` ``) are fixed. Keys, code, comments, regular expressions and every other string (selectors, URLs, `import` paths, comparisons, array items) are never touched. Properties named like code (`selector`, `class`, `href`, `src`, `url`, `path`, `id`, `type`, `pattern`, …) are skipped too.
- A value is treated as an HTML fragment, just like an HTML file: tags and attributes stay as they are, only the text between them is fixed, and `&entities;` and URLs are left alone.
- Escape sequences (`\n`, `\u00e1`, `<\/script>`) are kept as written. Non-breaking spaces are written as `\u00a0` / `\u202f`, so they stay visible in the source, and a string that needs no change is not touched at all.
- The language is detected from the file name when it follows `name.cs.js` or when the file is named after the language in a locale directory (`lang/cs.js`, `locales/en-US.js`, `i18n/de.mjs`); otherwise use `--lang` or `.typolimarc`.
- Recursive runs skip `node_modules` and `*.min.js` unless you pass `--include`.

## How conservative is it?

- Only replaces obvious straight quotes → curly
- NBSP after prepositions only when very clear context
- Skips anything inside <code>, <pre>, <script>, {{ … }}, <?php … ?>
- In JavaScript only the string values of object properties are touched, never code
- `--dry-run --diff` always shows colorful diff first
- `--preserve-format` skips BeautifulSoup's HTML re-serialization (which
  otherwise reflows the whole document as a side effect) so only real
  typographic text changes show up in the diff

## Configuration

### Language-specific options
- `--lang cs` – Czech
- `--lang en` – English (default)
- `--lang en-US` / `--lang en-GB` – US/UK English variants
- `--lang pt-BR` / `--lang pt-PT` – Portuguese variants
- See `--help` for full list

### Common use cases
```bash
# Process multiple file types
typolima content/ --lang cs --recursive --dry-run

# Fix specific extensions only
typolima site/*.html site/*.php --lang de --in-place

# Show detailed diff before applying
typolima public/ --lang fr --diff --dry-run

# Include only specific file patterns (glob)
typolima site/ --lang cs --recursive --include "*.html"

# Exclude files matching pattern
typolima public/ --lang de --recursive --exclude "_*"

# Create backup before in-place changes
typolima site/ --lang cs --in-place --backup

# Auto-detect language from HTML lang attribute, filename pattern, or .typolimarc
typolima site/ --recursive --auto-detect
```

### Config File

Create a `.typolimarc` file in your project root for default settings:

```yaml
language: cs
recursive: true
exclude:
  - "_*"
  - "*.min.*"
```

Example file: [`.typolimarc.example`](.typolimarc.example)

## Troubleshooting

**"Error: missing dependencies"**
```bash
pip install beautifulsoup4 lxml pyyaml 'soupsieve>=4.0.0'
```

**"Rules file not found"**
Make sure you're using a valid language code from the supported list.

**File not changing?**
- Use `--dry-run --diff` to see what would be changed
- Check if file has proper UTF-8 encoding
- Ensure text contains patterns matching the language rules

**Performance issues with many files?**
Use `--recursive` flag which enables caching and optimizations.

## More Information

- **Contributing**: Please see [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines on how to add new languages or report issues.
- **License**: This project is licensed under the [MIT License](LICENSE).
