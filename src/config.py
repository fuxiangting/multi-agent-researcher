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
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any, Dict, Optional

import yaml


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _env(name: str, default: str = "") -> str:
    """Read an environment variable with a default."""
    return os.environ.get(name, default)


def _load_dotenv(path: Path) -> None:
    """Load ``KEY=value`` lines from a project-root ``.env`` if present.

    Existing shell/system environment variables win, so a temporary export
    never gets silently overridden by the file.  The file is gitignored.
    """
    if not path.exists():
        return
    try:
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            if line.startswith("export "):
                line = line[7:].strip()
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value
    except Exception:
        # A malformed .env must not prevent the app from starting; missing
        # keys simply fall back to config.yaml / offline mode.
        pass


def _expand(value: Any) -> Any:
    """Expand a ${ENV_VAR} placeholder."""
    if isinstance(value, str) and value.startswith("${") and value.endswith("}"):
        return _env(value[2:-1])
    return value


@dataclass
class TierSettings:
    """Provider/model overrides for one difficulty tier.

    A tier may point at a completely different provider (for example
    DeepSeek for easy/medium and OpenAI for hard).  ``tool_model`` is used by
    tool-calling agents when the reasoning model does not support function
    calling (e.g. DeepSeek reasoner -> DeepSeek chat).
    """

    provider: str = "openai"
    base_url: str = ""
    api_key: str = ""
    model: str = ""
    tool_model: str = ""
    temperature: float = 0.2
    max_tokens: int = 4096
    prompt_price: float = 0.0
    completion_price: float = 0.0


@dataclass
class LLMSettings:
    """Configuration for LLMSettings."""
    provider: str = "openai"
    base_url: str = "https://api.openai.com/v1"
    api_key: str = ""
    model: str = "gpt-4o-mini"
    planner_model: str = "gpt-4o-mini"
    worker_model: str = "gpt-4o-mini"
    # Difficulty-aware routing.  Set easy/medium/hard to models you can access.
    easy_model: str = "gpt-4o-mini"
    medium_model: str = "gpt-4o-mini"
    hard_model: str = "gpt-4o-mini"
    tool_model: str = ""
    difficulty_routing: bool = True
    easy_threshold: float = 0.30
    hard_threshold: float = 0.60
    temperature: float = 0.2
    max_tokens: int = 4096
    timeout: float = 120.0
    max_retries: int = 1
    # USD per 1M tokens, used only for the cost estimate in the dashboard.
    prompt_price: float = 0.15
    completion_price: float = 0.60
    # tier name -> provider/model overrides (easy / medium / hard)
    tiers: Dict[str, TierSettings] = field(default_factory=dict)

    def tier_active(self, tier: str) -> bool:
        """A tier is usable only when its provider has a real key.

        Cross-provider tiers must not silently borrow the default provider's
        key (that would send a DeepSeek key to Zhipu or vice versa).
        """
        cfg = self.tiers.get(tier)
        if not cfg:
            return False
        same_provider = not cfg.provider or cfg.provider.lower() == (self.provider or "").lower()
        if not same_provider:
            return bool(cfg.api_key.strip())
        return bool(cfg.api_key.strip() or self.api_key.strip())

    def model_for_tier(self, tier: str, kind: str = "question") -> str:
        """Model for tier."""
        cfg = self.tiers.get(tier)
        if cfg and self.tier_active(tier):
            if kind == "react" and cfg.tool_model:
                return cfg.tool_model
            if cfg.model:
                return cfg.model
        if kind == "react" and self.tool_model:
            return self.tool_model
        # If the tier is inactive, fall back to the default provider's model
        # (e.g. hard -> deepseek-v4-pro when ZHIPU_API_KEY is missing).
        return getattr(self, f"{tier}_model", self.worker_model)

    def provider_for_tier(self, tier: str) -> str:
        """Provider for tier."""
        cfg = self.tiers.get(tier)
        return cfg.provider if cfg and self.tier_active(tier) and cfg.provider else self.provider


@dataclass
class EmbeddingSettings:
    """Configuration for EmbeddingSettings."""
    provider: str = "auto"  # auto | openai | local
    model: str = "text-embedding-3-small"
    base_url: str = ""
    api_key: str = ""
    dim: int = 256
    # For APIs that support Matryoshka truncation (OpenAI text-embedding-3,
    # Zhipu embedding-3).  Leave false for fixed-dimension models (BGE-M3).
    send_dimensions: bool = False


@dataclass
class SearchSettings:
    """Configuration for SearchSettings."""
    provider: str = "auto"  # auto | tavily | duckduckgo | mock
    max_results: int = 5
    tavily_api_key: str = ""
    cache_size: int = 256
    cache_ttl: float = 900.0
    request_timeout: float = 25.0
    retries: int = 2


@dataclass
class MemorySettings:
    """Configuration for MemorySettings."""
    short_term_tokens: int = 2600
    semantic_tokens: int = 900
    context_tokens: int = 5200
    long_term_top_k: int = 3
    compact_ratio: float = 0.72
    embedding_dim: int = 256


