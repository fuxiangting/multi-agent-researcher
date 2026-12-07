from __future__ import annotations

import os

from src.config import _load_dotenv


def test_dotenv_loader(tmp_path, monkeypatch):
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
    monkeypatch.setenv("MA_TEST_KEY", "from-shell")
    path = tmp_path / ".env"
    path.write_text("MA_TEST_KEY=from-file\n", encoding="utf-8")
    _load_dotenv(path)
    assert os.environ["MA_TEST_KEY"] == "from-shell"
