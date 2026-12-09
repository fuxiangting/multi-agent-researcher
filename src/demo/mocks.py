"""Deterministic mock LLM behaviours for the offline demo.

These are *not* used in real mode.  They drive the same agents, tools, A2A bus,
ReAct guards, memory and workflow engine as the real LLM would, so the demo
exercises the whole harness rather than a separate code path.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

from ..runtime.llm import LLMResponse, MockContext, MockLLM, mock_final, mock_tool
from . import fixtures


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _text(value: Any) -> str:
    """Convert a value to a string safely."""
    return str(value or "")


def _all_text(ctx: MockContext) -> str:
    """Join all message contents for prompt parsing."""
    return "\n".join(_text(m.get("content")) for m in ctx.messages)


def _task_text(ctx: MockContext) -> str:
    """Return the original task text, skipping harness/recall messages."""
    for msg in ctx.messages:
        if msg.get("role") == "user":
            content = _text(msg.get("content"))
            if content.startswith("[HARNESS]") or content.startswith("[长期记忆召回]"):
                continue
            return content
    return ""


def _tool_messages(ctx: MockContext) -> List[str]:
    """Return tool observation contents in order."""
    return [_text(m.get("content")) for m in ctx.messages if m.get("role") == "tool"]


def _json(payload: str) -> Optional[Any]:
    """Parse a tool observation payload as JSON, returning None on failure."""
    text = payload.strip()
    if "```" in text:
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
    try:
        return json.loads(text)
    except Exception:  # noqa: BLE001
        return None


def _last_json(ctx: MockContext) -> Optional[Any]:
    """Return the most recent parsed tool observation."""
    for raw in reversed(_tool_messages(ctx)):
        data = _json(raw)
        if data is not None:
            return data
    return None


def _sentences(text: str, limit: int = 3) -> List[str]:
    """Split text into the first N non-trivial sentences."""
    cleaned = re.sub(r"\s+", " ", text or "").strip()
    parts = [p.strip() for p in re.split(r"[。！？]", cleaned) if len(p.strip()) > 12]
    return parts[:limit]


def _extract_topic(text: str) -> str:
    """Extract a topic name from a prompt."""
    match = re.search(r"主题[:：]\s*(.+)", text)
    if match:
        return match.group(1).strip().splitlines()[0]
    item = fixtures.topic_for_text(text)
    return item["topic"] if item else text.strip().splitlines()[0][:60]


def _urls(text: str) -> List[str]:
    """Extract URLs from text."""
    return [u.rstrip(".,);]") for u in re.findall(r"https?://[^\s\]\)]+", text or "")]


def _strip_urls(text: str) -> str:
    """Replace URLs with a reference note."""
    return re.sub(r"https?://[^\s\]\)]+", "（来源见参考列表）", text or "")


# ---------------------------------------------------------------------------
# planner
# ---------------------------------------------------------------------------

def planner_handler(ctx: MockContext) -> LLMResponse:
    """Planner handler."""
    text = _all_text(ctx)
    topic = _extract_topic(text)
    subquestions = fixtures.plan_for_topic(topic)
    payload = {
        "strategy": "parallel",
        "subquestions": [
            {"id": f"q{i + 1}", "question": q} for i, q in enumerate(subquestions)
        ],
    }
    return mock_final(json.dumps(payload, ensure_ascii=False))


# ---------------------------------------------------------------------------
# research workers
# ---------------------------------------------------------------------------

def _search_query(question: str) -> str:
    """Internal helper: search query."""
    first = question.strip().splitlines()[0]
    first = re.sub(r"^(请|帮我|调研|分析)[:：]?", "", first).strip()
    return first[:120] or question[:120]


def _finding_from_obs(question: str, observations: List[str]) -> str:
    """Internal helper: finding from obs."""
    read_doc = None
    search_doc = None
    for raw in reversed(observations):
        data = _json(raw)
        if isinstance(data, dict):
            if data.get("content") and data.get("url"):
                read_doc = data
                break
            if data.get("results") and search_doc is None:
                search_doc = data
    url = ""
    if read_doc:
        url = read_doc.get("url", "")
        sentences = _sentences(read_doc.get("content", ""), 3)
    elif search_doc and search_doc.get("results"):
        first = search_doc["results"][0]
        url = first.get("url", "")
        sentences = _sentences(first.get("snippet", ""), 3)
    else:
        sentences = []
    if not sentences:
        return (
            f"针对「{question[:80]}」：证据不足，未检索到可引用来源。"
            "置信度: 0.31"
        )
    lines = [f"针对「{question[:80]}」的检索结论："]
    for sentence in sentences:
        lines.append(f"- {sentence} [来源: {url}]")
    lines.append("检索到的证据与子问题直接相关，可作为报告依据。置信度: 0.84")
    return "\n".join(lines)


def searcher_handler(ctx: MockContext) -> LLMResponse:
    """Searcher handler."""
    question = _task_text(ctx) or "该子问题"
    observations = _tool_messages(ctx)
    if ctx.purpose == "final" or any("LOOP DETECTED" in o for o in observations):
        return mock_final(_finding_from_obs(question, observations))
    if not observations:
        return mock_tool("search", query=_search_query(question), max_results=3)
    if len(observations) == 1:
        data = _last_json(ctx)
        results = (data or {}).get("results", []) if isinstance(data, dict) else []
        if not results:
            return mock_final(_finding_from_obs(question, observations))
        # The search tool already ranks results by retrieval score; read the
        # top one instead of second-guessing it with a title heuristic.
        return mock_tool("read_page", url=results[0]["url"], max_chars=1400)
    return mock_final(_finding_from_obs(question, observations))


def solo_handler(ctx: MockContext) -> LLMResponse:
    """Solo handler."""
    task = _task_text(ctx)
    observations = _tool_messages(ctx)
    topic = _extract_topic(task)
    if ctx.purpose == "final" or any("LOOP DETECTED" in o for o in observations):
        return mock_final(_solo_report(topic, observations))
    if not observations:
        return mock_tool("search", query=task[:160], max_results=3)
    if len(observations) == 1:
        data = _last_json(ctx)
        results = (data or {}).get("results", []) if isinstance(data, dict) else []
        if results:
            return mock_tool("read_page", url=results[0]["url"], max_chars=1400)
    return mock_final(_solo_report(topic, observations))


def _solo_report(topic: str, observations: List[str]) -> str:
    """Internal helper: solo report."""
    doc = None
    for raw in reversed(observations):
        data = _json(raw)
        if isinstance(data, dict) and data.get("content"):
            doc = data
            break
    if doc is None:
        for raw in reversed(observations):
            data = _json(raw)
            if isinstance(data, dict) and data.get("results"):
                doc = data["results"][0]
                break
    content = (doc or {}).get("content") or (doc or {}).get("snippet") or ""
    sentences = _sentences(content, 3)
    body = "\n".join(f"- {s}" for s in sentences) if sentences else "- 单 Agent 在限定步数内未获得足够证据。"
    url = (doc or {}).get("url", "")
    return f"""# {topic} 调研报告

