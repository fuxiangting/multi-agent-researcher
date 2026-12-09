from __future__ import annotations

from src.core.tools import ToolRegistry, build_schema, tool
from src.tools.arxiv_search import make_arxiv_search_tool, parse_arxiv_feed
from src.tools.github_search import make_github_search_tool, parse_github_repositories
from src.tools.search import make_search_tool


ARXIV_XML = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/abs/2501.00001v1</id>
    <title>Retrieval Augmented Generation: A Survey</title>
    <summary>This paper surveys RAG systems.</summary>
    <published>2025-01-01T00:00:00Z</published>
    <author><name>Alice</name></author>
    <author><name>Bob</name></author>
    <category term="cs.CL"/>
  </entry>
  <entry>
    <id>http://arxiv.org/abs/2501.00002v1</id>
    <title>Agent Memory Systems</title>
    <summary>Memory for agents.</summary>
    <published>2025-01-02T00:00:00Z</published>
    <author><name>Carol</name></author>
    <category term="cs.AI"/>
  </entry>
</feed>
"""


def test_parse_arxiv_feed():
    """Test parse arxiv feed."""
    results = parse_arxiv_feed(ARXIV_XML)
    assert len(results) == 2
    assert results[0]["title"].startswith("Retrieval Augmented")
    assert results[0]["authors"] == ["Alice", "Bob"]
    assert results[0]["categories"] == ["cs.CL"]
    assert results[1]["url"].endswith("2501.00002v1")


def test_parse_github_repositories():
    """Test parse github repositories."""
    data = {
        "items": [
            {
                "full_name": "vllm-project/vllm",
                "html_url": "https://github.com/vllm-project/vllm",
                "description": "high-throughput inference",
                "stargazers_count": 50000,
                "forks_count": 8000,
                "language": "Python",
                "updated_at": "2025-01-01T00:00:00Z",
                "topics": ["llm", "inference"],
            }
        ]
    }
    results = parse_github_repositories(data)
    assert results[0]["title"] == "vllm-project/vllm"
    assert results[0]["stars"] == 50000
    assert results[0]["provider"] == "github"


async def test_offline_search_domain_filter(settings):
    """Test offline search domain filter."""
    tool_fn = make_search_tool(settings)
    all_results = await tool_fn("RAG 检索", 3)
    assert all_results["results"]
    filtered = await tool_fn("RAG 检索", 3, include_domains=["example.org"])
    assert filtered["results"]
    empty = await tool_fn("RAG 检索", 3, include_domains=["github.com"])
    assert empty["results"] == []


def test_github_and_arxiv_tool_schemas(settings):
    """Test github and arxiv tool schemas."""
    gh = make_github_search_tool(settings)
    arx = make_arxiv_search_tool(settings)
    gh_schema = build_schema(gh)
    assert gh_schema["properties"]["sort"]["enum"] == ["stars", "forks", "updated"]
    assert arx._tool_spec.name == "arxiv_search"


def test_searcher_has_github_and_arxiv_permissions():
    """Test searcher has github and arxiv permissions."""
    @tool(name="github_search")
    async def gh(query: str) -> str:
        """Gh."""
        return "ok"

    @tool(name="arxiv_search")
    async def arx(query: str) -> str:
        """Arx."""
        return "ok"

    registry = ToolRegistry(
        {"searcher": ["search", "github_search", "arxiv_search"]}
    )
    registry.register_decorated(gh)
    registry.register_decorated(arx)
    assert registry.allowed("searcher_1", "github_search")
    assert registry.allowed("searcher_1", "arxiv_search")
