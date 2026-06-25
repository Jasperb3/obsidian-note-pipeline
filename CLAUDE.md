# CLAUDE.md — obsidian-pipeline

Project-specific instructions for Claude Code. These override global defaults.

---

## Project overview

Python pipeline that enhances Obsidian notes via LLM (LM Studio default, Ollama and OpenAI optional).
Two entry points share one core `enhance()` function:
- `note` CLI — terminal tool for YouTube URLs, web articles, raw text
- `watcher.py` — systemd polling daemon watching `00-INBOX/` for iPhone-dropped stubs

**Working directory:** `~/.local/share/obsidian-pipeline/`

---

## Running things

```bash
# Run tests
.venv/bin/pytest tests/ -v

# Test enhance standalone (dry-run, uses LM Studio by default)
.venv/bin/python3 -m obsidian_pipeline.enhance --dry-run "test idea"

# Run the CLI (uses LM Studio by default)
note "test idea"
note --dry-run https://example.com/article

# List available LM Studio models / override model
note --list-models
note --model "qwen2.5-7b-instruct" --dry-run "test idea"

# Use Ollama instead
note --ollama --dry-run "test idea"

# Watcher service
note --status-watcher
note --logs-watcher
journalctl --user -u obsidian-watcher -f
```

---

## Architecture

```
cli.py / watcher.py
       ↓
  enhance.py          ← the heart: orchestrates all modules, returns EnhanceResult
       ↓
extractors.py  →  llm.py  →  classify.py  →  assemble.py
                                ↓
                          taxonomy.yaml (config/)
```

**Key invariant:** `enhance()` is the only function that writes to the vault. Nothing else touches the filesystem except logging.

---

## Module responsibilities

| Module | Does |
|---|---|
| `config.py` | Loads `~/.config/obsidian-pipeline/config.yaml` into typed dataclasses. Singleton via `get_config()`. |
| `state.py` | SQLite at `~/.local/state/obsidian-pipeline/state.db`. Two tables: `processed` (inbox dedup) + `openai_spend`. |
| `prompts.py` | Per-pass prompt builders (`build_comprehend_prompt`, `build_synthesize_prompt`, `build_classify_prompt`). Loads `config/vault_style.md` and `config/exemplar_note.md` at import. |
| `extractors.py` | Returns `(content, error)` tuples. fabric → yt-dlp for YouTube; trafilatura for web; `extract_file` for local files. `detect_content_kind` → transcript/document/idea. |
| `llm.py` | `call_llm(system, user, backend, expect_json, model_override)` — LM Studio (default), Ollama, or OpenAI. 3-attempt retry with backoff. |
| `classify.py` | Validates folder/tags/status against `taxonomy.yaml`. Returns warnings, never raises. |
| `assemble.py` | Builds frontmatter + H1 + Source link + `## Source Summary` + `## My Take` + Related Notes. `_normalize_section_body` strips model-emitted dup headers/restarts. `sanitize_filename()`. |
| `enhance.py` | Orchestrates the 3-pass pipeline (Comprehend → Classify → Synthesize). Returns `EnhanceResult`. Never raises on LLM errors. |
| `watcher.py` | Polls inbox every 30s. Archives to `_processed/` on success, `_failed/` on error. SIGTERM-safe. |
| `cli.py` | argparse. All flags from spec. Emoji status output. Watcher control commands. |

---

## Config locations

| What | Path |
|---|---|
| User config | `~/.config/obsidian-pipeline/config.yaml` |
| Taxonomy | `~/.local/share/obsidian-pipeline/config/taxonomy.yaml` |
| Vault style | `~/.local/share/obsidian-pipeline/config/vault_style.md` |
| State DB | `~/.local/state/obsidian-pipeline/state.db` |
| Watcher logs | `~/.local/share/obsidian-pipeline/watcher.stdout.log` |
| Pipeline log | `<vault>/_SYSTEM/pipeline.log` |

---

## Key design decisions

1. **Polling, not inotify** — iCloud on `/mnt/c` doesn't fire inotify events reliably. Poll every 30s.
2. **Three-pass LLM, Python assembles markdown** — Pass A (Comprehend) writes a faithful `## Source Summary`; Pass C (Classify) returns metadata JSON only; Pass B (Synthesize) writes `## My Take`. Bodies are plain markdown (no JSON-escaped body string); the LLM never generates frontmatter. Pass B is skipped for `idea`-kind input.
3. **Folder validation is a whitelist** — invalid LLM picks fall back to `03-RESOURCES/` with a warning.
4. **Unknown tags are kept, not dropped** — `pending_review: true` flags them for user review.
5. **Inbox stubs are archived, never deleted** — `_processed/` for success, `_failed/` for errors.
6. **`enhance()` never raises** — always returns `EnhanceResult(success=False, error=...)` on failure.
7. **Local files are read, not echoed** — a path argument is detected (`file`/`missing_file`) and its contents extracted; never send the filename to the LLM as content.
8. **No hallucinated stubs by default** — unmatched related notes stay as unresolved wikilinks unless `create_stubs: true` in config.

---

## Testing

Tests are in `tests/`. Run with `.venv/bin/pytest tests/ -v`.

- `test_classify.py` — folder/tag/status validation, MOC mapping
- `test_assemble.py` — note assembly, two-section body, header normalization, sanitize_filename
- `test_extractors.py` — source type detection (incl. file/missing_file), extraction, content-kind
- `test_enhance.py` — multi-pass orchestration, two-section output, input guards, missing-file error

**When mocking LLM responses**, `enhance()` now calls `call_llm` multiple times, so use
`side_effect` (one entry per pass). Comprehend/Synthesize return a markdown **string** in
`content`; Classify returns a **dict**:
```python
from unittest.mock import patch

def _r(content):  # one call_llm result
    return {"content": content, "tokens_in": 0, "tokens_out": 0}

# transcript/document: 3 passes (Comprehend, Classify, Synthesize)
# idea: 2 passes (Comprehend, Classify — Synthesize skipped)
side = [
    _r("### Thesis\n\n..."),                                  # Pass A
    _r({"title": "...", "folder": "...", "tags": [...], "status": "growing",
        "aliases": [], "related": [...]}),                    # Pass C
    _r("### Implications\n\n..."),                            # Pass B
]
with patch("obsidian_pipeline.llm.call_llm", side_effect=side):
    result = enhance("some input", dry_run=True)
```

---

## Taxonomy maintenance

After editing `config/taxonomy.yaml` or `config/vault_style.md`:
```bash
note --check-taxonomy   # detects drift between the two files
```

Tags not in taxonomy are allowed but flagged with `pending_review: true` in frontmatter.
Folders not in taxonomy fall back to `03-RESOURCES/` with a warning in frontmatter.

---

## Dependency notes

- `python-frontmatter` — used for reading inbox stubs (strip existing frontmatter) and writing failed stubs
- `trafilatura` — web extraction; returns `None` on failure, handled in `extract_web()`
- `fabric -y <url>` — YouTube transcript extraction; yt-dlp is the fallback
- `lmstudio` — SDK for model management (list downloaded models via `--list-models`)
- `requests` — all HTTP calls to LM Studio, Ollama, and OpenAI
- `PyYAML` — taxonomy.yaml loading

No async, no threading. Single-threaded, serial processing by design.

---

## Systemd service

The watcher runs as a systemd user unit. Key env vars:
- `PYTHONUNBUFFERED=1` — ensures logs flush immediately
- `PYTHONPATH=~/.local/share/obsidian-pipeline` — allows `-m obsidian_pipeline.watcher`

To pick up code changes: `systemctl --user restart obsidian-watcher`