## 摘要
本报告由单个 Agent 在有限上下文与步数内完成，覆盖了检索到的主要材料。

## 关键发现
{body}

## 技术细节
{_strip_urls(content)[:900]}

## 风险与不确定性
- 单 Agent 的上下文与步数受限，部分子问题可能未被覆盖；结论需人工复核。

## 参考来源
- {url}
"""


# ---------------------------------------------------------------------------
# writer
# ---------------------------------------------------------------------------

def writer_handler(ctx: MockContext) -> LLMResponse:
    """Writer handler."""
    prompt = _task_text(ctx)
    topic = _extract_topic(prompt)
    require_citation = "每个事实性结论后加 [S#]" in prompt

    source_re = re.compile(r"^\[(S\d+)\]\s+(.*?)\s+—\s+(\S+)\s*$", re.M)
    sources = [
        {"id": m.group(1), "title": m.group(2), "url": m.group(3)}
        for m in source_re.finditer(prompt)
    ]

    finding_re = re.compile(
        r"- 子问题：(.*?)\n\s*结论：(.*?)\n\s*置信度：(.*?)(?=\n- 子问题：|\n\n可用来源|\n\n请输出|\Z)",
        re.S,
    )
    findings = [
        {"question": m.group(1).strip(), "conclusion": m.group(2).strip(), "confidence": m.group(3).strip()}
        for m in finding_re.finditer(prompt)
    ]

    def cite_for(conclusion: str, index: int) -> str:
        """Cite for."""
        if not require_citation or not sources:
            return ""
        for url in _urls(conclusion):
            for src in sources:
                if src["url"] and src["url"] in url:
                    return f"[{src['id']}]"
        return f"[{sources[index % len(sources)]['id']}]"

    def clean(text: str) -> str:
        """Clean."""
        return text if require_citation else _strip_urls(text)

    abstract_bits = []
    if findings:
        first_sentences = _sentences(findings[0]["conclusion"], 2)
        if first_sentences:
            abstract_bits.append(clean(first_sentences[0]))
    abstract = (
        f"本报告围绕「{topic}」，基于 {len(sources)} 个来源、{len(findings)} 个子问题的检索证据整理。"
        + (" " + " ".join(abstract_bits) if abstract_bits else "")
    )

    discovery_lines = []
    detail_lines = []
    for i, finding in enumerate(findings, 1):
        cite = cite_for(finding["conclusion"], i - 1)
        sentences = _sentences(finding["conclusion"], 2)
        summary = clean(" ".join(sentences)) or "证据不足"
        discovery_lines.append(f"{i}. **{finding['question']}**：{summary} {cite}".rstrip())
        detail_lines.append(f"### {finding['question']}\n{clean(finding['conclusion'])[:1200]} {cite}".rstrip())
    if not discovery_lines:
        discovery_lines.append("1. 证据不足：未获得有效 worker 结果。")
        detail_lines.append("### 证据不足\n本轮没有可用的检索证据。")

    if require_citation:
        refs = "\n".join(f"- [{s['id']}] {s['title']} — {s['url']}" for s in sources) or "- （无）"
    else:
        refs = "\n".join(f"- {s['title']}" for s in sources) or "- （无）"

    report = f"""# {topic} 技术调研报告

