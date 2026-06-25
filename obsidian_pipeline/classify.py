from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Tuple

import yaml

_TAXONOMY_PATH = Path.home() / ".local" / "share" / "obsidian-pipeline" / "config" / "taxonomy.yaml"
_VALID_STATUSES = {"seedling", "growing", "evergreen", "archived"}
_DEFAULT_FOLDER = "03-RESOURCES"

_taxonomy: Optional[dict] = None


def _load_taxonomy() -> dict:
    global _taxonomy
    if _taxonomy is None:
        with open(_TAXONOMY_PATH, "r", encoding="utf-8") as f:
            _taxonomy = yaml.safe_load(f)
    return _taxonomy


def get_folders() -> List[str]:
    return _load_taxonomy().get("folders", [])


def get_tags() -> List[str]:
    return _load_taxonomy().get("tags", [])


def get_moc_mappings() -> dict:
    return _load_taxonomy().get("moc_mappings", {})


def validate_folder(folder: str) -> Tuple[str, Optional[str]]:
    """
    Return (validated_folder, warning_or_None).
    Falls back to _DEFAULT_FOLDER if folder not in taxonomy.
    """
    folders = get_folders()
    folder = folder.strip().rstrip("/")
    if folder in folders:
        return folder, None
    # Try prefix match — allow "03-RESOURCES" when taxonomy has "03-RESOURCES/Mathematics"
    for f in folders:
        if f == folder or f.startswith(folder + "/"):
            return folder, None
    warning = f"Invalid folder suggested by LLM: {folder!r}; defaulted to {_DEFAULT_FOLDER}"
    return _DEFAULT_FOLDER, warning


def validate_tags(tags: List[str]) -> Tuple[List[str], List[str], bool]:
    """
    Return (all_tags, unknown_tags, needs_pending_review).
    Known tags pass through; unknown tags are kept but flagged.
    """
    known_set = set(get_tags())
    unknown = [t for t in tags if t not in known_set]
    needs_review = len(unknown) > 0
    return tags, unknown, needs_review


def validate_status(status: str) -> str:
    """Return status if valid, else 'seedling'."""
    if status in _VALID_STATUSES:
        return status
    return "seedling"


def get_moc_for_folder(folder: str) -> Optional[str]:
    """Return the MOC note title for the given folder, or None."""
    mappings = get_moc_mappings()
    for prefix, moc in mappings.items():
        if folder == prefix or folder.startswith(prefix + "/"):
            return moc
    return None
