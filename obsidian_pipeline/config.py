from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import yaml

CONFIG_PATH = Path(os.environ.get(
    "OBSIDIAN_PIPELINE_CONFIG",
    Path.home() / ".config" / "obsidian-pipeline" / "config.yaml"
))

PIPELINE_DIR = Path.home() / ".local" / "share" / "obsidian-pipeline"
TAXONOMY_PATH = PIPELINE_DIR / "config" / "taxonomy.yaml"
VAULT_STYLE_PATH = PIPELINE_DIR / "config" / "vault_style.md"


@dataclass
class OllamaConfig:
    endpoint: str
    model: str
    timeout_seconds: int


@dataclass
class LMStudioConfig:
    endpoint: str
    host: str
    model: str
    timeout_seconds: int


@dataclass
class OpenAIConfig:
    endpoint: str
    model: str
    api_key_env: str
    timeout_seconds: int
    daily_spend_limit_usd: float
    input_per_1m_tokens: float
    output_per_1m_tokens: float


@dataclass
class WatcherConfig:
    poll_interval_seconds: int
    min_file_age_seconds: int
    min_file_size_bytes: int


@dataclass
class Config:
    vault_path: Path
    inbox_subdir: str
    inbox_processed_subdir: str
    log_subdir: str
    default_backend: str
    owner_name: str
    create_stubs: bool
    archive_sources: bool
    lmstudio: LMStudioConfig
    ollama: OllamaConfig
    openai: OpenAIConfig
    watcher: WatcherConfig

    @property
    def inbox_path(self) -> Path:
        return self.vault_path / self.inbox_subdir

    @property
    def inbox_processed_path(self) -> Path:
        return self.vault_path / self.inbox_processed_subdir

    @property
    def log_path(self) -> Path:
        return self.vault_path / self.log_subdir / "pipeline.log"

    def get_openai_api_key(self) -> Optional[str]:
        return os.environ.get(self.openai.api_key_env)


def load_config(path: Path = CONFIG_PATH) -> Config:
    with open(path, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f)

    lmstudio_raw = raw.get("lmstudio", {})
    ollama_raw = raw.get("ollama", {})
    openai_raw = raw.get("openai", {})
    pricing = openai_raw.get("pricing", {})
    watcher_raw = raw.get("watcher", {})

    return Config(
        vault_path=Path(raw["vault_path"]),
        inbox_subdir=raw.get("inbox_subdir", "00-INBOX"),
        inbox_processed_subdir=raw.get("inbox_processed_subdir", "00-INBOX/_processed"),
        log_subdir=raw.get("log_subdir", "_SYSTEM"),
        default_backend=raw.get("default_backend", "lmstudio"),
        owner_name=raw.get("owner_name", ""),
        create_stubs=bool(raw.get("create_stubs", False)),
        archive_sources=bool(raw.get("archive_sources", False)),
        lmstudio=LMStudioConfig(
            endpoint=lmstudio_raw.get("endpoint", "http://localhost:1234/v1/chat/completions"),
            host=lmstudio_raw.get("host", "localhost:1234"),
            model=lmstudio_raw.get("model", ""),
            timeout_seconds=int(lmstudio_raw.get("timeout_seconds", 180)),
        ),
        ollama=OllamaConfig(
            endpoint=ollama_raw.get("endpoint", "http://localhost:11434/api/chat"),
            model=ollama_raw.get("model", "llama3"),
            timeout_seconds=int(ollama_raw.get("timeout_seconds", 180)),
        ),
        openai=OpenAIConfig(
            endpoint=openai_raw.get("endpoint", "https://api.openai.com/v1/chat/completions"),
            model=openai_raw.get("model", "gpt-4.1-mini"),
            api_key_env=openai_raw.get("api_key_env", "OPENAI_API_KEY"),
            timeout_seconds=int(openai_raw.get("timeout_seconds", 60)),
            daily_spend_limit_usd=float(openai_raw.get("daily_spend_limit_usd", 5.0)),
            input_per_1m_tokens=float(pricing.get("input_per_1m_tokens", 0.150)),
            output_per_1m_tokens=float(pricing.get("output_per_1m_tokens", 0.600)),
        ),
        watcher=WatcherConfig(
            poll_interval_seconds=int(watcher_raw.get("poll_interval_seconds", 30)),
            min_file_age_seconds=int(watcher_raw.get("min_file_age_seconds", 10)),
            min_file_size_bytes=int(watcher_raw.get("min_file_size_bytes", 5)),
        ),
    )


# Module-level singleton — loaded lazily
_config: Optional[Config] = None


def get_config() -> Config:
    global _config
    if _config is None:
        _config = load_config()
    return _config
