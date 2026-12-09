"""Multi-level memory.

Three layers, each with a different fidelity/cost trade-off:

1. **Short-term** -- the recent conversation, verbatim, in a sliding window.
2. **Semantic**   -- lossy summaries of the middle of the conversation.
3. **Long-term**  -- FAISS vector index keyed by memory id; recalled on demand.

Compaction never splits an ``assistant(tool_calls) + tool`` group, because that
would make the next OpenAI call invalid.  The most recent messages are always
kept verbatim: summaries are only for the middle layer.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np

from ..config import MemorySettings
from ..utils.logger import get_logger
from ..utils.tokens import count_message_tokens, count_tokens

logger = get_logger("Memory")

try:  # faiss is installed in the conda environment
    import faiss  # type: ignore

    _HAS_FAISS = True
except Exception:  # pragma: no cover
    _HAS_FAISS = False


# ---------------------------------------------------------------------------
# Embeddings
# ---------------------------------------------------------------------------

class Embedder:
    """Abstract text embedding interface."""
    dim: int

    async def embed(self, texts: List[str]) -> List[List[float]]:
        """Embed."""
        raise NotImplementedError


class LocalHashEmbedding(Embedder):
    """Deterministic bag-of-features embedding used by the offline demo.

    It is deliberately simple but real: it maps CJK characters/words into a
    fixed-dimensional signed vector and L2-normalizes it, which makes FAISS
    recall meaningful for the demo without any external API.
    """

    _TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[一-鿿]")

    def __init__(self, dim: int = 256):
        """Initialize LocalHashEmbedding."""
        self.dim = dim

    def _tokens(self, text: str) -> List[str]:
        """Tokenize ASCII words, CJK characters and CJK bigrams."""
        tokens = [t.lower() for t in self._TOKEN_RE.findall(text)]
        # add CJK bigrams to capture a little word order
        cjk = [t for t in tokens if len(t) == 1 and "一" <= t <= "鿿"]
        bigrams = [cjk[i] + cjk[i + 1] for i in range(len(cjk) - 1)]
        return tokens + bigrams

    def _embed_one(self, text: str) -> List[float]:
        """Hash one text into a normalized local vector."""
        vec = np.zeros(self.dim, dtype=np.float32)
        for token in self._tokens(text):
            digest = hashlib.md5(token.encode("utf-8")).digest()
            idx = int.from_bytes(digest[:4], "little") % self.dim
            sign = 1.0 if digest[4] & 1 else -1.0
            vec[idx] += sign
        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec /= norm
        return vec.tolist()

    async def embed(self, texts: List[str]) -> List[List[float]]:
        """Hash texts into fixed-dimensional normalized vectors."""
        return [self._embed_one(t) for t in texts]


class OpenAIEmbedding(Embedder):
    """OpenAI-compatible embedding client (SiliconFlow/Jina/OpenAI)."""
    def __init__(self, settings, api_key: str, base_url: str, model: str, dim: int = 1536):
        """Initialize OpenAIEmbedding."""
        from openai import AsyncOpenAI

        self._client = AsyncOpenAI(api_key=api_key, base_url=base_url)
        self.model = model
        self.dim = dim
        self.send_dimensions = bool(getattr(settings.embedding, "send_dimensions", False))

    async def embed(self, texts: List[str]) -> List[List[float]]:
        """Call the embedding endpoint and return normalized vectors."""
        kwargs: Dict[str, Any] = {"model": self.model, "input": texts}
        if self.send_dimensions and self.dim:
            kwargs["dimensions"] = int(self.dim)
        response = await self._client.embeddings.create(**kwargs)
        vectors = [item.embedding for item in response.data]
        self.dim = len(vectors[0]) if vectors else self.dim
        return vectors


def build_embedder(settings) -> Embedder:
    """Build embedder."""
    if settings.offline or settings.embedding.provider == "local":
        return LocalHashEmbedding(settings.memory.embedding_dim)
    if settings.embedding.provider == "auto" and settings.llm.provider in ("deepseek", "zhipu"):
        # These providers do not expose an OpenAI-compatible embedding API.
        return LocalHashEmbedding(settings.memory.embedding_dim)

    api_key = settings.embedding.api_key
    base_url = settings.embedding.base_url
    # Only reuse the LLM key when the embedding endpoint is the same provider.
    # Mixing (e.g. Zhipu key + SiliconFlow URL) would produce a confusing 401.
    same_provider = not base_url or base_url.rstrip("/") == settings.llm.base_url.rstrip("/")
    if not api_key:
        if not same_provider:
            raise RuntimeError(
                "embedding.base_url is set but EMBEDDING_API_KEY is missing. "
                "Set EMBEDDING_API_KEY in .env, or use embedding.provider: local."
            )
        api_key = settings.llm.api_key
    return OpenAIEmbedding(
        settings,
        api_key=api_key,
        base_url=base_url or settings.llm.base_url,
        model=settings.embedding.model,
        dim=settings.embedding.dim,
    )


# ---------------------------------------------------------------------------
# Records and vector store
# ---------------------------------------------------------------------------

@dataclass
class MemoryRecord:
    """One stored memory item with an id and metadata."""
    memory_id: str
    role: str
    content: str
    kind: str = "message"
    ts: float = field(default_factory=time.time)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dict."""
        return {
            "memory_id": self.memory_id,
            "role": self.role,
            "content": self.content,
            "kind": self.kind,
            "ts": self.ts,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "MemoryRecord":
        """Build from dict."""
        return cls(**data)


class LongTermMemory:
    """FAISS-backed episodic store."""

    def __init__(self, embedder: Embedder, path: Optional[str] = None):
        """Initialize LongTermMemory."""
        self.embedder = embedder
        self.path = Path(path) if path else None
        self.records: Dict[str, MemoryRecord] = {}
        self._ids: List[str] = []
        self._index = None
        self._dim: Optional[int] = None
        if self.path:
            self.load()

    @property
    def size(self) -> int:
        """Size."""
        return len(self.records)

    def _ensure_index(self, dim: int) -> None:
        """Create or resize the FAISS index for a vector dimension."""
        if self._index is not None and self._dim == dim:
            return
        self._dim = dim
        if _HAS_FAISS:
            self._index = faiss.IndexFlatIP(dim)
        else:
            self._index = None

    async def add(self, records: List[MemoryRecord]) -> int:
        """Embed and store records in the FAISS index."""
        if not records:
            return 0
        vectors = await self.embedder.embed([r.content for r in records])
        arr = np.asarray(vectors, dtype=np.float32)
        if arr.ndim == 1:
            arr = arr.reshape(1, -1)
        self._ensure_index(arr.shape[1])
        if self._index is not None:
            self._index.add(arr)
        for record in records:
            if record.memory_id not in self.records:
                self._ids.append(record.memory_id)
            self.records[record.memory_id] = record
        return len(records)

    async def search(self, query: str, k: int = 3) -> List[Tuple[MemoryRecord, float]]:
        """Embed the query and return the top-k FAISS hits."""
        if not self.records or not query:
            return []
        vector = np.asarray(await self.embedder.embed([query]), dtype=np.float32)
        k = min(k, len(self.records))
        if self._index is not None and self._index.ntotal > 0:
            scores, indices = self._index.search(vector.reshape(1, -1), k)
            hits = []
            for score, idx in zip(scores[0], indices[0]):
                if idx < 0 or idx >= len(self._ids):
                    continue
                record = self.records.get(self._ids[idx])
                if record:
                    hits.append((record, float(score)))
            return hits
        # numpy fallback
        stored = np.asarray(
            [await self.embedder.embed([r.content]) for r in self.records.values()]
        )
        stored = np.asarray([v[0] for v in stored], dtype=np.float32)
        scores = stored @ vector[0]
        order = np.argsort(-scores)[:k]
        ids = list(self.records.keys())
        return [(self.records[ids[i]], float(scores[i])) for i in order]

    # ---------------------------------------------------------- persistence
    def save(self) -> None:
        """Persist data."""
        if not self.path:
            return
        self.path.mkdir(parents=True, exist_ok=True)
        with open(self.path / "records.json", "w", encoding="utf-8") as f:
            json.dump([r.to_dict() for r in self.records.values()], f, ensure_ascii=False)
        if _HAS_FAISS and self._index is not None:
            faiss.write_index(self._index, str(self.path / "index.faiss"))
        with open(self.path / "meta.json", "w", encoding="utf-8") as f:
            json.dump({"ids": self._ids, "dim": self._dim}, f)

    def load(self) -> None:
        """Load persisted data."""
        if not self.path or not self.path.exists():
            return
        records_file = self.path / "records.json"
        meta_file = self.path / "meta.json"
        if not records_file.exists() or not meta_file.exists():
            return
        try:
            with open(records_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.records = {r["memory_id"]: MemoryRecord.from_dict(r) for r in data}
            with open(meta_file, "r", encoding="utf-8") as f:
                meta = json.load(f)
            self._ids = meta.get("ids", [])
            self._dim = meta.get("dim")
            if _HAS_FAISS and (self.path / "index.faiss").exists():
                self._index = faiss.read_index(str(self.path / "index.faiss"))
        except Exception as exc:  # corrupted cache should never kill a run
            logger.warning("failed to load long-term memory: %s", exc)
            self.records, self._ids, self._index = {}, [], None


# ---------------------------------------------------------------------------
# Summarization
# ---------------------------------------------------------------------------

def extractive_summary(messages: List[Dict[str, Any]], max_chars: int = 600) -> str:
    """Extractive summary."""
    parts: List[str] = []
    for msg in messages:
        content = str(msg.get("content", "")).strip().replace("\n", " ")
        if not content:
            continue
        snippet = content[:180]
        parts.append(f"{msg.get('role', '?')}: {snippet}")
        if sum(len(p) for p in parts) >= max_chars:
            break
    text = " | ".join(parts)
    return text[:max_chars] + ("..." if len(text) > max_chars else "")


class LLMSummarizer:
    """LLM-backed context compressor with an extractive fallback."""
    def __init__(self, llm, model: str = "gpt-4o-mini"):
        """Initialize LLMSummarizer."""
        self.llm = llm
        self.model = model

    async def __call__(self, messages: List[Dict[str, Any]]) -> str:
        """Execute the callable."""
        transcript = extractive_summary(messages, max_chars=2400)
        response = await self.llm.chat(
            [
                {
                    "role": "system",
                    "content": (
                        "你是上下文压缩器。把下面的对话历史压缩成不超过 200 字的中文摘要，"
                        "保留：任务目标、关键结论、来源 URL、未决问题、已失败的尝试。"
                    ),
                },
                {"role": "user", "content": transcript},
            ],
            agent="summarizer",
            purpose="summarize",
            model=None,
            tier="easy",
            temperature=0.0,
            max_tokens=320,
        )
        return response.content.strip() or extractive_summary(messages)


# ---------------------------------------------------------------------------
# Layered memory
# ---------------------------------------------------------------------------

@dataclass
class CompactionResult:
    """Statistics for one memory compaction pass."""
    compacted: bool
    removed_messages: int
    summary: str = ""
    tokens_before: int = 0
    tokens_after: int = 0
    semantic_before: int = 0
    semantic_after: int = 0
    long_term_added: int = 0
    reason: str = ""


class LayeredMemory:
    """Three-level memory: short-term, semantic summaries and FAISS long-term."""
    def __init__(
        self,
        settings: MemorySettings,
        embedder: Embedder,
        *,
        system_prompt: str = "",
        summary_fn: Optional[Callable[[List[Dict[str, Any]]], Any]] = None,
        event_bus: Any = None,
        model: str = "gpt-4o-mini",
        long_term_path: Optional[str] = None,
        agent: str = "",
    ):
        """Initialize LayeredMemory."""
        self.settings = settings
        self.embedder = embedder
        self.system_prompt = system_prompt
        self.summary_fn = summary_fn or extractive_summary
        self.event_bus = event_bus
        self.model = model
        self.agent = agent
        self.long_term = LongTermMemory(embedder, long_term_path)
        self.short_term: List[Dict[str, Any]] = []
        self.semantic: List[Dict[str, Any]] = []  # {memory_id, content, ts}

    # ----------------------------------------------------------- basic ops
    def append(self, role: str, content: str, **extra: Any) -> Dict[str, Any]:
        """Append."""
        message: Dict[str, Any] = {
            "role": role,
            "content": content,
            "_memory_id": f"mem_{uuid.uuid4().hex[:10]}",
        }
        message.update(extra)
        self.short_term.append(message)
        return message

    def append_message(self, message: Dict[str, Any]) -> Dict[str, Any]:
        """Append message."""
        message.setdefault("_memory_id", f"mem_{uuid.uuid4().hex[:10]}")
        self.short_term.append(message)
        return message

    def tokens(self, messages: Optional[List[Dict[str, Any]]] = None) -> int:
        """Tokens."""
        messages = self.short_term if messages is None else messages
        return count_message_tokens(messages, self.model)

    def _semantic_tokens(self) -> int:
        """Count tokens in the semantic summary layer."""
        return sum(count_tokens(item["content"], self.model) + 8 for item in self.semantic)

    # --------------------------------------------------------- compaction
    @staticmethod
    def _groups(messages: List[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
        """Group messages so tool_calls and tool results are never split."""
        groups: List[List[Dict[str, Any]]] = []
        i = 0
        while i < len(messages):
            msg = messages[i]
            group = [msg]
            i += 1
            if msg.get("role") == "assistant" and msg.get("tool_calls"):
                while i < len(messages) and messages[i].get("role") == "tool":
                    group.append(messages[i])
                    i += 1
            groups.append(group)
        return groups

    async def compact(self, reason: str = "auto") -> CompactionResult:
        """Compress middle history into a semantic summary and FAISS long-term vectors."""
        tokens_before = self.tokens() + self._semantic_tokens()
        short_tokens = self.tokens()
        if short_tokens <= self.settings.short_term_tokens and tokens_before <= self.settings.context_tokens:
            return CompactionResult(False, 0, tokens_before=tokens_before, tokens_after=tokens_before)

        groups = self._groups(self.short_term)
        keep_budget = max(200, int(self.settings.short_term_tokens * 0.55))
        kept: List[List[Dict[str, Any]]] = []
        kept_tokens = 0
        for group in reversed(groups):
            group_tokens = count_message_tokens(group, self.model)
            if kept and kept_tokens + group_tokens > keep_budget:
                break
            kept.insert(0, group)
            kept_tokens += group_tokens

        if not kept:
            kept = [groups[-1]]
            kept_tokens = count_message_tokens(groups[-1], self.model)

        old_groups = groups[: len(groups) - len(kept)]
        old_messages = [m for g in old_groups for m in g]

        if not old_messages:
            # A single huge message. Hard-truncate it deterministically.
            oversized = self.short_term[-1]
            content = str(oversized.get("content", ""))
            allowed = max(400, self.settings.short_term_tokens // 2)
            shortened = content[: allowed * 3]
            oversized["content"] = shortened + "\n[context truncated]"
            self._emit("context_truncated", reason="single_message", original_chars=len(content))
            tokens_after = self.tokens() + self._semantic_tokens()
            return CompactionResult(
                True,
                0,
                summary="(single message truncated)",
                tokens_before=tokens_before,
                tokens_after=tokens_after,
                reason="hard-truncate",
            )

        summary = await self._summarize(old_messages)
        self.semantic.append(
            {
                "memory_id": f"sem_{uuid.uuid4().hex[:10]}",
                "content": summary,
                "ts": time.time(),
            }
        )
        records = [
            MemoryRecord(
                memory_id=m.get("_memory_id", f"mem_{uuid.uuid4().hex[:10]}"),
                role=str(m.get("role", "?")),
                content=str(m.get("content", "")),
                metadata={k: v for k, v in m.items() if k not in ("role", "content", "_memory_id")},
            )
            for m in old_messages
        ]
        added = await self.long_term.add(records)
        self.short_term = [m for g in kept for m in g]

        # keep the semantic layer bounded too
        while self._semantic_tokens() > self.settings.semantic_tokens and len(self.semantic) > 1:
            merged = self.semantic[:-1]
            text = " / ".join(item["content"] for item in merged)
            compact_text = text[: max(200, self.settings.semantic_tokens * 2)]
            await self.long_term.add(
                [
                    MemoryRecord(
                        memory_id=item["memory_id"],
                        role="summary",
                        content=item["content"],
                        kind="summary",
                        ts=item["ts"],
                    )
                    for item in merged
                ]
            )
            self.semantic = [
                {
                    "memory_id": f"sem_{uuid.uuid4().hex[:10]}",
                    "content": f"(合并摘要) {compact_text}",
                    "ts": time.time(),
                }
            ]

        tokens_after = self.tokens() + self._semantic_tokens()
        result = CompactionResult(
            compacted=True,
            removed_messages=len(old_messages),
            summary=summary,
            tokens_before=tokens_before,
            tokens_after=tokens_after,
            semantic_before=len(self.semantic) - 1,
            semantic_after=len(self.semantic),
            long_term_added=added,
            reason=reason,
        )
        self._emit(
            "memory_compacted",
            reason=reason,
            removed_messages=result.removed_messages,
            tokens_before=tokens_before,
            tokens_after=tokens_after,
            long_term_added=added,
            summary=summary[:180],
        )
        return result

    async def _summarize(self, messages: List[Dict[str, Any]]) -> str:
        """Summarize a batch of old messages."""
        result = self.summary_fn(messages)
        if asyncio.iscoroutine(result):
            result = await result
        return str(result).strip()

    # -------------------------------------------------------------- context
    async def recall(self, query: str, k: Optional[int] = None) -> List[Tuple[MemoryRecord, float]]:
        """Embed the query and retrieve relevant long-term memory."""
        hits = await self.long_term.search(query, k or self.settings.long_term_top_k)
        if hits:
            self._emit(
                "memory_recalled",
                query=query[:80],
                hits=[{"content": r.content[:80], "score": round(s, 3)} for r, s in hits],
            )
        return hits

    def get_messages(self, *, recall_note: str = "") -> List[Dict[str, Any]]:
        """Build the LLM context under the hard token budget."""
        messages: List[Dict[str, Any]] = []
        if self.system_prompt:
            messages.append({"role": "system", "content": self.system_prompt})
        if recall_note:
            messages.append({"role": "system", "content": f"[长期记忆召回]\n{recall_note}"})
        for item in self.semantic:
            messages.append({"role": "system", "content": f"[历史摘要] {item['content']}"})
        messages.extend({k: v for k, v in m.items() if not k.startswith("_")} for m in self.short_term)

        # hard budget: drop oldest semantic summaries, then oldest groups
        budget = self.settings.context_tokens
        while count_message_tokens(messages, self.model) > budget and len(messages) > 2:
            drop_idx = None
            for i, msg in enumerate(messages):
                if msg.get("content", "").startswith("[历史摘要]"):
                    drop_idx = i
                    break
            if drop_idx is None:
                # drop the oldest non-system group while keeping the final message
                for i, msg in enumerate(messages):
                    if msg.get("role") != "system" and i < len(messages) - 1:
                        drop_idx = i
                        break
            if drop_idx is None:
                break
            dropped = messages.pop(drop_idx)
            self._emit("context_truncated", reason="budget", dropped_role=dropped.get("role"))
        return messages

    # -------------------------------------------------------------- reports
    def snapshot(self) -> Dict[str, Any]:
        """Return a point-in-time metrics/health snapshot."""
        return {
            "agent": self.agent,
            "short_term_messages": len(self.short_term),
            "short_term_tokens": self.tokens(),
            "semantic_summaries": len(self.semantic),
            "semantic_tokens": self._semantic_tokens(),
            "long_term_records": self.long_term.size,
            "context_tokens": self.settings.context_tokens,
        }

    def summary_preview(self, limit: int = 3) -> List[str]:
        """Summary preview."""
        return [item["content"][:160] for item in self.semantic[-limit:]]

    def clear(self) -> None:
        """Clear stored state."""
        self.short_term.clear()
        self.semantic.clear()

    def _emit(self, type_: str, **data: Any) -> None:
        """Emit an event if an event bus is attached."""
        if self.event_bus:
            self.event_bus.emit(type_, agent=self.agent, **data)
