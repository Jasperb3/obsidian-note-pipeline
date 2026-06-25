from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from . import assemble, classify, extractors, llm, prompts, state, vault_index
from .config import get_config

logger = logging.getLogger(__name__)

MIN_CONTENT_CHARS = 200


@dataclass
class EnhanceResult:
    success: bool
    note_path: Optional[Path] = None
    note_content: str = ""
    folder: str = ""
    tags: List[str] = field(default_factory=list)
    title: str = ""
    warnings: List[str] = field(default_factory=list)
    error: Optional[str] = None
    tokens_used: Optional[Dict[str, int]] = None


def enhance(
    raw_input: str,
    source_hint: Optional[str] = None,
    backend: str = "lmstudio",
    dry_run: bool = False,
    model_override: Optional[str] = None,
    confirm=None,
) -> EnhanceResult:
    """Enhance raw input into a vault note.

    confirm: optional callable(note_content, note_path) -> bool. When provided
    (interactive CLI), it is called after assembly; returning False aborts the
    write and the note is not committed to the vault.
    """
    config = get_config()
    warnings: List[str] = []
    today_iso = date.today().isoformat()

    # 1. Detect input type
    source_type = source_hint or extractors.detect_source_type(raw_input)

    # 2. Extract content
    content, extract_error = _extract(raw_input, source_type)
    if extract_error:
        return EnhanceResult(success=False, error=extract_error)

    # 2b. Determine content shape + provenance
    content_kind = _content_kind(source_type, content)
    source_line, source_value = _source_provenance(source_type, raw_input)

    # 2c. Input sanity guard — never produce a confident note from near-empty input
    if content_kind != "idea" and len(content.strip()) < MIN_CONTENT_CHARS:
        warnings.append("Source content is unusually short; note flagged for review")

    # 3. Check OpenAI spend limit (before any call)
    if backend == "openai":
        spend = state.get_todays_spend()
        limit = config.openai.daily_spend_limit_usd
        if spend["spend_usd"] >= limit:
            return EnhanceResult(
                success=False,
                error=f"Daily OpenAI spend limit reached (${limit:.2f}). Try again tomorrow or use --ollama.",
            )

    # 4-5. Multi-pass LLM: Comprehend -> Classify -> Synthesize
    tokens = {"input": 0, "output": 0}
    try:
        # Pass A — faithful digest ("Source Summary")
        sys_a, usr_a = prompts.build_comprehend_prompt(content_kind, content, today_iso)
        ra = llm.call_llm(sys_a, usr_a, backend=backend, expect_json=False,
                          model_override=model_override)
        summary_md = ra["content"]
        _accumulate(tokens, ra)

        # Pass C — classification metadata (JSON)
        sys_c, usr_c = prompts.build_classify_prompt(content_kind, summary_md, source_hint=source_value)
        rc = llm.call_llm(sys_c, usr_c, backend=backend, expect_json=True,
                          model_override=model_override)
        llm_json = rc["content"]
        _accumulate(tokens, rc)

        title = llm_json.get("title", "Untitled")

        # Pass B — interpretive layer ("My Take"); skipped for trivial ideas
        take_md = ""
        if content_kind != "idea":
            sys_b, usr_b = prompts.build_synthesize_prompt(title, summary_md)
            rb = llm.call_llm(sys_b, usr_b, backend=backend, expect_json=False,
                              model_override=model_override)
            take_md = rb["content"]
            _accumulate(tokens, rb)
    except RuntimeError as e:
        return EnhanceResult(success=False, error=str(e))

    tokens_used = None
    if backend == "openai":
        tokens_used = {"input": tokens["input"], "output": tokens["output"]}

    # 6. Record OpenAI spend
    if backend == "openai" and tokens_used:
        cost = (
            tokens_used["input"] / 1_000_000 * config.openai.input_per_1m_tokens
            + tokens_used["output"] / 1_000_000 * config.openai.output_per_1m_tokens
        )
        state.record_openai_call(tokens_used["input"], tokens_used["output"], cost)

    # 7. Validate
    folder_raw = llm_json.get("folder", "03-RESOURCES")
    tags_raw = llm_json.get("tags", [])
    status_raw = llm_json.get("status", "seedling")

    folder, folder_warning = classify.validate_folder(folder_raw)
    if folder_warning:
        warnings.append(folder_warning)

    all_tags, unknown_tags, needs_pending_review = classify.validate_tags(tags_raw)
    if unknown_tags:
        warnings.append(f"Proposed tags not in taxonomy: {unknown_tags}")

    status = classify.validate_status(status_raw)
    if status != status_raw:
        warnings.append(f"Invalid status {status_raw!r}; defaulted to 'seedling'")

    # MOC link
    moc_title = classify.get_moc_for_folder(folder)
    if folder.startswith(("04-PROJECTS", "05-AREAS")):
        related = llm_json.get("related", [])
        has_moc = any("MAP" in r for r in related)
        if not has_moc:
            warnings.append("No MOC link inferred for PROJECTS/AREAS note")

    validated = {
        "folder": folder,
        "tags": all_tags,
        "unknown_tags": unknown_tags,
        "status": status,
        "needs_pending_review": needs_pending_review,
    }

    # 7.5. Resolve related notes against vault. Unmatched titles stay as plain
    # (unresolved) wikilinks unless create_stubs is enabled, to avoid polluting
    # the vault with placeholder notes for hallucinated suggestions.
    related_raw = llm_json.get("related", [])
    create_stubs = getattr(config, "create_stubs", False)
    try:
        idx = vault_index.build_index(config.vault_path)
        resolved_related, stubs_needed = vault_index.resolve_related(related_raw, idx)
        if create_stubs and stubs_needed and not dry_run:
            for stub_title in stubs_needed:
                vault_index.create_stub(config.vault_path, stub_title)
            # Stubs are stored under sanitized filenames; wikilinks must match
            stubs_set = set(stubs_needed)
            resolved_related = [
                assemble.sanitize_filename(t) if t in stubs_set else t
                for t in resolved_related
            ]
        llm_json = {**llm_json, "related": resolved_related}
    except Exception as exc:
        warnings.append(f"Related-note resolution failed ({exc}); using raw LLM suggestions")

    # 8. Assemble note
    note_content = assemble.assemble_note(
        classify_response=llm_json,
        validated=validated,
        warnings=warnings,
        summary_md=summary_md,
        take_md=take_md,
        source_line=source_line,
        source_value=source_value,
        moc_title=moc_title,
    )

    title = llm_json.get("title", "Untitled")
    safe_title = assemble.sanitize_filename(title)

    # 9. Resolve filename collision
    if not dry_run:
        note_path, collision_error = _resolve_path(config.vault_path, folder, safe_title)
        if collision_error:
            return EnhanceResult(success=False, error=collision_error)
    else:
        note_path = config.vault_path / folder / f"{safe_title}.md"

    # 9.5 Optional confirmation before any write (interactive CLI)
    if not dry_run and confirm is not None and not confirm(note_content, note_path):
        return EnhanceResult(
            success=True, note_path=None, note_content=note_content,
            folder=folder, tags=all_tags, title=title,
            warnings=warnings + ["Cancelled — note not written"],
            tokens_used=tokens_used,
        )

    # 10. Write to vault
    if not dry_run:
        note_path.parent.mkdir(parents=True, exist_ok=True)
        note_path.write_text(note_content, encoding="utf-8", newline="\n")
        note_path.touch()  # update mtime

    # 11. Log
    _log(config, source_type, backend, title, folder, all_tags, warnings, tokens_used)

    return EnhanceResult(
        success=True,
        note_path=note_path,
        note_content=note_content,
        folder=folder,
        tags=all_tags,
        title=title,
        warnings=warnings,
        tokens_used=tokens_used,
    )


