"""Report quality scoring: deterministic heuristic + optional LLM judge."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

DEFAULT_SECTIONS = ["摘要", "关键发现", "技术细节", "风险", "参考来源"]


@dataclass
class QualityScore:
    """Four-dimensional report quality score."""
    score: float
    coverage: float
    relevance: float
    citation_traceability: float
    structure_completeness: float
    details: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dict."""
        return {
            "score": round(self.score, 4),
            "coverage": round(self.coverage, 4),
            "relevance": round(self.relevance, 4),
            "citation_traceability": round(self.citation_traceability, 4),
            "structure_completeness": round(self.structure_completeness, 4),
            "details": self.details,
        }


class HeuristicJudge:
    """Deterministic four-dimensional report quality judge."""
    def __init__(self, require_citation: bool = True):
        """Initialize HeuristicJudge."""
        self.require_citation = require_citation

    @staticmethod
    def _evidence_body(text: str) -> str:
        """Strip navigation (headings, question labels, reference list).

        Coverage is meant to measure *evidence*, not the keywords that appear in
        section titles or in the planner's own sub-question labels.
        """
        body = re.split(r"\n#{1,6}\s*参考来源", text or "")[0]
        body = re.sub(r"^#{1,6}.*$", "", body, flags=re.M)
        body = re.sub(r"\*\*[^*]{2,140}\*\*[：:]", "", body)
        return body

    def judge(
        self,
        topic: str,
        report: str,
        sources: List[Dict[str, Any]],
        expected: Optional[Dict[str, Any]] = None,
    ) -> QualityScore:
        """Score coverage, relevance, citation and structure deterministically."""
        expected = expected or {}
        keywords = expected.get("keywords", [])
        sections = expected.get("sections", DEFAULT_SECTIONS)
        text = report or ""
        body = self._evidence_body(text)

        hits = [k for k in keywords if k.lower() in body.lower()]
        coverage = len(hits) / max(1, len(keywords))

        refs = set(re.findall(r"\[(S\d+)\]", text))
        valid_ids = {str(s.get("id")) for s in sources}
        invalid = refs - valid_ids
        if refs:
            citation = len(refs & valid_ids) / len(refs)
        else:
            citation = 0.0 if self.require_citation else 0.2
        if invalid:
            citation *= 0.5
        source_links = sum(1 for s in sources if str(s.get("url", "")) in text)
        citation = 0.7 * citation + 0.3 * min(1.0, source_links / max(1, len(sources)))

        section_hits = [s for s in sections if s in text]
        structure = len(section_hits) / max(1, len(sections))

        relevant_sentences = [
            s for s in re.split(r"[。！？\n]", body)
            if any(k.lower() in s.lower() for k in keywords)
        ]
        relevance = min(1.0, len(relevant_sentences) / max(4, len(keywords) * 2))

        score = 0.35 * coverage + 0.20 * relevance + 0.30 * citation + 0.15 * structure
        return QualityScore(
            score=score,
            coverage=coverage,
            relevance=relevance,
            citation_traceability=citation,
            structure_completeness=structure,
            details={
                "keyword_hits": hits,
                "missing_keywords": [k for k in keywords if k not in hits],
                "sections_found": section_hits,
                "references": sorted(refs),
                "invalid_references": sorted(invalid),
                "source_links_in_text": source_links,
            },
        )


class LLMJudge:
    """LLM-as-Judge with the heuristic as a deterministic fallback."""

    def __init__(self, llm, fallback: Optional[HeuristicJudge] = None, model: str = ""):
        """Initialize LLMJudge."""
        self.llm = llm
        self.fallback = fallback or HeuristicJudge()
        self.model = model

    async def judge(
        self,
        topic: str,
        report: str,
        sources: List[Dict[str, Any]],
        expected: Optional[Dict[str, Any]] = None,
    ) -> QualityScore:
        """Judge."""
        prompt = (
            "给下面这份调研报告打分，四维各 0-1：coverage（是否覆盖核心问题）、"
            "relevance（是否切题）、citation_traceability（引用是否可溯源）、"
            "structure_completeness（结构是否完整）。只输出 JSON："
            "{\"coverage\":0-1,\"relevance\":0-1,\"citation_traceability\":0-1,"
            "\"structure_completeness\":0-1}。\n\n"
            f"主题：{topic}\n来源：{[s.get('url') for s in sources]}\n报告：\n{report[:5000]}"
        )
        try:
            response = await self.llm.chat(
                [{"role": "user", "content": prompt}],
                agent="judge",
                purpose="judge",
                model=self.model or None,
                tier="medium",
                temperature=0.0,
                max_tokens=300,
            )
            text = response.content.strip()
            if "```" in text:
                text = text.split("```")[1]
                if text.startswith("json"):
                    text = text[4:]
            data = json.loads(text)
            coverage = max(0.0, min(1.0, float(data.get("coverage", 0))))
            relevance = max(0.0, min(1.0, float(data.get("relevance", 0))))
            citation = max(0.0, min(1.0, float(data.get("citation_traceability", 0))))
            structure = max(0.0, min(1.0, float(data.get("structure_completeness", 0))))
            score = 0.35 * coverage + 0.20 * relevance + 0.30 * citation + 0.15 * structure
            return QualityScore(score, coverage, relevance, citation, structure, {"judge": "llm"})
        except Exception:  # noqa: BLE001
            return self.fallback.judge(topic, report, sources, expected)
