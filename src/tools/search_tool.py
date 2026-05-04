"""
SearchTool - 搜索工具
封装多种搜索API，支持DuckDuckGo、Tavily等
"""

import requests
from typing import List, Dict, Any, Optional
from bs4 import BeautifulSoup
import yaml
from pathlib import Path

from ..utils.logger import get_logger

logger = get_logger("SearchTool")


class SearchResult:
    """搜索结果"""
    
    def __init__(
        self,
        title: str,
        url: str,
        snippet: str,
        source: str = ""
    ):
        self.title = title
        self.url = url
        self.snippet = snippet
        self.source = source
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "title": self.title,
            "url": self.url,
            "snippet": self.snippet,
            "source": self.source
        }
    
    def __str__(self) -> str:
        return f"[{self.source}] {self.title}\nURL: {self.url}\n{snippet[:200]}..."


class SearchTool:
    """
    搜索工具
    支持多种搜索引擎
    """
    
    def __init__(self, config: Dict[str, Any] = None):
        """
        初始化搜索工具
        
        Args:
            config: 配置信息
        """
        self.config = config or {}
        self.engine = self.config.get('engine', 'duckduckgo')
        self.max_results = self.config.get('max_results', 10)
        self._init_engine()
    
    def _init_engine(self):
        """初始化搜索引擎"""
        if self.engine == "duckduckgo":
            try:
                from duckduckgo_search import DDGS
                self._ddgs = DDGS()
                logger.info("DuckDuckGo search engine initialized")
            except ImportError:
                logger.warning("duckduckgo-search not installed, using fallback")
                self._ddgs = None
                
        elif self.engine == "tavily":
            self._tavily_api_key = self.config.get('tavily_api_key', '')
            if not self._tavily_api_key:
                logger.warning("Tavily API key not configured")
    
    def search(self, query: str, num_results: int = None) -> List[SearchResult]:
        """
        执行搜索
        
        Args:
            query: 搜索关键词
            num_results: 返回结果数量
            
        Returns:
            搜索结果列表
        """
        num_results = num_results or self.max_results
        logger.info(f"Searching: {query}")
        
        if self.engine == "duckduckgo":
            return self._search_duckduckgo(query, num_results)
        elif self.engine == "tavily":
            return self._search_tavily(query, num_results)
        else:
            return self._search_fallback(query, num_results)
    
    def _search_duckduckgo(self, query: str, num_results: int) -> List[SearchResult]:
        """使用DuckDuckGo搜索"""
        results = []
        
        try:
            if self._ddgs:
                for i, r in enumerate(self._ddgs.text(query, max_results=num_results)):
                    if i >= num_results:
                        break
                    results.append(SearchResult(
                        title=r.get('title', ''),
                        url=r.get('href', ''),
                        snippet=r.get('body', ''),
                        source='DuckDuckGo'
                    ))
            else:
                # Fallback: 使用requests直接请求
                results = self._search_fallback(query, num_results)
                
        except Exception as e:
            logger.error(f"DuckDuckGo search error: {e}")
            results = self._search_fallback(query, num_results)
        
        return results
    
    def _search_tavily(self, query: str, num_results: int) -> List[SearchResult]:
        """使用Tavily搜索"""
        results = []
        
        try:
            url = "https://api.tavily.com/search"
            payload = {
                "api_key": self._tavily_api_key,
                "query": query,
                "max_results": num_results,
                "include_answer": True,
                "include_raw_content": False
            }
            
            response = requests.post(url, json=payload, timeout=30)
            data = response.json()
            
            for item in data.get('results', [])[:num_results]:
                results.append(SearchResult(
                    title=item.get('title', ''),
                    url=item.get('url', ''),
                    snippet=item.get('content', ''),
                    source='Tavily'
                ))
                
        except Exception as e:
            logger.error(f"Tavily search error: {e}")
            results = self._search_fallback(query, num_results)
        
        return results
    
    def _search_fallback(self, query: str, num_results: int) -> List[SearchResult]:
        """
        Fallback搜索: 使用Bing搜索API或简单HTTP请求
        """
        results = []
        
        try:
            # 尝试使用serpapi或其他免费API
            # 这里简单使用 DuckDuckGo 的HTML解析
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
            }
            url = f"https://html.duckduckgo.com/html/?q={requests.utils.quote(query)}"
            
            response = requests.get(url, headers=headers, timeout=10)
            soup = BeautifulSoup(response.text, 'html.parser')
            
            for result in soup.select('.result')[:num_results]:
                title_elem = result.select_one('.result__title a')
                snippet_elem = result.select_one('.result__snippet')
                
                if title_elem:
                    results.append(SearchResult(
                        title=title_elem.get_text(strip=True),
                        url=title_elem.get('href', ''),
                        snippet=snippet_elem.get_text(strip=True) if snippet_elem else '',
                        source='DuckDuckGo(HTML)'
                    ))
                    
        except Exception as e:
            logger.error(f"Fallback search error: {e}")
        
        return results
    
    def format_results(self, results: List[SearchResult]) -> str:
        """
        格式化搜索结果
        
        Args:
            results: 搜索结果
            
        Returns:
            格式化字符串
        """
        if not results:
            return "未找到相关结果"
        
        formatted = [f"找到 {len(results)} 条相关结果:\n"]
        
        for i, r in enumerate(results, 1):
            formatted.append(f"\n{i}. {r.title}")
            formatted.append(f"   URL: {r.url}")
            formatted.append(f"   摘要: {r.snippet[:150]}...")
        
        return "\n".join(formatted)
    
    def search_and_format(self, query: str, num_results: int = None) -> str:
        """
        搜索并格式化结果
        
        Args:
            query: 搜索关键词
            num_results: 结果数量
            
        Returns:
            格式化后的结果字符串
        """
        results = self.search(query, num_results)
        return self.format_results(results)


def create_search_tool() -> SearchTool:
    """创建搜索工具的便捷函数"""
    config_path = Path(__file__).parent.parent.parent / "config.yaml"
    config = {}
    
    if config_path.exists():
        try:
            with open(config_path, 'r', encoding='utf-8') as f:
                yaml_config = yaml.safe_load(f)
                search_cfg = yaml_config.get('search', {})
                config = {
                    'engine': search_cfg.get('engine', 'duckduckgo'),
                    'max_results': search_cfg.get('max_results', 10),
                    'tavily_api_key': search_cfg.get('tavily_api_key', '')
                }
        except Exception as e:
            logger.warning(f"Failed to load search config: {e}")
    
    return SearchTool(config)
