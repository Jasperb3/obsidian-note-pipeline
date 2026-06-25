import pytest
import yaml
from obsidian_pipeline.assemble import assemble_note, sanitize_filename


SAMPLE_CLASSIFY = {
    "title": "Momentum Trading with RSI",
    "aliases": [],
    "related": ["Volume Profile Basics", "RSI Divergence Signals"],
}

SAMPLE_SUMMARY = "### Key Concepts\n\nMomentum trading is based on trend continuation.\n\n### Takeaways\n\nUse RSI for confirmation."
SAMPLE_TAKE = "### Implications\n\nProcess beats any single trade."

SAMPLE_VALIDATED = {
    "folder": "01-TRADING/Strategies/Momentum",
    "tags": ["trading/momentum", "type/strategy", "source/youtube"],
    "unknown_tags": [],
    "status": "growing",
    "needs_pending_review": False,
}


def _assemble(**overrides):
    kwargs = dict(
        classify_response=SAMPLE_CLASSIFY,
        validated=SAMPLE_VALIDATED,
        warnings=[],
        summary_md=SAMPLE_SUMMARY,
        take_md=SAMPLE_TAKE,
    )
    kwargs.update(overrides)
    return assemble_note(**kwargs)


class TestAssembleNote:
    def test_frontmatter_present(self):
        note = _assemble()
        assert note.startswith("---")
        assert "title:" in note
        assert "tags:" in note
        assert "status: growing" in note

    def test_h1_title(self):
        note = _assemble()
        assert "# Momentum Trading with RSI" in note

    def test_source_summary_section(self):
        note = _assemble()
        assert "## Source Summary" in note
        assert "### Key Concepts" in note
        assert "Momentum trading is based on trend continuation" in note

    def test_my_take_section(self):
        note = _assemble()
        assert "## My Take" in note
        assert "Process beats any single trade" in note

    def test_my_take_omitted_when_empty(self):
        note = _assemble(take_md="")
        assert "## My Take" not in note
        assert "## Source Summary" in note

    def test_source_line_and_frontmatter(self):
        note = _assemble(
            source_line="**Source:** `/path/to/file.txt`",
            source_value="/path/to/file.txt",
        )
        assert "**Source:** `/path/to/file.txt`" in note
        parts = note.split("---", 2)
        fm = yaml.safe_load(parts[1])
        assert fm["source"] == "/path/to/file.txt"

    def test_no_literal_newline_leak(self):
        note = _assemble()
        # Body must contain real newlines, never the two-character sequence backslash-n
        assert "\\n" not in note

    def test_strips_model_emitted_section_headers(self):
        # Model wrongly re-emits the section heading and uses H2 for a subsection
        note = _assemble(
            summary_md="## Source Summary\n\n## Thesis\n\nThe core claim.",
            take_md="",
        )
        # Exactly one Source Summary heading (the one Python adds), subsection demoted to H3
        assert note.count("## Source Summary") == 1
        assert "### Thesis" in note
        assert "## Thesis" not in note.replace("### Thesis", "")

    def test_truncates_regenerated_restart(self):
        # Model regenerates the whole section; the duplicate must be dropped
        dup = "### Implications\n\nFirst copy.\n\n### Implications\n\nSecond copy."
        note = _assemble(summary_md=dup, take_md="")
        assert note.count("### Implications") == 1
        assert "First copy." in note
        assert "Second copy." not in note

    def test_related_notes_section(self):
        note = _assemble()
        assert "## Related Notes" in note
        assert "[[Volume Profile Basics]]" in note
        assert "[[RSI Divergence Signals]]" in note

    def test_moc_link_added(self):
        note = _assemble(moc_title="MAP - Trading Strategies")
        assert "[[MAP - Trading Strategies]]" in note

    def test_moc_not_duplicated(self):
        note = _assemble(
            classify_response={**SAMPLE_CLASSIFY, "related": ["MAP - Trading Strategies"]},
            moc_title="MAP - Trading Strategies",
        )
        assert note.count("[[MAP - Trading Strategies]]") == 1

    def test_warnings_set_needs_review(self):
        note = _assemble(warnings=["Invalid folder suggested by LLM: foo"])
        assert "needs_review: true" in note

    def test_no_warnings_no_needs_review(self):
        note = _assemble()
        assert "needs_review" not in note

    def test_pending_review_for_unknown_tags(self):
        validated = {**SAMPLE_VALIDATED, "needs_pending_review": True, "unknown_tags": ["custom/tag"]}
        note = _assemble(validated=validated, warnings=["tag warning"])
        assert "pending_review: true" in note

    def test_valid_yaml_frontmatter(self):
        note = _assemble()
        parts = note.split("---", 2)
        fm = yaml.safe_load(parts[1])
        assert fm["title"] == "Momentum Trading with RSI"
        assert "trading/momentum" in fm["tags"]
        assert fm["status"] == "growing"
        assert "created" in fm
        assert "modified" in fm

    def test_title_h1_present(self):
        note = _assemble()
        assert "\n# Momentum Trading with RSI\n" in note


class TestSanitizeFilename:
    def test_strips_emoji(self):
        assert "🚀" not in sanitize_filename("Momentum 🚀 Trading")

    def test_strips_em_dash(self):
        result = sanitize_filename("Trading — Strategy")
        assert "—" not in result

    def test_caps_at_80(self):
        long = "A" * 100
        assert len(sanitize_filename(long)) <= 80

    def test_preserves_spaces_and_hyphens(self):
        result = sanitize_filename("Volume Profile - Basics")
        assert "Volume Profile - Basics" == result

    def test_collapses_whitespace(self):
        result = sanitize_filename("Too   Many   Spaces")
        assert "  " not in result
