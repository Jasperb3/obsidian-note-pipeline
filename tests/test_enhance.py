import tempfile
from pathlib import Path
from unittest.mock import patch

from obsidian_pipeline.enhance import enhance

FIXTURES = Path(__file__).parent / "fixtures"


def _result(content, json=False):
    return {"content": content, "tokens_in": 0, "tokens_out": 0}


def _classify(**over):
    base = {
        "title": "Harnessing AI to Build a Personal Brand",
        "folder": "03-RESOURCES/Media-Communications",
        "tags": ["media/pr", "type/interview", "source/transcript"],
        "status": "growing",
        "aliases": [],
        "related": [],
    }
    base.update(over)
    return {"content": base, "tokens_in": 0, "tokens_out": 0}


def _configure(cfg, vault):
    cfg.vault_path = vault
    cfg.create_stubs = False
    cfg.openai.daily_spend_limit_usd = 1.0
    cfg.openai.input_per_1m_tokens = 0.0
    cfg.openai.output_per_1m_tokens = 0.0
    cfg.log_path = vault / "_SYSTEM" / "pipeline.log"


def test_transcript_runs_three_passes_two_sections():
    """A transcript file: comprehend + classify + synthesize -> two body sections."""
    summary = "### Thesis\n\nThe media landscape is moving to individualization."
    take = "### Implications\n\nProcess and consistency beat sporadic intensity."
    side = [_result(summary), _classify(), _result(take)]

    with tempfile.TemporaryDirectory() as tmp:
        vault = Path(tmp)
        with patch("obsidian_pipeline.llm.call_llm", side_effect=side) as mock_llm, \
             patch("obsidian_pipeline.enhance.get_config") as mock_cfg:
            _configure(mock_cfg.return_value, vault)
            result = enhance(str(FIXTURES / "sample_transcript.txt"), backend="ollama", dry_run=True)

    assert result.success
    assert mock_llm.call_count == 3
    assert "## Source Summary" in result.note_content
    assert "## My Take" in result.note_content
    assert summary in result.note_content
    assert take in result.note_content
    # Provenance recorded
    assert "source:" in result.note_content
    assert "**Source:**" in result.note_content
    assert result.folder == "03-RESOURCES/Media-Communications"


def test_idea_skips_synthesize():
    """Short raw idea: only comprehend + classify (no My Take)."""
    side = [
        _result("### Overview\n\nA brief expansion of the idea."),
        _classify(title="A Quick Idea", folder="03-RESOURCES/Mindset", tags=["type/idea"]),
    ]
    with tempfile.TemporaryDirectory() as tmp:
        vault = Path(tmp)
        with patch("obsidian_pipeline.llm.call_llm", side_effect=side) as mock_llm, \
             patch("obsidian_pipeline.enhance.get_config") as mock_cfg:
            _configure(mock_cfg.return_value, vault)
            result = enhance("A quick thought about momentum entries.", backend="ollama", dry_run=True)

    assert result.success
    assert mock_llm.call_count == 2
    assert "## Source Summary" in result.note_content
    assert "## My Take" not in result.note_content


def test_missing_file_errors_clearly():
    with tempfile.TemporaryDirectory() as tmp:
        vault = Path(tmp)
        with patch("obsidian_pipeline.llm.call_llm") as mock_llm, \
             patch("obsidian_pipeline.enhance.get_config") as mock_cfg:
            _configure(mock_cfg.return_value, vault)
            result = enhance("/nonexistent/dir/nope.txt", backend="ollama", dry_run=True)

    assert not result.success
    assert "not found" in result.error.lower()
    mock_llm.assert_not_called()


def test_short_document_flagged_for_review():
    """Non-idea content below the length floor still produces a note, but flagged."""
    side = [_result("### Thesis\n\nshort"), _classify(), _result("### Implications\n\nx")]
    # A short speaker-labelled snippet -> transcript kind, but under MIN_CONTENT_CHARS
    short_transcript = "Host: Hi.\nGuest: Hello.\nHost: Bye.\nGuest: Bye."
    with tempfile.TemporaryDirectory() as tmp:
        vault = Path(tmp)
        with patch("obsidian_pipeline.llm.call_llm", side_effect=side), \
             patch("obsidian_pipeline.enhance.get_config") as mock_cfg:
            _configure(mock_cfg.return_value, vault)
            result = enhance(short_transcript, backend="ollama", source_hint="text", dry_run=True)

    assert result.success
    assert any("short" in w.lower() for w in result.warnings)
