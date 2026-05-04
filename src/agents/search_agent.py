"""
SearchAgent - 搜索Agent
负责执行网络搜索，返回相关结果摘要
"""

from typing import Dict, Any, List
from ..core.agent import BaseAgent, AgentConfig, tool
from ..tools.search_tool import SearchTool, create_search_tool
from ..utils.logger import get_logger

logger = get_logger("SearchAgent")


class SearchAgent(BaseAgent):
    """
    搜索Agent
    专门负责执行网络搜索任务
    """
    
    def __init__(self, llm_config: Dict[str, Any] = None):
        config = AgentConfig(
            name="search_agent",
            role="搜索专家",
            goal="根据查询关键词搜索网络，获取相关信息摘要"
        )
        super().__init__(config, llm_config)
        
        # 初始化搜索工具
        self.search_tool = create_search_tool()
    
    def _register_agent_tools(self):
        """注册搜索Agent专属工具"""
        
        @tool(name="search", description="搜索网络获取相关信息")
        def search(self_agent, query: str, num_results: int = 10) -> str:
            """
            执行网络搜索
            
            Args:
                query: 搜索关键词
                num_results: 返回结果数量
                
            Returns:
                格式化后的搜索结果
            """
            logger.info(f"SearchAgent searching: {query}")
            
            results = self_agent.search_tool.search(query, num_results)
            return self_agent.search_tool.format_results(results)
        
        @tool(name="search_with_filter", description="带过滤条件的搜索")
        def search_with_filter(
            self_agent, 
            query: str, 
            num_results: int = 10,
            site: str = None,
            filetype: str = None
        ) -> str:
            """
            带过滤条件的搜索
            
            Args:
                query: 搜索关键词
                num_results: 返回结果数量
                site: 限定网站
                filetype: 文件类型 (pdf, doc等)
                
            Returns:
                搜索结果
            """
            # 构建增强查询
            enhanced_query = query
            if site:
                enhanced_query += f" site:{site}"
            if filetype:
                enhanced_query += f" filetype:{filetype}"
            
            logger.info(f"Filtered search: {enhanced_query}")
            
            results = self_agent.search_tool.search(enhanced_query, num_results)
            return self_agent.search_tool.format_results(results)
        
        @tool(name="search_academic", description="学术搜索")
        def search_academic(self_agent, query: str, num_results: int = 10) -> str:
            """
            学术搜索（通过Google Scholar等）
            
            Args:
                query: 搜索关键词
                num_results: 返回结果数量
                
            Returns:
                学术相关结果
            """
            # 学术搜索增强
            academic_query = f"{query} paper research study"
            logger.info(f"Academic search: {academic_query}")
            
            results = self_agent.search_tool.search(academic_query, num_results)
            return self_agent.search_tool.format_results(results)
        
        # 注册工具
        self.register_tool(search._tool_def)
        self.register_tool(search_with_filter._tool_def)
        self.register_tool(search_academic._tool_def)
    
    def handle_message(self, message) -> None:
        """处理A2A消息"""
        return super().handle_message(message)
