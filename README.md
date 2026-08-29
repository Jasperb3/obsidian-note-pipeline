# obsidian-note-pipeline

Turn a rough capture — a YouTube link, a web article, an interview transcript, or a one-line idea — into a clean, faithfully-summarised, correctly-filed Obsidian note, using a local LLM.

Drop a stub in Obsidian mobile and a polling watcher enhances it within ~40 seconds; or run the `note` CLI from a terminal for the same result on demand.

---

## Highlights

- **Faithful, two-section notes.** Each note has a `## Source Summary` (what the source actually said — thesis, key points, frameworks, brief quotes, examples, caveats) and a clearly-separated `## My Take` (implications, connections, open questions). Fact and interpretation never blur.
- **Reads real content, never the filename.** Local files (`.txt`, `.md`, `.vtt`, `.srt`) are read and routed by shape — transcript, document, or idea — each with tailored prompting.
- **Multi-pass LLM for quality.** Comprehend → Classify → Synthesize. Small local models do far better at three focused tasks than one mega-prompt.
- **Local-first.** Defaults to [LM Studio](https://lmstudio.ai/) (OpenAI-compatible) with `google/gemma-4-12b-qat`. Ollama and OpenAI are optional backends.
- **Vault-aware classification.** Folder/tag/status validated against a taxonomy whitelist; MOC links added automatically; unknown tags kept but flagged for review.
- **Safe by default.** Interactive runs preview the note and confirm before writing. No placeholder "stub" notes are created for unmatched links unless you opt in.

---

## How it works

```
iPhone Obsidian ─ iCloud sync ─▶ 00-INBOX/ ─▶ watcher.py (systemd) ─┐
                                                                    ├─▶ enhance() ─▶ filed note
terminal ─ note <input> ────────────────────────────────────────────┘
```

`enhance()` is the single entry point that writes to the vault. The pipeline:

1. **Detect & extract** — URL, YouTube, local file, or raw text → content + shape (`transcript` / `document` / `idea`).
2. **Pass A · Comprehend** → faithful `## Source Summary` (plain markdown).
3. **Pass C · Classify** → metadata JSON (title, folder, tags, status, related).
4. **Pass B · Synthesize** → `## My Take` (skipped for trivial ideas).
5. **Validate** folder/tags/status against the taxonomy; add the domain MOC link.
6. **Assemble** frontmatter + H1 + source link + the two sections + Related Notes.
7. **Write** to the resolved folder (with confirmation in interactive mode).

The LLM only ever produces markdown bodies and a small metadata JSON — Python assembles the frontmatter and file.

---

## Requirements

- Python 3.10+
- An LLM backend — one of:
  - **LM Studio** (default) running its local server with a chat model loaded
  - **Ollama** (`--ollama`)
  - **OpenAI** API key (`--gpt`)
- `fabric` or `yt-dlp` for YouTube transcript extraction (optional)
- WSL2 + systemd for the iPhone/iCloud watcher (optional — the CLI works anywhere)

---

## Installation

```bash
git clone https://github.com/Jasperb3/obsidian-note-pipeline.git ~/.local/share/obsidian-pipeline
cd ~/.local/share/obsidian-pipeline
bash scripts/install.sh
```

The installer creates a `.venv`, installs dependencies, symlinks `note` into `~/.local/bin/`, installs the systemd user unit, and seeds your config from `config/config.example.yaml`.

Then edit your config (see below), point `vault_path` at your vault, and you're ready.

---

## Configuration

Config lives at `~/.config/obsidian-pipeline/config.yaml` — **outside** the repo, so your personal paths and hosts are never committed. Start from the template:

```bash
cp config/config.example.yaml ~/.config/obsidian-pipeline/config.yaml
```

Key fields:

```yaml
vault_path: "/path/to/your/obsidian/vault"
default_backend: "lmstudio"        # lmstudio | ollama | openai
owner_name: ""                     # optional; injected into prompts ("the vault owner" if blank)
create_stubs: false                # create placeholder notes for unmatched links

lmstudio:
  endpoint: "http://localhost:1234/v1/chat/completions"
  model: "google/gemma-4-12b-qat"  # change the model here

openai:
  model: "gpt-4.1-mini"
  api_key_env: "OPENAI_API_KEY"    # key read from this env var
  daily_spend_limit_usd: 5.0
```

**Changing the model** is a one-line edit to `lmstudio.model` (or use `note --model <name>` for a single run). List what LM Studio has loaded with `note --list-models`.

> The repo ships sensible, non-personal defaults (`localhost`, placeholder paths). `config/config.yaml` is gitignored so a local copy in the repo dir is never published either.

**Taxonomy.** Folders, tags, and MOC mappings live in `config/taxonomy.yaml`, with a human-readable mirror in `config/vault_style.md` (injected into the classifier prompt). After editing either, run `note --check-taxonomy` to confirm they're in sync. Run `note --lint` any time to check the vault itself for broken `[[wikilinks]]`, ambiguous links, and orphaned notes (read-only — it never modifies files).

---

## CLI usage

```
note [OPTIONS] <INPUT>

INPUT   YouTube URL, web URL, a local file path, quoted text, or omit to read stdin.

Options:
  --gpt              Use OpenAI gpt-4.1-mini
  --ollama           Use Ollama
  --lmstudio         Use LM Studio (default)
  --model NAME       Override the model for this run (any backend)
  --list-models      List models loaded in LM Studio
  --dry-run          Preview the note without writing
  -y, --yes          Skip the write confirmation prompt
  --source TYPE      Force: youtube | url | text | file
  --check-spend      Show today's OpenAI spend
  --check-taxonomy   Check taxonomy.yaml vs vault_style.md for drift
  --lint             Scan vault for broken links, ambiguous links, and orphaned notes
  -v, --verbose      Print the classifier system prompt

Watcher control:
  --start-watcher | --stop-watcher | --status-watcher | --logs-watcher
```

### Examples

```bash
# A local interview transcript
note "/path/to/interview.txt"

# A raw idea (filed as a seedling; no "My Take" section)
note "Volume profile divergence as a breakout filter"

# A web article
note https://www.investopedia.com/terms/m/movingaverage.asp

# A YouTube video (needs fabric or yt-dlp)
note https://www.youtube.com/watch?v=...

# Preview only, no write
note --dry-run "/path/to/notes.md"

# One-off model override
note --model "qwen2.5-7b-instruct" "some idea"
```

---

## Example output

```markdown
---
title: Harnessing AI to Build a Personal Brand
created: '2026-06-25'
modified: '2026-06-25'
source: /path/to/interview.txt
status: growing
tags:
  - media/pr
  - type/interview
  - source/transcript
---

# Harnessing AI to Build a Personal Brand

**Source:** `/path/to/interview.txt`

## Source Summary

### Thesis
...

### Key Points
...

## My Take

### Implications
...

## Related Notes

- [[The Three Stages of Media]]
- [[MAP - Resources and Reference]]
```

---

## The watcher (iPhone → vault)

Write a stub in Obsidian mobile under `00-INBOX/`. The systemd-managed watcher polls every 30s (polling, not inotify — iCloud on `/mnt/c` doesn't fire inotify reliably), enhances each stub, files the result, and archives the original to `00-INBOX/_processed/` (or `_failed/` with an error in frontmatter).

```bash
systemctl --user enable --now obsidian-watcher
note --status-watcher
note --logs-watcher
```

For OpenAI in the daemon, export the key and import it into the user systemd environment:

```zsh
export OPENAI_API_KEY="sk-..."
systemctl --user import-environment OPENAI_API_KEY
```

WSL2 needs systemd enabled (`/etc/wsl.conf` → `[boot]\nsystemd=true`, then `wsl.exe --shutdown`).

---

## Vault folder structure

```
vault/
├── 00-INBOX/{_processed,_failed}
├── 01-TRADING/{Strategies/*,Analysis,Journal}
├── 02-FINANCE/{Investing,Hedging}
├── 03-RESOURCES/{Mathematics,Mindset,Philosophy,Politics,Science,Technology,
│                 History,Psychology,Language-Literature,Media-Communications,
│                 Business,Marketing}
├── 04-PROJECTS/  05-AREAS/  06-ARCHIVE/  07-MAPS/
└── _SYSTEM/pipeline.log
```

---

## Project layout

```
obsidian_pipeline/
├── enhance.py        # core: 3-pass orchestration, the only writer to the vault
├── extractors.py     # detect source type + content kind; YouTube/web/file/text
├── prompts.py        # per-pass prompt builders (comprehend/classify/synthesize)
├── llm.py            # LM Studio / Ollama / OpenAI clients, retry/backoff
├── classify.py       # folder/tag/status validation against taxonomy
├── assemble.py       # frontmatter + two-section body + Related Notes
├── vault_index.py    # fuzzy-match related notes against the vault
├── watcher.py        # systemd polling daemon
├── cli.py            # argparse CLI
├── config.py         # typed config loader (singleton)
└── state.py          # SQLite: inbox dedup + OpenAI spend
config/
├── taxonomy.yaml         # folder/tag/MOC whitelist
├── vault_style.md        # style guide injected into the classifier prompt
├── exemplar_note.md      # one worked example shown to the model
└── config.example.yaml   # config template (copy to ~/.config/...)
```

---

## Running tests

```bash
.venv/bin/pytest tests/ -v
```

---

## Design notes

- **Three-pass LLM, Python assembles markdown.** The model never writes frontmatter; bodies are plain markdown (no JSON-escaped strings), which also avoids escape artifacts.
- **Folder validation is a whitelist.** Invalid picks fall back to `03-RESOURCES/` with a warning.
- **Unknown tags are kept, not dropped** — flagged `pending_review: true`.
- **Inbox stubs are archived, never deleted.**
- **`enhance()` never raises** — it returns `EnhanceResult(success=False, error=...)`.

---

## License

MIT