def _extract(raw_input: str, source_type: str):
    if source_type == "youtube":
        return extractors.extract_youtube(raw_input)
    elif source_type == "url":
        return extractors.extract_web(raw_input)
    elif source_type == "inbox_file":
        return extractors.extract_inbox_file(raw_input)
    elif source_type == "file":
        return extractors.extract_file(raw_input)
    elif source_type == "missing_file":
        return None, f"File not found: {raw_input}"
    else:
        return extractors.extract_text(raw_input)


def _content_kind(source_type: str, content: str) -> str:
    """Map source type + content shape to a prompt-framing kind."""
    if source_type == "youtube":
        return "transcript"
    if source_type == "url":
        return "document"
    return extractors.detect_content_kind(content)


def _source_provenance(source_type: str, raw_input: str):
    """Return (source_line, source_value) for the note body and frontmatter."""
    if source_type == "youtube":
        return f"**Source:** [YouTube]({raw_input})", raw_input
    if source_type == "url":
        from urllib.parse import urlparse
        domain = urlparse(raw_input).netloc or raw_input
        return f"**Source:** [{domain}]({raw_input})", raw_input
    if source_type == "file":
        return f"**Source:** `{raw_input}`", raw_input
    return "", ""


def _accumulate(tokens: Dict[str, int], result: Dict) -> None:
    tokens["input"] += result.get("tokens_in", 0)
    tokens["output"] += result.get("tokens_out", 0)


def _resolve_path(vault_path: Path, folder: str, safe_title: str):
    base = vault_path / folder / f"{safe_title}.md"
    if not base.exists():
        return base, None
    for i in range(2, 11):
        candidate = vault_path / folder / f"{safe_title} - {i}.md"
        if not candidate.exists():
            return candidate, None
    return None, f"Could not resolve filename collision for '{safe_title}' after 10 attempts"


def _log(config, source_type, backend, title, folder, tags, warnings, tokens_used):
    try:
        log_path = config.log_path
        log_path.parent.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        tokens_str = ""
        cost_str = ""
        if tokens_used and backend == "openai":
            ti, to = tokens_used["input"], tokens_used["output"]
            cost = (
                ti / 1_000_000 * config.openai.input_per_1m_tokens
                + to / 1_000_000 * config.openai.output_per_1m_tokens
            )
            tokens_str = f" tokens_in={ti} tokens_out={to}"
            cost_str = f" cost_usd={cost:.6f}"
        line = (
            f"[{ts}] source={source_type} backend={backend} "
            f'title="{title}" folder={folder} tags={tags} '
            f"warnings={len(warnings)}{tokens_str}{cost_str}\n"
        )
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(line)
    except Exception:
        pass  # Logging failures must never crash the pipeline


if __name__ == "__main__":
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="Enhance a note (standalone test)")
    parser.add_argument("input", nargs="?", help="Raw text, URL, or file path")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--backend", default="lmstudio")
    args = parser.parse_args()

    raw = args.input or sys.stdin.read()
    result = enhance(raw, backend=args.backend, dry_run=args.dry_run)
    if result.success:
        print(result.note_content)
        if not args.dry_run:
            print(f"\n✅ Written to: {result.note_path}", file=sys.stderr)
    else:
        print(f"❌ {result.error}", file=sys.stderr)
        sys.exit(1)
