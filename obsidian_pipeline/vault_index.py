from __future__ import annotations

import logging
import re
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import frontmatter

logger = logging.getLogger(__name__)

# Folders to skip when building the vault index
_SKIP_PREFIXES = {"_SYSTEM", "_processed", "_failed", "00-INBOX"}

VaultIndex = Dict[str, Tuple[str, Path]]  # normalised_title → (exact_title, path)
MultiVaultIndex = Dict[str, List[Tuple[str, Path]]]  # normalised_title → [(exact_title, path), ...]


def _normalise(s: str) -> str:
    """Lowercase and strip non-alphanumeric for fuzzy comparison."""
    return re.sub(r"[^\w\s]", "", s, flags=re.UNICODE).lower()


def build_index(vault_path: Path) -> VaultIndex:
    """
    Walk vault_path and return a mapping of normalised title → (exact_title, path)
    for every .md file not inside a system folder.
    """
    index: VaultIndex = {}
    for md_file in vault_path.rglob("*.md"):
        try:
            rel = md_file.relative_to(vault_path)
        except ValueError:
            continue
        top = rel.parts[0] if rel.parts else ""
        if top in _SKIP_PREFIXES:
            continue
        exact_title = _extract_title(md_file)
        norm = _normalise(exact_title)
        if norm:
            if norm in index:
                logger.warning("Duplicate normalised title %r — %s shadows %s", norm, md_file, index[norm][1])
            index[norm] = (exact_title, md_file)
    return index


def build_multi_index(vault_path: Path) -> MultiVaultIndex:
    """
    Like build_index(), but keeps every note matching a normalised title
    instead of the last one seen. Used for ambiguous-link detection.
    """
    index: MultiVaultIndex = {}
    for md_file in vault_path.rglob("*.md"):
        try:
            rel = md_file.relative_to(vault_path)
        except ValueError:
            continue
        top = rel.parts[0] if rel.parts else ""
        if top in _SKIP_PREFIXES:
            continue
        exact_title = _extract_title(md_file)
        norm = _normalise(exact_title)
        if norm:
            index.setdefault(norm, []).append((exact_title, md_file))
    return index


def _extract_title(path: Path) -> str:
    """Read frontmatter title; fall back to file stem."""
    try:
        post = frontmatter.load(str(path))
        fm_title = post.metadata.get("title", "")
        if fm_title and isinstance(fm_title, str):
            return fm_title.strip()
    except Exception:
        pass
    return path.stem


def resolve_related(
    suggestions: List[str],
    index: VaultIndex,
    threshold: float = 0.6,
) -> Tuple[List[str], List[str]]:
    """
    Match each suggested title against the vault index.

    Returns:
        resolved_titles: list of exact vault titles (or original if no match, to be stubbed)
        stubs_needed: subset of resolved_titles that have no match and need a stub created
    """
    resolved: List[str] = []
    stubs_needed: List[str] = []

    for suggestion in suggestions:
        norm_suggestion = _normalise(suggestion)
        best_ratio = 0.0
        best_title: Optional[str] = None

        for norm_existing, (exact_title, _) in index.items():
            ratio = SequenceMatcher(None, norm_suggestion, norm_existing).ratio()
            if ratio > best_ratio:
                best_ratio = ratio
                best_title = exact_title

        if best_ratio >= threshold and best_title is not None:
            resolved.append(best_title)
        else:
            resolved.append(suggestion)
            stubs_needed.append(suggestion)

    return resolved, stubs_needed


def create_stub(vault_path: Path, title: str) -> Path:
    """
    Create a minimal seedling stub note in 03-RESOURCES/.
    Idempotent — returns the path without overwriting if it already exists.
    """
    from obsidian_pipeline.assemble import sanitize_filename

    safe_name = sanitize_filename(title)
    stub_dir = vault_path / "03-RESOURCES"
    stub_dir.mkdir(parents=True, exist_ok=True)
    stub_path = stub_dir / f"{safe_name}.md"

    if stub_path.exists():
        return stub_path

    today = date.today().isoformat()
    meta = {
        "title": title,
        "created": today,
        "modified": today,
        "tags": [],
        "status": "seedling",
        "stub": True,
    }
    post = frontmatter.Post(
        "*Stub note — created as a related-note placeholder. Expand with content.*",
        **meta,
    )
    content = f"{frontmatter.dumps(post)}\n"
    stub_path.write_text(content, encoding="utf-8", newline="\n")
    return stub_path
