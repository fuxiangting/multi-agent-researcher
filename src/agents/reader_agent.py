"""
ReaderAgent - 网页阅读Agent
负责读取网页内容，提取关键信息
"""

from typing import Dict, Any, List
from ..core.agent import BaseAgent, AgentConfig, tool
from ..tools.web_reader_tool import WebReaderTool, create_web_reader_tool
from ..utils.logger import get_logger

logger = get_logger("ReaderAgent")


class ReaderAgent(BaseAgent):
    """
    网页阅读Agent
    专门负责读取和解析网页内容
    """
    
    def __init__(self, llm_config: Dict[str, Any] = None):
        config = AgentConfig(
            name="reader_agent",
            role="内容阅读专家",
            goal="读取网页内容，提取关键信息和数据"
        )
        super().__init__(config, llm_config)
        
        # 初始化网页读取工具
        self.reader_tool = create_web_reader_tool()
    
    def _register_agent_tools(self):
        """注册阅读Agent专属工具"""
        
        @tool(name="read_page", description="读取网页内容")
        def read_page(self_agent, url: str, max_length: int = 5000) -> str:
            """
            读取单个网页
            
            Args:
                url: 网页URL
                max_length: 最大内容长度
                
            Returns:
                网页文本内容
            """
            logger.info(f"ReaderAgent reading: {url}")
            
            if not self_agent.reader_tool.is_valid_url(url):
                return f"错误: 无效的URL - {url}"
            
            return self_agent.reader_tool.summarize(url, max_length)
        
        @tool(name="read_and_extract", description="读取网页并提取关键信息")
        def read_and_extract(
            self_agent, 
            url: str, 
            keywords: str = ""
        ) -> str:
            """
            读取网页并提取关键词相关信息
            
            Args:
                url: 网页URL
                keywords: 关键词列表，逗号分隔
                
            Returns:
                提取的信息
            """
            logger.info(f"ReaderAgent extracting from: {url}")
            
            if not self_agent.reader_tool.is_valid_url(url):
                return f"错误: 无效的URL - {url}"
            
            keyword_list = [k.strip() for k in keywords.split(',')] if keywords else []
            info = self_agent.reader_tool.extract_info(url, keyword_list)
            
            if "error" in info:
                return info["error"]
            
            result = []
            result.append(f"标题: {info.get('title', 'N/A')}")
            result.append(f"URL: {info.get('url', '')}")
            result.append(f"内容长度: {info.get('length', 0)} 字符")
            
            if info.get('matched_content'):
                result.append("\n匹配内容:")
                for content in info['matched_content'][:5]:
                    result.append(f"- {content}")
            
            return "\n".join(result)
        
        @tool(name="batch_read", description="批量读取多个网页")
        def batch_read(self_agent, urls: str, max_urls: int = 5) -> str:
            """
            批量读取多个URL
            
            Args:
                urls: URL列表，逗号分隔
                max_urls: 最大读取数量
                
            Returns:
                多个网页的内容摘要
            """
            url_list = [u.strip() for u in urls.split(',')]
            
            if len(url_list) > max_urls:
                url_list = url_list[:max_urls]
            
            logger.info(f"ReaderAgent batch reading {len(url_list)} URLs")
            
            results = self_agent.reader_tool.batch_read(url_list, max_urls)
            
            output = []
            for url, content in results.items():
                output.append(f"\n{'='*50}")
                output.append(f"URL: {url}")
                output.append(f"{'='*50}")
                output.append(content[:2000])  # 每页最多2000字符
                if len(content) > 2000:
                    output.append("\n[内容已截断...]")
            
            return "\n".join(output)
        
        @tool(name="get_page_structure", description="获取网页结构化信息")
        def get_page_structure(self_agent, url: str) -> str:
            """
            获取网页的结构化信息
            
            Args:
                url: 网页URL
                
            Returns:
                结构化信息
            """
            logger.info(f"ReaderAgent getting structure: {url}")
            
            data = self_agent.reader_tool.extract_structured_data(url)
            
            import json
            return json.dumps(data, ensure_ascii=False, indent=2)
        
        # 注册工具
        self.register_tool(read_page._tool_def)
        self.register_tool(read_and_extract._tool_def)
        self.register_tool(batch_read._tool_def)
        self.register_tool(get_page_structure._tool_def)
