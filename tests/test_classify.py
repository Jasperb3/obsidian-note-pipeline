import pytest
from unittest.mock import patch

MOCK_TAXONOMY = {
    "folders": [
        "01-TRADING/Strategies/Breakout",
        "01-TRADING/Strategies/Momentum",
        "01-TRADING/Analysis",
        "02-FINANCE/Investing",
        "03-RESOURCES/Mathematics",
        "03-RESOURCES/Mindset",
        "04-PROJECTS",
        "05-AREAS",
        "06-ARCHIVE",
        "07-MAPS",
    ],
    "tags": [
        "trading/strategy",
        "trading/momentum",
        "trading/breakout",
        "finance/investing",
        "type/summary",
        "source/youtube",
        "source/article",
        "status/seedling",
    ],
    "moc_mappings": {
        "01-TRADING": "MAP - Trading Strategies",
        "02-FINANCE": "MAP - Finance and Investing",
        "03-RESOURCES": "MAP - Resources and Reference",
    },
}


@pytest.fixture(autouse=True)
def reset_taxonomy_cache():
    import obsidian_pipeline.classify as classify
    classify._taxonomy = None
    yield
    classify._taxonomy = None


@pytest.fixture(autouse=True)
def mock_taxonomy(reset_taxonomy_cache):
    with patch("obsidian_pipeline.classify._load_taxonomy", return_value=MOCK_TAXONOMY):
        import obsidian_pipeline.classify as classify
        classify._taxonomy = MOCK_TAXONOMY
        yield


class TestValidateFolder:
    def test_valid_folder(self):
        from obsidian_pipeline.classify import validate_folder
        folder, warning = validate_folder("01-TRADING/Strategies/Momentum")
        assert folder == "01-TRADING/Strategies/Momentum"
        assert warning is None

    def test_valid_prefix_folder(self):
        from obsidian_pipeline.classify import validate_folder
        folder, warning = validate_folder("04-PROJECTS")
        assert folder == "04-PROJECTS"
        assert warning is None

    def test_invalid_folder_fallback(self):
        from obsidian_pipeline.classify import validate_folder
        folder, warning = validate_folder("99-NONEXISTENT/Subfolder")
        assert folder == "03-RESOURCES"
        assert warning is not None
        assert "Invalid folder" in warning
        assert "03-RESOURCES" in warning

    def test_trailing_slash_stripped(self):
        from obsidian_pipeline.classify import validate_folder
        folder, warning = validate_folder("01-TRADING/Analysis/")
        assert folder == "01-TRADING/Analysis"
        assert warning is None

    def test_empty_string_fallback(self):
        from obsidian_pipeline.classify import validate_folder
        folder, warning = validate_folder("")
        assert folder == "03-RESOURCES"
        assert warning is not None


class TestValidateTags:
    def test_all_known_tags(self):
        from obsidian_pipeline.classify import validate_tags
        tags = ["trading/momentum", "source/youtube"]
        all_tags, unknown, needs_review = validate_tags(tags)
        assert all_tags == tags
        assert unknown == []
        assert needs_review is False

    def test_unknown_tags_flagged(self):
        from obsidian_pipeline.classify import validate_tags
        tags = ["trading/momentum", "custom/newtag"]
        all_tags, unknown, needs_review = validate_tags(tags)
        assert "custom/newtag" in unknown
        assert needs_review is True
        assert "custom/newtag" in all_tags  # kept, not dropped

    def test_mixed_tags(self):
        from obsidian_pipeline.classify import validate_tags
        tags = ["trading/breakout", "myorg/proprietary", "source/article"]
        all_tags, unknown, needs_review = validate_tags(tags)
        assert "myorg/proprietary" in unknown
        assert "trading/breakout" not in unknown
        assert needs_review is True


class TestValidateStatus:
    def test_valid_statuses(self):
        from obsidian_pipeline.classify import validate_status
        for s in ("seedling", "growing", "evergreen", "archived"):
            assert validate_status(s) == s

    def test_invalid_status_defaults(self):
        from obsidian_pipeline.classify import validate_status
        assert validate_status("draft") == "seedling"
        assert validate_status("") == "seedling"
        assert validate_status("GROWING") == "seedling"


class TestMocMapping:
    def test_trading_folder(self):
        from obsidian_pipeline.classify import get_moc_for_folder
        moc = get_moc_for_folder("01-TRADING/Strategies/Momentum")
        assert moc == "MAP - Trading Strategies"

    def test_finance_folder(self):
        from obsidian_pipeline.classify import get_moc_for_folder
        moc = get_moc_for_folder("02-FINANCE/Investing")
        assert moc == "MAP - Finance and Investing"

    def test_resources_folder(self):
        from obsidian_pipeline.classify import get_moc_for_folder
        moc = get_moc_for_folder("03-RESOURCES/Mindset")
        assert moc == "MAP - Resources and Reference"

    def test_no_moc_for_projects(self):
        from obsidian_pipeline.classify import get_moc_for_folder
        moc = get_moc_for_folder("04-PROJECTS")
        assert moc is None

    def test_no_moc_for_archive(self):
        from obsidian_pipeline.classify import get_moc_for_folder
        moc = get_moc_for_folder("06-ARCHIVE")
        assert moc is None


class TestRealTaxonomyBroadened:
    """Verify the shipped taxonomy.yaml covers general (non-trading) domains."""

    def _real(self):
        import yaml
        from obsidian_pipeline.classify import _TAXONOMY_PATH
        return yaml.safe_load(_TAXONOMY_PATH.read_text(encoding="utf-8"))

    def test_new_folders_present(self):
        folders = self._real()["folders"]
        for f in ("03-RESOURCES/Media-Communications", "03-RESOURCES/Business", "03-RESOURCES/Marketing"):
            assert f in folders

    def test_new_tags_present(self):
        tags = self._real()["tags"]
        for t in ("media/pr", "type/interview", "source/transcript"):
            assert t in tags
