"""Token counting helpers (tiktoken with a deterministic fallback)."""

from __future__ import annotations

from functools import lru_cache
from typing import Iterable

try:  # pragma: no cover - exercised when tiktoken is present
    import tiktoken

    _HAS_TIKTOKEN = True
except Exception:  # pragma: no cover
    _HAS_TIKTOKEN = False


@lru_cache(maxsize=8)
def _encoder(model: str):
    """Internal helper: encoder."""
    if not _HAS_TIKTOKEN:
        return None
    try:
        return tiktoken.encoding_for_model(model)
    except Exception:
        try:
            return tiktoken.get_encoding("cl100k_base")
        except Exception:
            return None


def count_tokens(text: str, model: str = "gpt-4o-mini") -> int:
    """Count tokens."""
    if not text:
        return 0
    enc = _encoder(model)
    if enc is not None:
        return len(enc.encode(text))
    # Conservative fallback: CJK ~1 token/char, latin ~1 token/4 chars.
    cjk = sum(1 for ch in text if "一" <= ch <= "鿿")
    return cjk + max(1, (len(text) - cjk) // 4)


def count_message_tokens(messages: Iterable[dict], model: str = "gpt-4o-mini") -> int:
    """Count message tokens."""
    total = 3
    for msg in messages:
        total += 4
        total += count_tokens(str(msg.get("content", "")), model)
        for call in msg.get("tool_calls") or []:
            total += count_tokens(str(call), model)
    return total
