from __future__ import annotations

import json
from unittest.mock import patch, MagicMock

import pytest

from obsidian_pipeline.llm import call_llm, _call_lmstudio, _strip_code_fences, _parse_llm_json


@pytest.fixture
def lmstudio_config():
    config = MagicMock()
    config.lmstudio.endpoint = "http://localhost:1234/v1/chat/completions"
    config.lmstudio.host = "localhost:1234"
    config.lmstudio.model = "qwen2.5-7b-instruct"
    config.lmstudio.timeout_seconds = 180
    return config


def _mock_lmstudio_response(content, tokens_in=10, tokens_out=20):
    resp = MagicMock()
    resp.status_code = 200
    resp.raise_for_status = MagicMock()
    resp.json.return_value = {
        "choices": [{"message": {"content": json.dumps(content) if isinstance(content, dict) else content}}],
        "usage": {"prompt_tokens": tokens_in, "completion_tokens": tokens_out},
    }
    return resp


class TestCallLmstudio:
    def test_json_response(self, lmstudio_config):
        content = {"title": "Test Note", "folder": "03-RESOURCES", "tags": ["test"]}
        mock_resp = _mock_lmstudio_response(content)

        with patch("obsidian_pipeline.llm.requests.post", return_value=mock_resp) as mock_post:
            result = _call_lmstudio("system", "user", lmstudio_config, expect_json=True)

        assert result["content"] == content
        assert result["tokens_in"] == 10
        assert result["tokens_out"] == 20
        call_args = mock_post.call_args
        assert call_args[0][0] == "http://localhost:1234/v1/chat/completions"
        payload = call_args[1]["json"]
        assert payload["model"] == "qwen2.5-7b-instruct"
        assert "response_format" not in payload
        assert "Authorization" not in call_args[1].get("headers", {})

    def test_plain_text_response(self, lmstudio_config):
        mock_resp = _mock_lmstudio_response("Hello world")

        with patch("obsidian_pipeline.llm.requests.post", return_value=mock_resp):
            result = _call_lmstudio("system", "user", lmstudio_config, expect_json=False)

        assert result["content"] == "Hello world"

    def test_model_override(self, lmstudio_config):
        mock_resp = _mock_lmstudio_response({"title": "Test"})

        with patch("obsidian_pipeline.llm.requests.post", return_value=mock_resp) as mock_post:
            _call_lmstudio("system", "user", lmstudio_config, expect_json=True, model_override="other-model")

        payload = mock_post.call_args[1]["json"]
        assert payload["model"] == "other-model"

    def test_no_model_configured_raises(self, lmstudio_config):
        lmstudio_config.lmstudio.model = ""

        with pytest.raises(RuntimeError, match="No LM Studio model configured"):
            _call_lmstudio("system", "user", lmstudio_config, expect_json=True)

    def test_model_override_bypasses_empty_config(self, lmstudio_config):
        lmstudio_config.lmstudio.model = ""
        mock_resp = _mock_lmstudio_response({"title": "Test"})

        with patch("obsidian_pipeline.llm.requests.post", return_value=mock_resp) as mock_post:
            _call_lmstudio("system", "user", lmstudio_config, expect_json=True, model_override="my-model")

        payload = mock_post.call_args[1]["json"]
        assert payload["model"] == "my-model"


class TestStripCodeFences:
    def test_strips_json_fence(self):
        text = '```json\n{"title": "Test"}\n```'
        assert _strip_code_fences(text) == '{"title": "Test"}'

    def test_strips_bare_fence(self):
        text = '```\n{"title": "Test"}\n```'
        assert _strip_code_fences(text) == '{"title": "Test"}'

    def test_passthrough_plain_json(self):
        text = '{"title": "Test"}'
        assert _strip_code_fences(text) == '{"title": "Test"}'

    def test_fixes_invalid_json_escapes(self):
        text = r'{"body": "use \path for \something"}'
        result = _parse_llm_json(text)
        assert result["body"] == "use path for something"

    def test_preserves_valid_json_escapes(self):
        text = '{"body": "line1\\nline2\\ttab"}'
        result = _parse_llm_json(text)
        assert result["body"] == "line1\nline2\ttab"

    def test_fenced_response_parses_in_call(self, lmstudio_config):
        content = {"title": "Test Note", "folder": "03-RESOURCES"}
        fenced = f'```json\n{json.dumps(content)}\n```'
        mock_resp = MagicMock()
        mock_resp.raise_for_status = MagicMock()
        mock_resp.json.return_value = {
            "choices": [{"message": {"content": fenced}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 20},
        }

        with patch("obsidian_pipeline.llm.requests.post", return_value=mock_resp):
            result = _call_lmstudio("system", "user", lmstudio_config, expect_json=True)

        assert result["content"] == content


class TestCallLlmDispatch:
    def test_lmstudio_is_default(self):
        mock_resp = _mock_lmstudio_response({"title": "Test"})
        with patch("obsidian_pipeline.llm.requests.post", return_value=mock_resp), \
             patch("obsidian_pipeline.llm.get_config") as mock_cfg:
            mock_cfg.return_value.lmstudio.endpoint = "http://localhost:1234/v1/chat/completions"
            mock_cfg.return_value.lmstudio.model = "test-model"
            mock_cfg.return_value.lmstudio.timeout_seconds = 180
            result = call_llm("system", "user")

        assert result["content"] == {"title": "Test"}

    def test_ollama_backend_dispatches(self):
        mock_resp = MagicMock()
        mock_resp.raise_for_status = MagicMock()
        mock_resp.json.return_value = {
            "message": {"content": json.dumps({"title": "Test"})}
        }
        with patch("obsidian_pipeline.llm.requests.post", return_value=mock_resp), \
             patch("obsidian_pipeline.llm.get_config") as mock_cfg:
            mock_cfg.return_value.ollama.endpoint = "http://localhost:11434/api/chat"
            mock_cfg.return_value.ollama.model = "llama3"
            mock_cfg.return_value.ollama.timeout_seconds = 180
            result = call_llm("system", "user", backend="ollama")

        assert result["content"] == {"title": "Test"}
