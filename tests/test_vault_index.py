from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from obsidian_pipeline.vault_index import (
    _normalise,
    build_index,
    build_multi_index,
    create_stub,
    resolve_related,
)


def _write_note(root: Path, rel_path: str, title: str) -> Path:
    p = root / rel_path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        f"---\ntitle: {title}\n---\n\n# {title}\n\nBody.\n",
        encoding="utf-8",
    )
    return p


# --- _normalise ---

def test_normalise_lowercases():
    assert _normalise("Hello World") == "hello world"


def test_normalise_strips_punctuation():
    assert _normalise("Rise & Fall!") == "rise  fall"


# --- build_index ---

def test_build_multi_index_keeps_all_matches_for_duplicate_basenames():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_note(root, "01-TRADING/Overview.md", "Overview")
        _write_note(root, "02-FINANCE/Overview.md", "Overview")
        index = build_multi_index(root)
        assert len(index[_normalise("Overview")]) == 2


def test_build_multi_index_skips_system_folders():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_note(root, "_SYSTEM/pipeline.log.md", "Pipeline Log")
        _write_note(root, "_processed/old.md", "Old Note")
        index = build_multi_index(root)
        assert len(index) == 0


def test_build_index_finds_notes():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_note(root, "03-RESOURCES/Stoicism.md", "Stoicism")
        _write_note(root, "01-TRADING/Momentum.md", "Momentum Strategy")
        index = build_index(root)
        assert _normalise("Stoicism") in index
        assert _normalise("Momentum Strategy") in index


def test_build_index_skips_system_folders():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_note(root, "_SYSTEM/pipeline.log.md", "Pipeline Log")
        _write_note(root, "_processed/old.md", "Old Note")
        index = build_index(root)
        assert len(index) == 0


def test_build_index_uses_frontmatter_title_over_stem():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        p = root / "03-RESOURCES" / "stoicism-summary.md"
        p.parent.mkdir(parents=True)
        p.write_text("---\ntitle: Stoicism Summary\n---\n\n# Stoicism Summary\n", encoding="utf-8")
        index = build_index(root)
        norm = _normalise("Stoicism Summary")
        assert norm in index
        exact_title, _ = index[norm]
        assert exact_title == "Stoicism Summary"


def test_build_index_falls_back_to_stem_if_no_frontmatter():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        p = root / "03-RESOURCES" / "My Note.md"
        p.parent.mkdir(parents=True)
        p.write_text("No frontmatter here.\n", encoding="utf-8")
        index = build_index(root)
        norm = _normalise("My Note")
        assert norm in index
        exact_title, _ = index[norm]
        assert exact_title == "My Note"


# --- resolve_related ---

def test_resolve_exact_match():
    index = {_normalise("Stoicism"): ("Stoicism", Path("/fake/Stoicism.md"))}
    resolved, stubs = resolve_related(["Stoicism"], index)
    assert resolved == ["Stoicism"]
    assert stubs == []


def test_resolve_fuzzy_match_uses_vault_title():
    # LLM says "stoicism philosophy", vault has "Stoic Philosophy"
    index = {_normalise("Stoic Philosophy"): ("Stoic Philosophy", Path("/fake/Stoic Philosophy.md"))}
    resolved, stubs = resolve_related(["stoicism philosophy"], index)
    assert resolved == ["Stoic Philosophy"]
    assert stubs == []


def test_resolve_no_match_goes_to_stubs():
    index = {}
    resolved, stubs = resolve_related(["Rise and Fall of Civilizations"], index)
    assert resolved == ["Rise and Fall of Civilizations"]
    assert stubs == ["Rise and Fall of Civilizations"]


def test_resolve_mixed():
    index = {_normalise("Stoicism"): ("Stoicism", Path("/fake/Stoicism.md"))}
    resolved, stubs = resolve_related(["Stoicism", "Unknown Topic"], index)
    assert "Stoicism" in resolved
    assert "Unknown Topic" in resolved
    assert stubs == ["Unknown Topic"]


def test_resolve_empty_input():
    resolved, stubs = resolve_related([], {})
    assert resolved == []
    assert stubs == []


# --- create_stub ---

def test_create_stub_writes_file():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        path = create_stub(root, "Rise and Fall of Civilizations")
        assert path.exists()
        content = path.read_text(encoding="utf-8")
        assert "Rise and Fall of Civilizations" in content
        assert "stub: true" in content


def test_create_stub_is_idempotent():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        path1 = create_stub(root, "Stoicism")
        path1.write_text("custom content", encoding="utf-8")
        path2 = create_stub(root, "Stoicism")
        assert path2.read_text(encoding="utf-8") == "custom content"


def test_create_stub_placed_in_resources():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        path = create_stub(root, "My Topic")
        assert path.parent.name == "03-RESOURCES"


