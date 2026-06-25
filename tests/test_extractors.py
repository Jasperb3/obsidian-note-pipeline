import os
import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock

FIXTURES = Path(__file__).parent / "fixtures"


class TestDetectSourceType:
    def test_youtube_youtu_be(self):
        from obsidian_pipeline.extractors import detect_source_type
        assert detect_source_type("https://youtu.be/abc123") == "youtube"

    def test_youtube_watch(self):
        from obsidian_pipeline.extractors import detect_source_type
        assert detect_source_type("https://www.youtube.com/watch?v=abc123") == "youtube"

    def test_web_url(self):
        from obsidian_pipeline.extractors import detect_source_type
        assert detect_source_type("https://www.investopedia.com/article") == "url"

    def test_http_url(self):
        from obsidian_pipeline.extractors import detect_source_type
        assert detect_source_type("http://example.com/page") == "url"

    def test_raw_text(self):
        from obsidian_pipeline.extractors import detect_source_type
        assert detect_source_type("This is just a plain idea") == "text"

    def test_empty_string(self):
        from obsidian_pipeline.extractors import detect_source_type
        assert detect_source_type("") == "text"


class TestExtractText:
    def test_passthrough(self):
        from obsidian_pipeline.extractors import extract_text
        content, error = extract_text("Hello world")
        assert content == "Hello world"
        assert error is None

    def test_caps_at_60k(self):
        from obsidian_pipeline.extractors import extract_text
        long_text = "x" * 70_000
        content, error = extract_text(long_text)
        assert len(content) == 60_000
        assert error is None


class TestExtractInboxFile:
    def test_reads_plain_file(self):
        from obsidian_pipeline.extractors import extract_inbox_file
        path = str(FIXTURES / "sample_inbox_stub.md")
        content, error = extract_inbox_file(path)
        assert error is None
        assert "volume" in content.lower()

    def test_strips_frontmatter(self):
        from obsidian_pipeline.extractors import extract_inbox_file
        path = str(FIXTURES / "sample_inbox_stub_with_frontmatter.md")
        content, error = extract_inbox_file(path)
        assert error is None
        assert "---" not in content
        assert "title:" not in content
        assert "Volume profile" in content

    def test_missing_file(self):
        from obsidian_pipeline.extractors import extract_inbox_file
        content, error = extract_inbox_file("/nonexistent/path/file.md")
        assert content is None
        assert error is not None


class TestDetectSourceTypeFiles:
    def test_existing_file_path(self):
        from obsidian_pipeline.extractors import detect_source_type
        path = str(FIXTURES / "sample_transcript.txt")
        assert detect_source_type(path) == "file"

    def test_missing_file_path(self):
        from obsidian_pipeline.extractors import detect_source_type
        assert detect_source_type("/nonexistent/dir/does_not_exist.txt") == "missing_file"

    def test_plain_text_not_a_path(self):
        from obsidian_pipeline.extractors import detect_source_type
        # Text with slashes but not a real path should stay text
        assert detect_source_type("trading and/or investing ideas") == "text"

    def test_multiline_text_not_a_path(self):
        from obsidian_pipeline.extractors import detect_source_type
        assert detect_source_type("line one\n/some/path.txt\nline three") == "text"


class TestExtractFile:
    def test_reads_plain_file(self):
        from obsidian_pipeline.extractors import extract_file
        content, error = extract_file(str(FIXTURES / "sample_transcript.txt"))
        assert error is None
        assert "personal brand" in content.lower()

    def test_missing_file(self):
        from obsidian_pipeline.extractors import extract_file
        content, error = extract_file("/nonexistent/file.txt")
        assert content is None
        assert error is not None

    def test_empty_file(self, tmp_path):
        from obsidian_pipeline.extractors import extract_file
        f = tmp_path / "empty.txt"
        f.write_text("   \n  ")
        content, error = extract_file(str(f))
        assert content is None
        assert "empty" in error.lower()

    def test_caps_at_max(self, tmp_path):
        from obsidian_pipeline.extractors import extract_file, _MAX_CHARS
        f = tmp_path / "big.txt"
        f.write_text("x" * (_MAX_CHARS + 5000))
        content, error = extract_file(str(f))
        assert error is None
        assert len(content) == _MAX_CHARS


class TestDetectContentKind:
    def test_transcript(self):
        from obsidian_pipeline.extractors import detect_content_kind
        text = (FIXTURES / "sample_transcript.txt").read_text()
        assert detect_content_kind(text) == "transcript"

    def test_idea(self):
        from obsidian_pipeline.extractors import detect_content_kind
        assert detect_content_kind("A quick thought about momentum entries.") == "idea"

    def test_document(self):
        from obsidian_pipeline.extractors import detect_content_kind
        prose = "This is a long-form prose article. " * 40
        assert detect_content_kind(prose) == "document"


class TestExtractYoutube:
    def test_fabric_success(self):
        from obsidian_pipeline.extractors import extract_youtube
        with patch("shutil.which", return_value="/usr/local/bin/fabric"):
            with patch("subprocess.run") as mock_run:
                mock_run.return_value = MagicMock(returncode=0, stdout="Transcript content here")
                content, error = extract_youtube("https://youtu.be/abc123")
        assert content == "Transcript content here"
        assert error is None

    def test_fabric_fails_no_fallback(self):
        from obsidian_pipeline.extractors import extract_youtube
        with patch("shutil.which", return_value=None):
            content, error = extract_youtube("https://youtu.be/abc123")
        assert content is None
        assert "fabric" in error or "yt-dlp" in error

    def test_fabric_nonzero_falls_through(self):
        from obsidian_pipeline.extractors import extract_youtube
        with patch("shutil.which", side_effect=lambda x: "/bin/fabric" if x == "fabric" else None):
            with patch("subprocess.run") as mock_run:
                mock_run.return_value = MagicMock(returncode=1, stdout="")
                content, error = extract_youtube("https://youtu.be/abc123")
        assert content is None
        assert error is not None


class TestExtractWeb:
    def test_successful_extraction(self):
        from obsidian_pipeline.extractors import extract_web
        with patch("trafilatura.fetch_url", return_value="<html>article</html>"):
            with patch("trafilatura.extract", return_value="This is the article content. " * 20):
                content, error = extract_web("https://example.com/article")
        assert content is not None
        assert error is None

    def test_failed_fetch(self):
        from obsidian_pipeline.extractors import extract_web
        with patch("trafilatura.fetch_url", return_value=None):
            content, error = extract_web("https://example.com/article")
        assert content is None
        assert "Failed to extract" in error

    def test_too_short_content(self):
        from obsidian_pipeline.extractors import extract_web
        with patch("trafilatura.fetch_url", return_value="<html></html>"):
            with patch("trafilatura.extract", return_value="short"):
                content, error = extract_web("https://example.com/article")
        assert content is None
        assert "too short" in error
