"""Deterministic fixture corpus for the offline demo.

The corpus is real enough for the demo to exercise retrieval, reading, citation
and evaluation.  It is only used when the runtime is in ``offline`` mode; real
runs use live search and live pages.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

SECTIONS = ["摘要", "关键发现", "技术细节", "风险", "参考来源"]

TOPICS: List[Dict[str, Any]] = [
    {
        "topic": "RAG 技术最新进展",
        "aliases": ["rag", "retrieval", "检索增强", "检索"],
        "keywords": ["混合检索", "BM25", "重排", "引用", "幻觉", "知识图谱", "延迟", "向量"],
        "subquestions": [
            "RAG 的核心架构与最新进展",
            "RAG 的混合检索、BM25 与重排",
            "RAG 的知识图谱增强、引用溯源与幻觉检测",
        ],
    },
    {
        "topic": "多智能体协作的工程挑战",
        "aliases": ["multi-agent", "多智能体", "多agent", "a2a", "协作"],
        "keywords": ["A2A", "消息队列", "幂等", "心跳", "上下文", "规划", "死循环", "评测"],
        "subquestions": [
            "多智能体协作的架构与职责划分",
            "A2A 协议、消息队列、幂等与心跳检测",
            "上下文管理、死循环治理与效果评测",
        ],
    },
    {
        "topic": "Agent 记忆机制设计",
        "aliases": ["记忆", "memory", "长期记忆", "短期记忆"],
        "keywords": ["短期记忆", "长期记忆", "FAISS", "摘要", "向量", "上下文", "召回", "压缩"],
        "subquestions": [
            "Agent 的三级记忆架构与职责",
            "上下文压缩与语义摘要的工程实现",
            "向量召回、记忆治理与一致性",
        ],
    },
]

DOCS: List[Dict[str, Any]] = [
    # ---------------------------------------------------------------- RAG
    {
        "url": "https://example.org/rag/overview",
        "title": "RAG 2.0：从检索增强到证据编排",
        "topic": "RAG 技术最新进展",
        "tags": ["rag", "架构", "向量", "检索", "最新进展"],
        "content": (
            "RAG 2.0 把一次性检索改造成证据编排：查询改写、混合召回、重排、引用校验与生成解耦。"
            "典型链路是 BM25 与稠密向量并行召回，再用 CrossEncoder 重排，最后把证据编号交给生成器引用。"
            "在 500 条专利检索评测集上，混合召回相比单一向量召回把 Top-10 命中率从 78% 提升到 91%，"
            "端到端响应时间控制在 5 秒内。"
        ),
    },
    {
        "url": "https://example.org/rag/hybrid-rerank",
        "title": "混合检索与重排：BM25 + 向量 + CrossEncoder",
        "topic": "RAG 技术最新进展",
        "tags": ["rag", "混合检索", "BM25", "重排", "向量", "RRF"],
        "content": (
            "BM25 擅长精确术语与数值，稠密向量擅长语义改写，二者量纲不同，常用 RRF 按排名融合。"
            "融合后候选集扩大到 top-50，再交给 CrossEncoder 重排到 top-5，能显著降低无关证据进入上下文。"
            "工程上要控制送入重排的候选数量一致，否则消融实验会被候选规模污染；"
            "离线评测同时报告 Hit@10、MRR 与 Precision@1，避免只报宽口径指标。"
        ),
    },
    {
        "url": "https://example.org/rag/graph-hallucination",
        "title": "知识图谱增强与四维幻觉检测",
        "topic": "RAG 技术最新进展",
        "tags": ["rag", "知识图谱", "幻觉", "引用", "实体链接"],
        "content": (
            "专业术语歧义会让分词器把“碳酸锂”拆成“碳酸”和“锂”，召回因此漂移。"
            "做法是用领域知识图谱做实体链接，把中英文 query 统一到同一节点，再做邻居扩展召回。"
            "生成后执行四维幻觉检测：数值、引用、事实核查、逻辑一致性；评测集命中率约 8%，"
            "人工抽检确认检测器自身误报约 1%。每条结论必须带 [S#] 引用，缺少来源的数字断言会被标红。"
        ),
    },
    # ---------------------------------------------------------- multi-agent
    {
        "url": "https://example.org/multi-agent/architecture",
        "title": "Planner + Worker：多智能体的职责边界",
        "topic": "多智能体协作的工程挑战",
        "tags": ["multi-agent", "规划", "架构", "职责", "planner", "worker"],
        "content": (
            "拆分的边界不是越多越好，而是职责能否独立描述、上下文能否隔离。"
            "单 Agent 塞入 20 多个工具后 prompt 维护崩溃、上下文爆炸；拆成 Planner 与多个 Worker 后，"
            "每个 Worker 的 prompt 更短、上下文更干净，并且可以横向扩展检索源。"
            "代价是编排复杂度、通信开销与调试难度上升，问题会出现在消息链路而不是函数调用栈里。"
        ),
    },
    {
        "url": "https://example.org/multi-agent/a2a",
        "title": "A2A 协议：消息队列、幂等与心跳",
        "topic": "多智能体协作的工程挑战",
        "tags": ["multi-agent", "A2A", "消息队列", "幂等", "心跳", "JSON"],
        "content": (
            "A2A 消息采用严格 JSON：类型、消息 ID、发送方、接收方、负载、时间戳，缺字段直接拒收。"
            "四类消息覆盖任务下发、结果返回、错误与心跳。message_id 幂等去重保证同一意图只执行一次，"
            "重试不会重复扣费。消息队列把直接调用解耦：某个 Worker 挂了不会把超时传导给整个系统。"
            "心跳超时会把失联 Agent 标记为 dead，由 Planner 重新分派或降级。"
        ),
    },
    {
        "url": "https://example.org/multi-agent/context-eval",
        "title": "上下文、死循环治理与五件套评测",
        "topic": "多智能体协作的工程挑战",
        "tags": ["multi-agent", "上下文", "死循环", "评测", "ReAct", "记忆"],
        "content": (
            "ReAct 的失控风险交给确定性代码管：最大步数、重复模式检测（同一工具同一参数反复调用）、"
            "token 动态截断，三层闸都不依赖模型自觉。上下文采用分层截断：最近消息逐字保留，"
            "中间层摘要化，最老的内容向量化进长期记忆。评测五件套包括任务完成率、报告质量分、"
            "工具调用有效率、效率指标（ReAct 轮数、token、延迟）以及单 Agent vs 多 Agent 基线。"
        ),
    },
    # ------------------------------------------------------------- memory
    {
        "url": "https://example.org/memory/three-tier",
        "title": "三级记忆：短期、语义摘要与长期向量",
        "topic": "Agent 记忆机制设计",
        "tags": ["记忆", "短期记忆", "长期记忆", "摘要", "FAISS", "架构"],
        "content": (
            "三级记忆的分工是保真度与成本的权衡：短期记忆保存最近对话原文，逐字精确；"
            "语义记忆把中间历史压缩成摘要，有损但便宜；长期记忆把原始片段向量化存入 FAISS，按需召回。"
            "热路径走专列、冷数据走 JSON：高频字段（id、时间、类型）独立存储，正文与扩展放 JSON，"
            "FAISS 只存向量并用 id 关联。摘要只用于中间层，最近的指令与工具结果永远保留原文。"
        ),
    },
    {
        "url": "https://example.org/memory/compression",
        "title": "上下文压缩与 L1/L2/L3 协同",
        "topic": "Agent 记忆机制设计",
        "tags": ["记忆", "上下文", "压缩", "摘要", "token", "预算"],
        "content": (
            "上下文超限时按“保留最近、中间摘要、最老丢弃”处理；压缩前先按 token 预算切分，"
            "不能把 assistant 的 tool_calls 与其 tool 结果拆开，否则下一次模型调用非法。"
            "语义摘要要保留任务目标、关键结论、来源 URL、未决问题与失败尝试，避免重复踩坑。"
            "压缩后 token 从 9000 降到 3200 可以把上下文窗口让给新的工具结果。"
        ),
    },
    {
        "url": "https://example.org/memory/recall",
        "title": "向量召回、记忆治理与一致性",
        "topic": "Agent 记忆机制设计",
        "tags": ["记忆", "FAISS", "向量", "召回", "一致性", "治理"],
        "content": (
            "长期记忆用 FAISS IndexFlatIP 存归一化向量，按 id 关联原始记录，召回时返回 top-k 并带相似度。"
            "记忆不能只增不减：重复事实要合并，低价值记忆要降权，摘要与原文要保持可追溯。"
            "跨会话记忆必须做版本隔离与幂等写入，避免更新期间读到半成品；"
            "召回结果只作为提示注入，不得覆盖当前任务的直接观察。"
        ),
    },
]


def _normalize(text: str) -> str:
    """Lowercase and normalize fixture text."""
    return text.lower()


def _tokens(text: str) -> List[str]:
    """Tokenize ASCII words, CJK characters and CJK bigrams."""
    text = _normalize(text)
    ascii_tokens = re.findall(r"[a-z0-9_]+", text)
    cjk = re.findall(r"[一-鿿]", text)
    bigrams = ["".join(cjk[i:i + 2]) for i in range(len(cjk) - 1)]
    return ascii_tokens + cjk + bigrams


def _topic_for(topic: str) -> Optional[Dict[str, Any]]:
    """Find the fixture topic matching a text."""
    lowered = _normalize(topic)
    for item in TOPICS:
        if item["topic"] in topic:
            return item
        if any(alias in lowered for alias in item["aliases"]):
            return item
    return None


def topic_for_text(text: str) -> Optional[Dict[str, Any]]:
    """Topic for text."""
    return _topic_for(text)


def _score(query: str, doc: Dict[str, Any]) -> float:
    """Score a fixture document against a query."""
    tokens = set(_tokens(query))
    if not tokens:
        return 0.0
    tags = {t.lower() for t in doc["tags"]}
    title = _normalize(doc["title"])
    content = _normalize(doc["content"])
    score = 0.0
    for token in tokens:
        if token in tags:
            score += 3.0
        if token in title:
            score += 2.0
        if token in content:
            score += 1.0
    topic = _topic_for(query)
    if topic and doc["topic"] == topic["topic"]:
        score += 2.5
    return score


def mock_search(query: str, max_results: int = 4) -> List[Dict[str, Any]]:
    """Mock search."""
    scored = sorted((( _score(query, doc), doc) for doc in DOCS), key=lambda x: -x[0])
    selected = [doc for score, doc in scored if score > 0][:max_results]
    if not selected:
        topic = _topic_for(query)
        pool = [d for d in DOCS if not topic or d["topic"] == topic["topic"]]
        selected = pool[:max_results]
    return [
        {
            "title": doc["title"],
            "url": doc["url"],
            "snippet": doc["content"][:180] + "...",
            "source": "fixture",
        }
        for doc in selected
    ]


def lookup_url(url: str) -> Optional[Dict[str, Any]]:
    """Lookup url."""
    for doc in DOCS:
        if doc["url"] == url:
            return doc
    return None


def plan_for_topic(topic: str) -> List[str]:
    """Plan for topic."""
    item = _topic_for(topic)
    if item:
        return list(item["subquestions"])
    return [
        f"{topic} 的核心概念与最新进展",
        f"{topic} 的关键技术路线与实现要点",
        f"{topic} 的工程挑战与最佳实践",
    ]


def expected_for_topic(topic: str) -> Dict[str, Any]:
    """Expected for topic."""
    item = _topic_for(topic)
    keywords = list(item["keywords"]) if item else []
    return {
        "keywords": keywords,
        "sections": SECTIONS,
        "subquestions": list(item["subquestions"]) if item else plan_for_topic(topic),
    }


def demo_topics() -> List[str]:
    """Demo topics."""
    return [item["topic"] for item in TOPICS]


# --------------------------------------------------------------- software
DESIGN_MD = """# 告警分析服务设计