def test_create_stub_handles_colon_in_title():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        path = create_stub(root, "Rise: The Beginning")
        assert path.exists()
        import frontmatter as fm
        post = fm.load(str(path))
        assert post.metadata["title"] == "Rise: The Beginning"


# Integration: enhance() resolves related notes against the vault
from unittest.mock import patch

from obsidian_pipeline.enhance import enhance


def _comprehend(text="### Overview\n\nTest body."):
    return {"content": text, "tokens_in": 0, "tokens_out": 0}


def _classify(related):
    return {
        "content": {
            "title": "Test Note",
            "folder": "03-RESOURCES",
            "tags": ["type/idea"],
            "status": "seedling",
            "aliases": [],
            "related": related,
        },
        "tokens_in": 0,
        "tokens_out": 0,
    }


def _configure(cfg, vault, create_stubs):
    cfg.vault_path = vault
    cfg.create_stubs = create_stubs
    cfg.openai.daily_spend_limit_usd = 1.0
    cfg.openai.input_per_1m_tokens = 0.0
    cfg.openai.output_per_1m_tokens = 0.0
    cfg.log_path = vault / "_SYSTEM" / "pipeline.log"


def test_enhance_resolves_existing_and_keeps_unmatched_dry_run():
    with tempfile.TemporaryDirectory() as tmp:
        vault = Path(tmp)
        # Pre-create an existing note
        existing = vault / "03-RESOURCES" / "Existing Note.md"
        existing.parent.mkdir(parents=True)
        existing.write_text(
            "---\ntitle: Existing Note\n---\n\n# Existing Note\n",
            encoding="utf-8",
        )

        # Short input -> "idea" kind -> two passes (comprehend, classify)
        side = [_comprehend(), _classify(["Existing Note", "Brand New Topic"])]
        with patch("obsidian_pipeline.llm.call_llm", side_effect=side), \
             patch("obsidian_pipeline.enhance.get_config") as mock_cfg:
            _configure(mock_cfg.return_value, vault, create_stubs=True)

            result = enhance("test input", backend="ollama", dry_run=True)

        assert result.success
        assert "[[Existing Note]]" in result.note_content
        assert "[[Brand New Topic]]" in result.note_content
        # Stub NOT created because dry_run=True
        stub = vault / "03-RESOURCES" / "Brand New Topic.md"
        assert not stub.exists()


def test_enhance_creates_stub_when_enabled_and_not_dry_run():
    with tempfile.TemporaryDirectory() as tmp:
        vault = Path(tmp)

        side = [_comprehend(), _classify(["Existing Note", "Brand New Topic"])]
        with patch("obsidian_pipeline.llm.call_llm", side_effect=side), \
             patch("obsidian_pipeline.enhance.get_config") as mock_cfg:
            _configure(mock_cfg.return_value, vault, create_stubs=True)

            result = enhance("test input", backend="ollama", dry_run=False)

        assert result.success
        stub = vault / "03-RESOURCES" / "Brand New Topic.md"
        assert stub.exists()
        assert "stub: true" in stub.read_text(encoding="utf-8")


def test_enhance_no_stub_when_disabled():
    with tempfile.TemporaryDirectory() as tmp:
        vault = Path(tmp)

        side = [_comprehend(), _classify(["Brand New Topic"])]
        with patch("obsidian_pipeline.llm.call_llm", side_effect=side), \
             patch("obsidian_pipeline.enhance.get_config") as mock_cfg:
            _configure(mock_cfg.return_value, vault, create_stubs=False)

            result = enhance("test input", backend="ollama", dry_run=False)

        assert result.success
        # No stub file, but the wikilink is still present (unresolved)
        assert "[[Brand New Topic]]" in result.note_content
        assert not (vault / "03-RESOURCES" / "Brand New Topic.md").exists()


def test_enhance_stub_wikilink_matches_stub_filename():
    """Wikilink for stub must use sanitized filename, not raw title with special chars."""
    with tempfile.TemporaryDirectory() as tmp:
        vault = Path(tmp)

        side = [_comprehend(), _classify(["Rise: The Beginning"])]  # colon in title
        with patch("obsidian_pipeline.llm.call_llm", side_effect=side), \
             patch("obsidian_pipeline.enhance.get_config") as mock_cfg:
            _configure(mock_cfg.return_value, vault, create_stubs=True)

            result = enhance("test input", backend="ollama", dry_run=False)

        assert result.success
        # Stub file uses sanitized name (colon stripped)
        stub = vault / "03-RESOURCES" / "Rise The Beginning.md"
        assert stub.exists(), f"Stub not found at {stub}"
        # Wikilink in note uses the same sanitized name
        assert "[[Rise The Beginning]]" in result.note_content, \
            f"Expected sanitized wikilink, got: {result.note_content}"
        # Raw colon form must NOT appear
        assert "[[Rise: The Beginning]]" not in result.note_content
