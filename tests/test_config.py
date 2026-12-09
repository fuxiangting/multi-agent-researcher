from __future__ import annotations

import os
from pathlib import Path

from src.config import PROJECT_ROOT, _load_dotenv, load_settings


def test_dotenv_loader(tmp_path, monkeypatch):
    """Test dotenv loader."""
    monkeypatch.delenv("MA_TEST_KEY", raising=False)
    monkeypatch.delenv("MA_TEST_KEY2", raising=False)
    path = tmp_path / ".env"
    path.write_text(
        "# comment\n"
        "MA_TEST_KEY=abc\n"
        "export MA_TEST_KEY2='xyz'\n"
        "EMPTY=\n",
        encoding="utf-8",
    )
    _load_dotenv(path)
    assert os.environ["MA_TEST_KEY"] == "abc"
    assert os.environ["MA_TEST_KEY2"] == "xyz"
    assert os.environ["EMPTY"] == ""


def test_dotenv_does_not_override_shell_env(tmp_path, monkeypatch):
    """Test dotenv does not override shell env."""
    monkeypatch.setenv("MA_TEST_KEY", "from-shell")
    path = tmp_path / ".env"
    path.write_text("MA_TEST_KEY=from-file\n", encoding="utf-8")
    _load_dotenv(path)
    assert os.environ["MA_TEST_KEY"] == "from-shell"


def test_free_profile_parses():
    """Test free profile parses."""
    profile = PROJECT_ROOT / "config.free.yaml"
    if not profile.exists():
        return
    settings = load_settings(path=str(profile))
    assert settings.llm.provider == "zhipu"
    assert settings.llm.easy_model == "glm-4-flash"
    assert settings.llm.hard_model == "glm-4.5-flash"
    assert settings.llm.tiers["hard"].tool_model == "glm-4-flash"
    assert settings.embedding.model == "embedding-3"
    assert settings.embedding.base_url.startswith("https://open.bigmodel.cn")
    assert settings.embedding.send_dimensions is True


def test_siliconflow_profile_parses():
    """Test siliconflow profile parses."""
    profile = PROJECT_ROOT / "config.siliconflow.yaml"
    if not profile.exists():
        return
    settings = load_settings(path=str(profile))
    assert settings.llm.provider == "siliconflow"
    assert settings.llm.easy_model == "deepseek-ai/DeepSeek-V4.1-Flash"
    assert settings.llm.hard_model == "deepseek-ai/DeepSeek-V4-Pro"
    assert settings.embedding.model == "BAAI/bge-m3"
    assert settings.embedding.base_url == "https://api.siliconflow.cn/v1"
