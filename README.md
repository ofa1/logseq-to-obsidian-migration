# Logseq to Obsidian Migration Tool

A Python script to migrate your Logseq graph to Obsidian format with enhanced features and robust error handling.

## Features

- **Frontmatter Conversion**: Adds YAML frontmatter with dates and titles
- **Journal Renaming**: Converts journal files from `YYYY_MM_DD.md` to `YYYY-MM-DD.md` format
- **Status Tags**: Converts Logseq task status to Obsidian-compatible format
- **Property Stripping**: Removes Logseq-specific properties
- **Block References**: Converts Logseq block references to Obsidian format
- **Filename Decoding**: URL-decodes stems like `1%3A1 with Kris.md` → `1-1 with Kris.md` and rewrites link references
- **Namespace Folders**: Converts `knowledge___BullMQ Patterns.md` → `knowledge/BullMQ Patterns.md`
- **Natural Date Links**: Rewrites `[[Oct 7th, 2025]]` → `[[2025-10-07]]`
- **Hashtag Pagerefs**: Choose how `#[[Page Name]]` is converted (slug, wikilink, literal, slug-no-spaces)
- **Asset Relocation**: Move `assets/` → custom attachments folder and rewrite `../assets/` refs
- **Whiteboard Archival**: Move `.edn` whiteboards out of the Obsidian file tree
- **Migration Report**: Emit `MIGRATION-REPORT.md` with a summary and any Logseq-only features that need manual follow-up (`{{query}}`, `{{embed}}`, `{{renderer}}`)
- **Error Handling**: Robust YAML parsing with graceful error handling
- **Dry Run Support**: Test migrations before applying changes

## Installation

1. Clone this repository:
```bash
git clone https://github.com/yourusername/logseq-to-obsidian-migration.git
cd logseq-to-obsidian-migration
```

2. Create a virtual environment:
```bash
python3 -m venv logseq_env
source logseq_env/bin/activate  # On Windows: logseq_env\Scripts\activate
```

3. Install dependencies:
```bash
pip install pyyaml
```

## Usage

### Basic Migration
```bash
python3 logseq_to_obsidian.py --src /path/to/logseq/graph --out /path/to/obsidian/vault \
  --frontmatter --status-tags --strip-properties --rename-journals
```

### Recommended Full Migration

Turn on every non-destructive option and emit a report:

```bash
python3 logseq_to_obsidian.py --src /path/to/logseq/graph --out /path/to/obsidian/vault \
  --rename-journals \
  --frontmatter --status-tags --strip-properties \
  --decode-filenames \
  --namespace-to-folders \
  --convert-natural-dates \
  --hashtag-pagerefs=wikilink \
  --assets-dir=attachments \
  --archive-whiteboards \
  --write-report
```

### Dry Run (Test First)
```bash
python3 logseq_to_obsidian.py --src /path/to/logseq/graph --out /path/to/obsidian/vault \
  --frontmatter --status-tags --strip-properties --rename-journals --dry-run
```

### Options

**Required / core:**
- `--src`: Source Logseq graph directory (required)
- `--out`: Output Obsidian vault directory (optional, defaults to in-place conversion)
- `--dry-run`: Test the migration without making changes

**Content transforms (original):**
- `--frontmatter`: Add YAML frontmatter to files
- `--status-tags`: Convert task status to tags (`TODO`/`DONE` → checkboxes with `#status/*` tags)
- `--strip-properties`: Remove Logseq `key:: value` properties after extracting them
- `--rename-journals`: Rename journal files from `YYYY_MM_DD.md` to `YYYY-MM-DD.md`

**Filename / structure transforms:**
- `--decode-filenames`: URL-decode Logseq filename stems and rewrite matching `[[...]]` / `#[[...]]` references. `1%3A1 with Kris.md` → `1-1 with Kris.md`.
- `--namespace-to-folders`: Split `A___B___C.md` into `A/B/C.md` (real folders) and rewrite references.

**Link transforms:**
- `--convert-natural-dates`: Rewrite `[[Oct 7th, 2025]]` → `[[2025-10-07]]`.
- `--hashtag-pagerefs={slug,wikilink,literal,slug-no-spaces}` (default `slug`): Choose how `#[[Page Name]]` is converted.
  - `slug` (legacy, lossy): `#[[Smart Pricing]]` → `#smart-pricing`
  - `wikilink` (recommended when `#[[X]]` mostly meant "page reference"): `#[[Smart Pricing]]` → `[[Smart Pricing]]`
  - `literal`: keep `#[[Smart Pricing]]` verbatim (Obsidian 1.4+ supports this)
  - `slug-no-spaces`: `#[[Smart Pricing]]` → `#Smart-Pricing` (preserves capitalization)

**Asset handling:**
- `--assets-dir=NAME` (e.g. `attachments`): Move `assets/` to this directory and rewrite `../assets/` references.
- `--archive-whiteboards`: Move `whiteboards/` (Logseq `.edn` files) to `_archive/whiteboards/`.

**Reporting:**
- `--write-report`: Emit `MIGRATION-REPORT.md` in the output directory summarizing flags, counts, and any `{{query}}` / `{{embed}}` / `{{renderer}}` occurrences that need manual follow-up.

## What Gets Converted

### Task Status
- `TODO` → `[ ]` with `#status/todo` tag
- `DOING` → `[ ]` with `#status/doing` tag
- `DONE` → `[x]` with `#status/done` tag
- `LATER` → `[ ]` with `#status/later` tag
- `WAITING` → `[ ]` with `#status/waiting` tag

### Journal Files
- `2023_09_04.md` → `2023-09-04.md`

### Block References
- `((uuid))` → `[[page-title#^uuid]]`

### Tags
- `#[[Tag With Spaces]]` → `#tag-with-spaces`

### Date Links
- `[[2023_09_04]]` → `[[2023-09-04]]`
- `[[Oct 7th, 2025]]` → `[[2025-10-07]]` (with `--convert-natural-dates`)

### Filenames
- `1%3A1 with Kris.md` → `1-1 with Kris.md` (with `--decode-filenames`)
- `knowledge___BullMQ Patterns.md` → `knowledge/BullMQ Patterns.md` (with `--namespace-to-folders`)

### Assets
- `assets/image.png` → `attachments/image.png` (with `--assets-dir=attachments`)
- `![alt](../assets/image.png)` → `![alt](attachments/image.png)`

## Example Output

**Before (Logseq):**
```markdown
- TODO Complete project proposal
- DONE Review documentation
tags:: project, work
```

**After (Obsidian):**
```markdown
---
tags: [project, work]
date: '2023-09-04'
---

- [ ] Complete project proposal #status/todo
- [x] Review documentation #status/done
```

## Requirements

- Python 3.6+
- PyYAML

## License

MIT License - see LICENSE file for details.

## Contributing

Contributions are welcome! Please feel free to submit a Pull Request.
