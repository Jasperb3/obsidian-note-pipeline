from __future__ import annotations

import tempfile
from pathlib import Path

from obsidian_pipeline.lint import (
    _extract_wikilinks,
    lint_vault,
)


def _write_note(root: Path, rel_path: str, title: str, body: str = "") -> Path:
    p = root / rel_path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        f"---\ntitle: {title}\n---\n\n# {title}\n\n{body}\n",
        encoding="utf-8",
    )
    return p


# --- wikilink parsing ---

def test_extract_wikilinks_basic_link():
    links = _extract_wikilinks("See [[Some Note]] for more.", Path("x.md"))
    assert len(links) == 1
    assert links[0].file_part == "Some Note"
    assert not links[0].is_embed


def test_extract_wikilinks_detects_embed():
    links = _extract_wikilinks("![[Some Note]]", Path("x.md"))
    assert len(links) == 1
    assert links[0].is_embed


def test_extract_wikilinks_alias_uses_target_not_alias():
    links = _extract_wikilinks("[[Real Title|Displayed Text]]", Path("x.md"))
    assert links[0].file_part == "Real Title"
    assert links[0].alias == "Displayed Text"


def test_extract_wikilinks_escaped_pipe_not_treated_as_alias():
    links = _extract_wikilinks(r"[[Table\|Note]]", Path("x.md"))
    assert links[0].alias is None
    assert links[0].file_part == r"Table\|Note"


def test_extract_wikilinks_heading_fragment_split():
    links = _extract_wikilinks("[[Note#Heading]]", Path("x.md"))
    assert links[0].file_part == "Note"
    assert links[0].fragment == "#Heading"


def test_extract_wikilinks_block_fragment_split():
    links = _extract_wikilinks("[[Note^abc123]]", Path("x.md"))
    assert links[0].file_part == "Note"
    assert links[0].fragment == "^abc123"


def test_extract_wikilinks_self_heading_link_not_dead():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_note(root, "03-RESOURCES/Note.md", "Note", body="[[#Some Heading]]")
        report = lint_vault(root)
        assert report.dead_links == []


def test_extract_wikilinks_ignored_inside_fenced_code_block():
    text = "```\n[[Fake Note]]\n```\n"
    assert _extract_wikilinks(text, Path("x.md")) == []


def test_extract_wikilinks_ignored_inside_inline_code_span():
    text = "See `[[Fake Note]]` here."
    assert _extract_wikilinks(text, Path("x.md")) == []


def test_extract_wikilinks_md_suffix_stripped_before_match():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_note(root, "03-RESOURCES/Note.md", "Note")
        _write_note(root, "03-RESOURCES/Linker.md", "Linker", body="[[Note.md]]")
        report = lint_vault(root)
        assert report.dead_links == []


# --- lint_vault: dead links ---

def test_lint_reports_dead_link():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_note(root, "03-RESOURCES/Linker.md", "Linker", body="[[Missing Note]]")
        report = lint_vault(root)
        assert len(report.dead_links) == 1
        assert report.dead_links[0].file_part == "Missing Note"


def test_lint_no_dead_link_when_target_exists():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_note(root, "03-RESOURCES/Target.md", "Target")
        _write_note(root, "03-RESOURCES/Linker.md", "Linker", body="[[Target]]")
        report = lint_vault(root)
        assert report.dead_links == []


# --- lint_vault: ambiguous links ---

def test_lint_reports_ambiguous_link_when_basename_in_two_folders():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_note(root, "01-TRADING/Overview.md", "Overview")
        _write_note(root, "02-FINANCE/Overview.md", "Overview")
        _write_note(root, "03-RESOURCES/Linker.md", "Linker", body="[[Overview]]")
        report = lint_vault(root)
        assert len(report.ambiguous_links) == 1


def test_lint_no_ambiguity_when_only_one_note_matches():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_note(root, "03-RESOURCES/Target.md", "Target")
        _write_note(root, "03-RESOURCES/Linker.md", "Linker", body="[[Target]]")
        report = lint_vault(root)
        assert report.ambiguous_links == []


# --- lint_vault: orphans ---

def test_lint_reports_orphan_note_with_no_incoming_links():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        orphan = _write_note(root, "03-RESOURCES/Lonely.md", "Lonely")
        report = lint_vault(root)
        assert orphan in report.orphans


def test_lint_excludes_index_md_from_orphans():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_note(root, "03-RESOURCES/index.md", "Index")
        report = lint_vault(root)
        assert report.orphans == []


def test_lint_excludes_dashboard_md_from_orphans():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_note(root, "03-RESOURCES/dashboard.md", "Dashboard")
        report = lint_vault(root)
        assert report.orphans == []


def test_lint_excludes_moc_titled_note_from_orphans():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_note(root, "01-TRADING/Map.md", "MAP - Trading Strategies")
        report = lint_vault(root)
        assert report.orphans == []


def test_lint_excludes_system_folder_notes_from_orphan_candidacy():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _write_note(root, "_SYSTEM/Log.md", "Log")
        report = lint_vault(root)
        assert report.orphans == []


def test_lint_embed_counts_as_incoming_link_for_orphan_check():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        target = _write_note(root, "03-RESOURCES/Target.md", "Target")
        _write_note(root, "03-RESOURCES/Linker.md", "Linker", body="![[Target]]")
        report = lint_vault(root)
        assert target not in report.orphans