## 目标
实现 `analyze_incidents(rows, threshold=90.0)`，统计 CPU 超阈值告警次数并按设备聚合。

## 模块与接口
- 输入：`rows` 为字典列表，每条包含 `device` 与 `cpu`。
- 输出：`{"total": int, "by_device": {device: count}}`。
- 校验：rows 必须是 list；每行动 dict；device 非空；cpu 可转 float；threshold 在 0-100。

## 边界与失败处理
- 空列表返回 total=0。
- 非法输入抛 TypeError/ValueError，不做静默容错。

## 验收标准
- 正常数据统计正确。
- 空列表、缺字段、非法 threshold 均被拒绝。
"""

CODE_V1 = '''def analyze_incidents(rows, threshold=90.0):
    counts = {}
    for row in rows:
        if row["cpu"] > threshold:
            device = row["device"]
            counts[device] = counts.get(device, 0) + 1
    return {"total": sum(counts.values()), "by_device": counts}


if __name__ == "__main__":
    data = [
        {"device": "PE-1", "cpu": 97.5},
        {"device": "PE-1", "cpu": 95.1},
        {"device": "PE-2", "cpu": 88.0},
    ]
    print(analyze_incidents(data))
'''

CODE_V2 = '''def analyze_incidents(rows, threshold=90.0):
    if not isinstance(rows, list):
        raise TypeError("rows must be a list")
    if not isinstance(threshold, (int, float)) or not 0 <= float(threshold) <= 100:
        raise ValueError("threshold must be between 0 and 100")
    counts = {}
    for row in rows:
        if not isinstance(row, dict):
            raise TypeError("each row must be a dict")
        device = str(row.get("device", "")).strip()
        if not device:
            raise ValueError("device is required")
        if "cpu" not in row:
            raise ValueError("cpu is required")
        try:
            cpu = float(row["cpu"])
        except (TypeError, ValueError) as exc:
            raise ValueError("cpu must be numeric") from exc
        if cpu > float(threshold):
            counts[device] = counts.get(device, 0) + 1
    return {"total": sum(counts.values()), "by_device": counts}


if __name__ == "__main__":
    data = [
        {"device": "PE-1", "cpu": 97.5},
        {"device": "PE-1", "cpu": 95.1},
        {"device": "PE-2", "cpu": 88.0},
    ]
    print(analyze_incidents(data))
'''

TEST_GOOD = '''
from solution import analyze_incidents

rows = [
    {"device": "PE-1", "cpu": 97.5},
    {"device": "PE-1", "cpu": 95.1},
    {"device": "PE-2", "cpu": 88.0},
]
result = analyze_incidents(rows)
assert result == {"total": 2, "by_device": {"PE-1": 2}}, result
assert analyze_incidents([], 90.0) == {"total": 0, "by_device": {}}
print("ALL_TESTS_PASSED")
'''

TEST_REVIEW = '''
from solution import analyze_incidents

# functional
rows = [{"device": "PE-1", "cpu": 97.5}, {"device": "PE-1", "cpu": 95.1}]
assert analyze_incidents(rows)["total"] == 2
assert analyze_incidents([]) == {"total": 0, "by_device": {}}

# boundary: non-list input must be rejected explicitly
try:
    analyze_incidents("not-a-list")
    raise AssertionError("non-list input was accepted")
except TypeError:
    pass

# boundary: invalid threshold must be rejected explicitly
try:
    analyze_incidents([], 120)
    raise AssertionError("invalid threshold was accepted")
except ValueError:
    pass

# boundary: missing cpu must be rejected
try:
    analyze_incidents([{"device": "PE-1"}])
    raise AssertionError("missing cpu was accepted")
except (KeyError, ValueError, TypeError):
    pass

print("ALL_TESTS_PASSED")
'''