@dataclass
class HarnessSettings:
    """Configuration for HarnessSettings."""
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
    """Configuration for Settings."""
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
        """Resolved mode."""
        if self.mode in ("real", "offline"):
            return self.mode
        keys = [self.llm.api_key] + [cfg.api_key for cfg in self.llm.tiers.values()]
        valid = [k.strip() for k in keys if k and k.strip() not in ("your-api-key", "sk-xxx")]
        return "real" if valid else "offline"

    @property
    def offline(self) -> bool:
        """Offline."""
        return self.resolved_mode == "offline"

    def ensure_dirs(self) -> None:
        """Ensure dirs."""
        for path in (
            self.harness.output_dir,
            self.harness.checkpoint_dir,
            self.harness.trace_dir,
        ):
            Path(path).mkdir(parents=True, exist_ok=True)
        Path(self.harness.audit_file).parent.mkdir(parents=True, exist_ok=True)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dict."""
        data = asdict(self)
        if data["llm"].get("api_key"):
            data["llm"]["api_key"] = "***"
        for cfg in data["llm"].get("tiers", {}).values():
            if cfg.get("api_key"):
                cfg["api_key"] = "***"
        if data["embedding"].get("api_key"):
            data["embedding"]["api_key"] = "***"
        if data["search"].get("tavily_api_key"):
            data["search"]["tavily_api_key"] = "***"
        return data


DEFAULT_PERMISSIONS: Dict[str, list] = {
    "searcher": [
        "search", "github_search", "arxiv_search", "read_page",
        "browser_open", "browser_extract", "note_finding", "http_request",
    ],
    "reader": ["read_page", "browser_open", "browser_extract", "extract_claims", "http_request"],
    "writer": ["save_report", "verify_citation", "extract_claims"],
    "solo_agent": [
        "search", "github_search", "arxiv_search", "read_page",
        "browser_open", "extract_claims",
    ],
    "coder": ["code_exec", "write_file", "read_file", "query_sqlite", "inspect_schema"],
    "architect": ["read_file", "write_file", "query_sqlite", "inspect_schema", "extract_claims"],
    "reviewer": ["read_file", "code_exec", "query_sqlite", "verify_citation", "extract_claims"],
    "tuner": ["code_exec", "read_file", "write_file", "query_sqlite", "inspect_schema"],
}


def _merge_dataclass(obj: Any, data: Dict[str, Any]) -> None:
    """Copy known YAML keys onto a dataclass instance."""
    for key, value in (data or {}).items():
        if hasattr(obj, key):
            setattr(obj, key, _expand(value))


def load_settings(
    path: Optional[str] = None,
    overrides: Optional[Dict[str, Any]] = None,
) -> Settings:
    """Load ``config.yaml`` plus environment overrides."""

    _load_dotenv(PROJECT_ROOT / ".env")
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

        # Parse nested per-tier provider overrides (easy / medium / hard).
        raw_tiers = (raw.get("llm") or {}).get("tiers") or {}
        tier_fields = {f.name for f in fields(TierSettings)}
        parsed_tiers: Dict[str, TierSettings] = {}
        for name, cfg in raw_tiers.items():
            if name not in ("easy", "medium", "hard") or not isinstance(cfg, dict):
                continue
            data = {k: _expand(v) for k, v in cfg.items() if k in tier_fields}
            parsed_tiers[name] = TierSettings(**data)
        settings.llm.tiers = parsed_tiers
        # Do NOT copy tier models into the top-level easy/medium/hard models:
        # a cross-provider tier may be inactive (missing key), and the top-level
        # model must remain the default provider's fallback.

    # Environment variables always win, so secrets never need to live in YAML.
    provider = (settings.llm.provider or "openai").lower()
    if provider == "deepseek":
        # DEEPSEEK_API_KEY is preferred; reusing OPENAI_API_KEY is a convenience
        # for setups where the only key in the environment is a DeepSeek key.
        settings.llm.api_key = (
            settings.llm.api_key
            or _env("DEEPSEEK_API_KEY", "")
            or _env("OPENAI_API_KEY", "")
        )
        settings.llm.base_url = settings.llm.base_url or _env(
            "DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1"
        )
        settings.llm.model = _env("DEEPSEEK_MODEL", "") or settings.llm.model
    elif provider in ("openai", ""):
        settings.llm.api_key = _env("OPENAI_API_KEY", "") or settings.llm.api_key
        settings.llm.base_url = _env("OPENAI_BASE_URL", "") or settings.llm.base_url
        settings.llm.model = _env("OPENAI_MODEL", "") or settings.llm.model
    else:
        # Any other OpenAI-compatible provider: ZHIPU_API_KEY,
        # SILICONFLOW_API_KEY, OPENROUTER_API_KEY, GEMINI_API_KEY, ...
        prefix = provider.upper().replace("-", "_")
        settings.llm.api_key = settings.llm.api_key or _env(f"{prefix}_API_KEY", "")
        settings.llm.base_url = settings.llm.base_url or _env(f"{prefix}_BASE_URL", "")
        settings.llm.model = _env(f"{prefix}_MODEL", "") or settings.llm.model
    # Empty env values from .env templates must not clobber YAML values.
    settings.embedding.base_url = _env("EMBEDDING_BASE_URL", "") or settings.embedding.base_url
    settings.embedding.api_key = _env("EMBEDDING_API_KEY", "") or settings.embedding.api_key
    settings.search.tavily_api_key = _env("TAVILY_API_KEY", "") or settings.search.tavily_api_key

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