## 摘要
{abstract}

## 关键发现
{chr(10).join(discovery_lines)}

## 技术细节
{chr(10).join(detail_lines)}

## 风险与不确定性
- 部分结论依赖二手资料，关键数字需回到原始来源复核。
- 信息具有时效性，落地前应重新验证。
- 证据不足的判断已在正文中标注，不应被当作确定结论。

## 参考来源
{refs}
"""
    return mock_final(report)


# ---------------------------------------------------------------------------
# memory summarizer / judge
# ---------------------------------------------------------------------------

def summarizer_handler(ctx: MockContext) -> LLMResponse:
    """Summarizer handler."""
    text = re.sub(r"\s+", " ", _task_text(ctx)).strip()
    return mock_final("摘要：" + (text[:220] if text else "（无历史）"))


def judge_handler(ctx: MockContext) -> LLMResponse:
    """Judge handler."""
    return mock_final(
        json.dumps(
            {"coverage": 0.85, "relevance": 0.85, "citation_traceability": 0.85, "structure_completeness": 0.9},
            ensure_ascii=False,
        )
    )


# ---------------------------------------------------------------------------
# software chain
# ---------------------------------------------------------------------------

def architect_handler(ctx: MockContext) -> LLMResponse:
    """Architect handler."""
    observations = _tool_messages(ctx)
    if not observations:
        return mock_tool("inspect_schema")
    if len(observations) == 1:
        return mock_tool("write_file", path="design.md", content=fixtures.DESIGN_MD)
    return mock_final("已完成设计，design.md 已写入 workspace。")


def _needs_fix(ctx: MockContext) -> bool:
    """Internal helper: needs fix."""
    task = _task_text(ctx) + "\n" + _all_text(ctx)
    return ("审查意见" in task) or ("review" in task.lower()) or ("未通过" in task)


def coder_handler(ctx: MockContext) -> LLMResponse:
    """Coder handler."""
    observations = _tool_messages(ctx)
    if not observations:
        return mock_tool("read_file", path="design.md")
    if len(observations) == 1:
        code = fixtures.CODE_V2 if _needs_fix(ctx) else fixtures.CODE_V1
        return mock_tool("write_file", path="solution.py", content=code)
    if len(observations) == 2:
        return mock_tool("code_exec", code=fixtures.TEST_GOOD)
    last = _last_json(ctx) or {}
    stdout = last.get("stdout", "") if isinstance(last, dict) else ""
    return mock_final(f"solution.py 已实现并自测完成。测试输出：{stdout.strip()[:300] or '（无输出）'}")


def reviewer_handler(ctx: MockContext) -> LLMResponse:
    """Reviewer handler."""
    observations = _tool_messages(ctx)
    if not observations:
        return mock_tool("read_file", path="solution.py")
    if len(observations) == 1:
        return mock_tool("code_exec", code=fixtures.TEST_REVIEW)
    last = _last_json(ctx) or {}
    stdout = last.get("stdout", "") if isinstance(last, dict) else ""
    passed = "ALL_TESTS_PASSED" in stdout
    if passed:
        verdict = {"pass": True, "score": 0.9, "issues": []}
    else:
        verdict = {
            "pass": False,
            "score": 0.55,
            "issues": [
                "缺少 threshold 边界校验：invalid threshold 被接受",
                "输入校验不完整：空 device / 非数值 cpu 未被显式拒绝",
            ],
        }
    return mock_final(json.dumps(verdict, ensure_ascii=False))


def tuner_handler(ctx: MockContext) -> LLMResponse:
    """Tuner handler."""
    observations = _tool_messages(ctx)
    if not observations:
        return mock_tool("read_file", path="solution.py")
    if len(observations) == 1:
        return mock_tool("write_file", path="solution_optimized.py", content=fixtures.CODE_V2)
    if len(observations) == 2:
        code = fixtures.TEST_REVIEW.replace("from solution import", "from solution_optimized import")
        return mock_tool("code_exec", code=code)
    last = _last_json(ctx) or {}
    stdout = last.get("stdout", "") if isinstance(last, dict) else ""
    passed = "ALL_TESTS_PASSED" in stdout
    return mock_final(
        f"已完成调优，solution_optimized.py 已生成。复跑测试：{'通过' if passed else '失败'}。"
    )


# ---------------------------------------------------------------------------
# installation
# ---------------------------------------------------------------------------

def install_mock_handlers(llm: MockLLM) -> MockLLM:
    """Install mock handlers."""
    llm.register("planner", planner_handler)
    for i in range(1, 9):
        llm.register(f"searcher_{i}", searcher_handler)
    llm.register("searcher", searcher_handler)
    llm.register("solo_agent", solo_handler)
    llm.register("writer", writer_handler)
    llm.register("summarizer", summarizer_handler)
    llm.register("judge", judge_handler)
    llm.register("architect", architect_handler)
    llm.register("coder", coder_handler)
    llm.register("reviewer", reviewer_handler)
    llm.register("tuner", tuner_handler)
    llm.set_default(lambda ctx: mock_final(f"（mock）{ctx.agent} 已完成。"))
    return llm
