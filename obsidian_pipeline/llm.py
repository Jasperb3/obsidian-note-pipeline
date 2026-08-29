from __future__ import annotations

import json
import re
import time
from typing import Any, Dict, Optional

import requests

from .config import get_config

HEALTH_CHECK_TIMEOUT_SECONDS = 3


def check_backend_health(backend: str, config, model_override: Optional[str] = None) -> bool:
    """Quick reachability + model-loaded check for a local backend. Never raises."""
    try:
        if backend == "lmstudio":
            model = model_override or config.lmstudio.model
            models_endpoint = config.lmstudio.endpoint.rsplit("/chat/completions", 1)[0] + "/models"
            resp = requests.get(models_endpoint, timeout=HEALTH_CHECK_TIMEOUT_SECONDS)
            resp.raise_for_status()
            ids = {m.get("id") for m in resp.json().get("data", [])}
            return bool(model) and model in ids
        elif backend == "ollama":
            model = model_override or config.ollama.model
            tags_endpoint = config.ollama.endpoint.rsplit("/api/chat", 1)[0] + "/api/tags"
            resp = requests.get(tags_endpoint, timeout=HEALTH_CHECK_TIMEOUT_SECONDS)
            resp.raise_for_status()
            names = {m.get("name") for m in resp.json().get("models", [])}
            return bool(model) and model in names
    except (requests.RequestException, ValueError, KeyError):
        return False
    return False


def resolve_backend(
    preferred: str, config, force: bool = False, model_override: Optional[str] = None,
) -> tuple[str, Optional[str]]:
    """Pick a working backend before running the pipeline. Returns (backend, warning_or_None).

    Only bounces between the two local backends (lmstudio/ollama) — never auto-routes
    to openai, which costs money and has its own spend-limit guard.
    """
    if force or preferred not in ("lmstudio", "ollama"):
        return preferred, None

    if check_backend_health(preferred, config, model_override):
        return preferred, None

    other = "ollama" if preferred == "lmstudio" else "lmstudio"
    if check_backend_health(other, config, model_override):
        return other, f"{preferred} unavailable — falling back to {other}"

    return preferred, f"Both lmstudio and ollama appear unavailable; trying {preferred} anyway"


def call_llm(
    system: str,
    user: str,
    backend: str = "lmstudio",
    expect_json: bool = True,
    model_override: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Call the LLM and return {"content": str, "tokens_in": int, "tokens_out": int}.
    tokens_in/tokens_out are 0 for Ollama (not reported).
    Raises RuntimeError on final failure after retries.
    """
    config = get_config()
    last_error: Optional[Exception] = None

    for attempt in range(3):
        if attempt > 0:
            backoff = 2 ** (attempt + 1)  # 4s, 8s
            time.sleep(backoff)
        try:
            if backend == "openai":
                return _call_openai(system, user, config, expect_json)
            elif backend == "ollama":
                return _call_ollama(system, user, config, expect_json)
            else:
                return _call_lmstudio(system, user, config, expect_json, model_override)
        except (requests.RequestException, ValueError, KeyError) as e:
            last_error = e

    raise RuntimeError(f"LLM call failed after 3 attempts: {last_error}")


def _call_ollama(system: str, user: str, config, expect_json: bool) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "model": config.ollama.model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "stream": False,
    }
    if expect_json:
        payload["format"] = "json"

    resp = requests.post(
        config.ollama.endpoint,
        json=payload,
        timeout=config.ollama.timeout_seconds,
    )
    resp.raise_for_status()
    data = resp.json()

    content = data["message"]["content"]
    if expect_json:
        parsed = json.loads(content)
        return {"content": parsed, "tokens_in": 0, "tokens_out": 0}
    return {"content": content, "tokens_in": 0, "tokens_out": 0}


def _call_lmstudio(
    system: str, user: str, config, expect_json: bool, model_override: Optional[str] = None,
) -> Dict[str, Any]:
    model = model_override or config.lmstudio.model
    if not model:
        raise RuntimeError(
            "No LM Studio model configured. Run 'note --list-models' to see available models, "
            "then set lmstudio.model in ~/.config/obsidian-pipeline/config.yaml"
        )

    payload: Dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }

    resp = requests.post(
        config.lmstudio.endpoint,
        json=payload,
        timeout=config.lmstudio.timeout_seconds,
    )
    resp.raise_for_status()
    data = resp.json()

    content_str = data["choices"][0]["message"]["content"]
    usage = data.get("usage", {})
    tokens_in = usage.get("prompt_tokens", 0)
    tokens_out = usage.get("completion_tokens", 0)

    if expect_json:
        parsed = _parse_llm_json(content_str)
        return {"content": parsed, "tokens_in": tokens_in, "tokens_out": tokens_out}
    return {"content": content_str, "tokens_in": tokens_in, "tokens_out": tokens_out}


_VALID_JSON_ESCAPES = set('"\\/bfnrtu')


def _parse_llm_json(text: str) -> Any:
    """Parse JSON from LLM output, handling code fences and invalid escapes."""
    text = _strip_code_fences(text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        fixed = re.sub(
            r'\\(.)',
            lambda m: m.group(0) if m.group(1) in _VALID_JSON_ESCAPES else m.group(1),
            text,
        )
        return json.loads(fixed)


def _strip_code_fences(text: str) -> str:
    m = re.search(r"```(?:json)?\s*\n(.*?)\n\s*```", text, re.DOTALL)
    if m:
        return m.group(1).strip()
    return text.strip()


def _call_openai(system: str, user: str, config, expect_json: bool) -> Dict[str, Any]:
    api_key = config.get_openai_api_key()
    if not api_key:
        raise RuntimeError(
            f"OpenAI API key not set. Export {config.openai.api_key_env} in your environment."
        )

    payload: Dict[str, Any] = {
        "model": config.openai.model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }
    if expect_json:
        payload["response_format"] = {"type": "json_object"}

    resp = requests.post(
        config.openai.endpoint,
        json=payload,
        timeout=config.openai.timeout_seconds,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
    )
    resp.raise_for_status()
    data = resp.json()

    content_str = data["choices"][0]["message"]["content"]
    usage = data.get("usage", {})
    tokens_in = usage.get("prompt_tokens", 0)
    tokens_out = usage.get("completion_tokens", 0)

    if expect_json:
        parsed = json.loads(content_str)
        return {"content": parsed, "tokens_in": tokens_in, "tokens_out": tokens_out}
    return {"content": content_str, "tokens_in": tokens_in, "tokens_out": tokens_out}
