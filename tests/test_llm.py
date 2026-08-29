from __future__ import annotations

import json
from unittest.mock import patch, MagicMock

import pytest
import requests

from obsidian_pipeline.llm import (
    call_llm,
    check_backend_health,
    resolve_backend,
    _call_lmstudio,
    _strip_code_fences,
    _parse_llm_json,
)


@pytest.fixture
def lmstudio_config():
    config = MagicMock()
    config.lmstudio.endpoint = "http://localhost:1234/v1/chat/completions"
    config.lmstudio.host = "localhost:1234"
    config.lmstudio.model = "qwen2.5-7b-instruct"
    config.lmstudio.timeout_seconds = 180
    return config


@pytest.fixture
def dual_backend_config():
    config = MagicMock()
    config.lmstudio.endpoint = "http://localhost:1234/v1/chat/completions"
    config.lmstudio.model = "qwen2.5-7b-instruct"
    config.ollama.endpoint = "http://localhost:11434/api/chat"
    config.ollama.model = "llama3"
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


class TestCheckBackendHealth:
    def test_lmstudio_healthy_when_model_loaded(self, dual_backend_config):
        resp = MagicMock()
        resp.raise_for_status = MagicMock()
        resp.json.return_value = {"data": [{"id": "qwen2.5-7b-instruct"}]}
        with patch("obsidian_pipeline.llm.requests.get", return_value=resp):
            assert check_backend_health("lmstudio", dual_backend_config) is True

    def test_lmstudio_unhealthy_when_model_list_empty(self, dual_backend_config):
        resp = MagicMock()
        resp.raise_for_status = MagicMock()
        resp.json.return_value = {"data": []}
        with patch("obsidian_pipeline.llm.requests.get", return_value=resp):
            assert check_backend_health("lmstudio", dual_backend_config) is False

    def test_ollama_healthy_when_model_present(self, dual_backend_config):
        resp = MagicMock()
        resp.raise_for_status = MagicMock()
        resp.json.return_value = {"models": [{"name": "llama3"}]}
        with patch("obsidian_pipeline.llm.requests.get", return_value=resp):
            assert check_backend_health("ollama", dual_backend_config) is True

    def test_unhealthy_on_request_exception(self, dual_backend_config):
        with patch("obsidian_pipeline.llm.requests.get", side_effect=requests.RequestException("down")):
            assert check_backend_health("lmstudio", dual_backend_config) is False

    def test_unhealthy_on_non_200(self, dual_backend_config):
        resp = MagicMock()
        resp.raise_for_status.side_effect = requests.HTTPError("400")
        with patch("obsidian_pipeline.llm.requests.get", return_value=resp):
            assert check_backend_health("lmstudio", dual_backend_config) is False


class TestResolveBackend:
    def test_force_skips_health_check_entirely(self, dual_backend_config):
        with patch("obsidian_pipeline.llm.requests.get") as mock_get:
            backend, warning = resolve_backend("lmstudio", dual_backend_config, force=True)
        mock_get.assert_not_called()
        assert backend == "lmstudio"
        assert warning is None

    def test_preferred_healthy_returns_unchanged(self, dual_backend_config):
        resp = MagicMock()
        resp.raise_for_status = MagicMock()
        resp.json.return_value = {"data": [{"id": "qwen2.5-7b-instruct"}]}
        with patch("obsidian_pipeline.llm.requests.get", return_value=resp):
            backend, warning = resolve_backend("lmstudio", dual_backend_config, force=False)
        assert backend == "lmstudio"
        assert warning is None

    def test_falls_back_to_ollama_when_lmstudio_down(self, dual_backend_config):
        lmstudio_resp = MagicMock()
        lmstudio_resp.raise_for_status = MagicMock()
        lmstudio_resp.json.return_value = {"data": []}
        ollama_resp = MagicMock()
        ollama_resp.raise_for_status = MagicMock()
        ollama_resp.json.return_value = {"models": [{"name": "llama3"}]}

        with patch("obsidian_pipeline.llm.requests.get", side_effect=[lmstudio_resp, ollama_resp]):
            backend, warning = resolve_backend("lmstudio", dual_backend_config, force=False)

        assert backend == "ollama"
        assert "falling back to ollama" in warning

    def test_both_down_returns_preferred_with_warning(self, dual_backend_config):
        dead_resp = MagicMock()
        dead_resp.raise_for_status = MagicMock()
        dead_resp.json.return_value = {"data": [], "models": []}

        with patch("obsidian_pipeline.llm.requests.get", return_value=dead_resp):
            backend, warning = resolve_backend("lmstudio", dual_backend_config, force=False)

        assert backend == "lmstudio"
        assert "Both lmstudio and ollama" in warning

    def test_openai_never_health_checked(self, dual_backend_config):
        with patch("obsidian_pipeline.llm.requests.get") as mock_get:
            backend, warning = resolve_backend("openai", dual_backend_config, force=False)
        mock_get.assert_not_called()
        assert backend == "openai"
        assert warning is None
