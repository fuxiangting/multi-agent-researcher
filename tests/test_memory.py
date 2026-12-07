from __future__ import annotations

from src.config import MemorySettings
from src.core.memory import LayeredMemory, LocalHashEmbedding


async def test_layered_memory_compacts_and_recalls():
    """Test layered memory compacts and recalls."""
    settings = MemorySettings(
        short_term_tokens=300,
        semantic_tokens=200,
        context_tokens=520,
        long_term_top_k=3,
        embedding_dim=128,
    )
    memory = LayeredMemory(settings, LocalHashEmbedding(128), agent="test")
    for i in range(24):
        memory.append("user" if i % 2 == 0 else "assistant", f"第{i}轮：RAG 混合检索与 FAISS 向量记忆。" * 3)
    before = memory.snapshot()
    result = await memory.compact(reason="test")
    after = memory.snapshot()

    assert result.compacted
    assert result.long_term_added > 0
    assert after["long_term_records"] > 0
    assert after["short_term_messages"] < before["short_term_messages"]
    assert after["semantic_summaries"] >= 1

    hits = await memory.recall("FAISS 向量 记忆", 3)
    assert hits

    context = memory.get_messages()
    assert memory.tokens(context) <= settings.context_tokens + 80
    assert any("第23轮" in str(m.get("content", "")) for m in context)


async def test_memory_keeps_recent_messages_verbatim():
    """Test memory keeps recent messages verbatim."""
    settings = MemorySettings(short_term_tokens=120, semantic_tokens=120, context_tokens=240, embedding_dim=64)
    memory = LayeredMemory(settings, LocalHashEmbedding(64), agent="test")
    for i in range(10):
        memory.append("user", f"message-{i}-" + "x" * 80)
    await memory.compact()
    recent = memory.short_term[-1]["content"]
    assert "message-9" in recent
