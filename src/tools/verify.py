"""Deterministic grounding checks used by the writer/reviewer and evaluator."""

from __future__ import annotations

import json
import re
from typing import Any, Callable, Dict, List

from ..core.tools import tool

_CITE_RE = re.compile(r"\[(S\d+)\]")
_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?%?")


def citation_check(report: str, sources: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Citation check."""
    valid = {str(s.get("id")) for s in sources}
    refs = set(_CITE_RE.findall(report or ""))
    unsupported = sorted(refs - valid)
    uncited_sentences = []
    for sentence in re.split(r"[。！？\n]", report or ""):
        sentence = sentence.strip()
        if len(sentence) < 12:
            continue
        if _NUMBER_RE.search(sentence) and not _CITE_RE.search(sentence):
            uncited_sentences.append(sentence[:120])
    return {
        "ok": not unsupported,
        "references": sorted(refs),
        "unsupported": unsupported,
        "uncited_numeric_claims": uncited_sentences[:10],
        "coverage": round(len(refs & valid) / max(1, len(valid)), 3),
    }


def make_verify_tools() -> List[Callable]:
    """Create verify tools."""
    @tool(name="verify_citation", description="检查报告中的 [S#] 引用是否都能在来源列表中找到。", category="read")
    async def verify_citation(report: str, sources_json: str) -> Dict[str, Any]:
        """Check that report citations map to known sources."""
        try:
            sources = json.loads(sources_json)
        except Exception:  # noqa: BLE001
            return {"ok": False, "error": "sources_json must be a JSON array"}
        return citation_check(report, sources)

    @tool(name="extract_claims", description="抽取带数字/结论的句子，用于幻觉核查。", category="read")
    async def extract_claims(text: str) -> Dict[str, Any]:
        """Extract numeric/claim sentences for verification."""
        claims = []
        for sentence in re.split(r"[。！？\n]", text or ""):
            sentence = sentence.strip()
            if len(sentence) >= 12 and (_NUMBER_RE.search(sentence) or "因为" in sentence or "因此" in sentence):
                claims.append(sentence[:180])
        return {"claims": claims[:20], "count": len(claims[:20])}

    return [verify_citation, extract_claims]
