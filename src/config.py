"""Configuration loading and runtime settings.

The project supports three runtime modes:

``real``
    OpenAI-compatible LLM, real web search (Tavily / DuckDuckGo) and real
    embeddings.
``offline``
    Deterministic mock LLM / search / embeddings.  Used by the demo so every
    mechanism can be exercised without API keys.  It does *not* replace the
    real implementations -- they are selected automatically when credentials
    are present.
``auto``
    ``real`` when an API key is configured, otherwise ``offline``.
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional

import yaml


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


def _expand(value: Any) -> Any:
    if isinstance(value, str) and value.startswith("${") and value.endswith("}"):
        return _env(value[2:-1])
    return value


@dataclass
class LLMSettings:
    base_url: str = "https://api.openai.com/v1"
    api_key: str = ""
    model: str = "gpt-4o-mini"
    planner_model: str = "gpt-4o"
    worker_model: str = "gpt-4o-mini"
    temperature: float = 0.2
    max_tokens: int = 4096
    timeout: float = 120.0
    # USD per 1M tokens, used only for the cost estimate in the dashboard.
    prompt_price: float = 0.15
    completion_price: float = 0.60


@dataclass
class EmbeddingSettings:
    provider: str = "auto"  # auto | openai | local
    model: str = "text-embedding-3-small"
    dim: int = 256


@dataclass
class SearchSettings:
    provider: str = "auto"  # auto | tavily | duckduckgo | mock
    max_results: int = 5
    tavily_api_key: str = ""
    cache_size: int = 256
    cache_ttl: float = 900.0
    request_timeout: float = 25.0
    retries: int = 2


@dataclass
class MemorySettings:
    short_term_tokens: int = 2600
    semantic_tokens: int = 900
    context_tokens: int = 5200
    long_term_top_k: int = 3
    compact_ratio: float = 0.72
    embedding_dim: int = 256


@dataclass
class HarnessSettings:
    max_react_steps: int = 8
    repeat_limit: int = 2
    token_budget_per_task: int = 60000
    cost_budget_usd: float = 0.50
    heartbeat_interval: float = 0.35
    heartbeat_timeout: float = 1.2
    max_retries: int = 2
    node_timeout: float = 120.0
    max_loop_iterations: int = 4
    output_dir: str = "./output"
    checkpoint_dir: str = "./output/checkpoints"
    trace_dir: str = "./output/traces"
    audit_file: str = "./output/audit.jsonl"
    max_workers: int = 4
    require_citation: bool = True
    quality_threshold: float = 0.72


@dataclass
class Settings:
    mode: str = "auto"
    llm: LLMSettings = field(default_factory=LLMSettings)
    embedding: EmbeddingSettings = field(default_factory=EmbeddingSettings)
    search: SearchSettings = field(default_factory=SearchSettings)
    memory: MemorySettings = field(default_factory=MemorySettings)
    harness: HarnessSettings = field(default_factory=HarnessSettings)
    # agent -> allowed tools.  ``*`` grants every non-dangerous tool.
    permissions: Dict[str, list] = field(default_factory=dict)
    # Lessons produced by the self-evolution engine, injected into prompts.
    lessons: list = field(default_factory=list)
    config_path: str = field(default=str(PROJECT_ROOT / "config.yaml"), repr=False)

    @property
    def resolved_mode(self) -> str:
        if self.mode in ("real", "offline"):
            return self.mode
        key = self.llm.api_key.strip()
        return "real" if key and key not in ("your-api-key", "sk-xxx") else "offline"

    @property
    def offline(self) -> bool:
        return self.resolved_mode == "offline"

    def ensure_dirs(self) -> None:
        for path in (
            self.harness.output_dir,
            self.harness.checkpoint_dir,
            self.harness.trace_dir,
        ):
            Path(path).mkdir(parents=True, exist_ok=True)
        Path(self.harness.audit_file).parent.mkdir(parents=True, exist_ok=True)

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        if data["llm"].get("api_key"):
            data["llm"]["api_key"] = "***"
        if data["search"].get("tavily_api_key"):
            data["search"]["tavily_api_key"] = "***"
        return data


DEFAULT_PERMISSIONS: Dict[str, list] = {
    "searcher": ["search", "read_page", "browser_open", "browser_extract", "note_finding", "http_request"],
    "reader": ["read_page", "browser_open", "browser_extract", "extract_claims", "http_request"],
    "writer": ["save_report", "verify_citation", "extract_claims"],
    "solo_agent": ["search", "read_page", "browser_open", "extract_claims"],
    "coder": ["code_exec", "write_file", "read_file", "query_sqlite", "inspect_schema"],
    "architect": ["read_file", "write_file", "query_sqlite", "inspect_schema", "extract_claims"],
    "reviewer": ["read_file", "code_exec", "query_sqlite", "verify_citation", "extract_claims"],
    "tuner": ["code_exec", "read_file", "write_file", "query_sqlite", "inspect_schema"],
}


def _merge_dataclass(obj: Any, data: Dict[str, Any]) -> None:
    for key, value in (data or {}).items():
        if hasattr(obj, key):
            setattr(obj, key, _expand(value))


def load_settings(
    path: Optional[str] = None,
    overrides: Optional[Dict[str, Any]] = None,
) -> Settings:
    """Load ``config.yaml`` plus environment overrides."""

    settings = Settings()
    config_path = Path(path or PROJECT_ROOT / "config.yaml")
    settings.config_path = str(config_path)

    if config_path.exists():
        with open(config_path, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}
        _merge_dataclass(settings.llm, raw.get("llm", {}))
        _merge_dataclass(settings.embedding, raw.get("embedding", {}))
        _merge_dataclass(settings.search, raw.get("search", {}))
        _merge_dataclass(settings.memory, raw.get("memory", {}))
        _merge_dataclass(settings.harness, raw.get("harness", {}))
        settings.mode = raw.get("mode", settings.mode)
        settings.permissions = raw.get("permissions") or {}

    # Environment variables always win, so secrets never need to live in YAML.
    settings.llm.api_key = _env("OPENAI_API_KEY", settings.llm.api_key)
    settings.llm.base_url = _env("OPENAI_BASE_URL", settings.llm.base_url)
    settings.llm.model = _env("OPENAI_MODEL", settings.llm.model)
    settings.search.tavily_api_key = _env("TAVILY_API_KEY", settings.search.tavily_api_key)

    for key, value in (overrides or {}).items():
        if key == "mode":
            settings.mode = value
        elif key == "permissions":
            settings.permissions = value
        elif hasattr(settings, key):
            _merge_dataclass(getattr(settings, key), value)

    if not settings.permissions:
        settings.permissions = {k: list(v) for k, v in DEFAULT_PERMISSIONS.items()}

    settings.ensure_dirs()
    return settings
