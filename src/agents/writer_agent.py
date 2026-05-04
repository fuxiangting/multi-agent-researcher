"""
WriterAgent - 写作Agent
负责根据收集的信息撰写技术分析报告
"""

import json
from typing import Dict, Any, List, Optional
from datetime import datetime
from ..core.agent import BaseAgent, AgentConfig, tool
from ..tools.file_io_tool import FileIOTool, create_file_io_tool
from ..utils.logger import get_logger

logger = get_logger("WriterAgent")


class WriterAgent(BaseAgent):
    """
    写作Agent
    专门负责撰写技术分析报告
    """
    
    def __init__(self, llm_config: Dict[str, Any] = None):
        config = AgentConfig(
            name="writer_agent",
            role="技术写作专家",
            goal="根据收集的信息撰写结构清晰、内容专业的技术分析报告"
        )
        super().__init__(config, llm_config)
        
        # 初始化文件工具
        self.file_tool = create_file_io_tool()
    
    def _register_agent_tools(self):
        """注册写作Agent专属工具"""
        
        @tool(name="write_report", description="撰写技术分析报告")
        def write_report(
            self_agent,
            topic: str,
            content: str,
            style: str = "technical"
        ) -> str:
            """
            撰写技术分析报告
            
            Args:
                topic: 报告主题
                content: 调研内容
                style: 写作风格 (technical, simple, academic)
                
            Returns:
                完整报告
            """
            logger.info(f"WriterAgent writing report on: {topic}")
            
            style_instruction = {
                "technical": "使用专业但易懂的技术语言，适合技术从业者阅读。",
                "simple": "使用通俗易懂的语言，适合非技术背景读者。",
                "academic": "使用学术规范的写作风格，适合研究报告。"
            }.get(style, "")
            
            prompt = f"""你是一个专业的技术写作专家。请根据以下调研材料，撰写一份完整的{topic}技术分析报告。

调研材料:
{content}

写作要求:
1. {style_instruction}
2. 结构清晰，包含摘要、各章节、结论
3. 内容深入，有技术深度和分析
4. 结合实际应用场景
5. 适当引用收集到的信息

请撰写完整报告:"""
            
            try:
                response = self_agent.client.chat.completions.create(
                    model=self_agent.llm_config.get('model', 'gpt-4'),
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.6,
                    max_tokens=4000
                )
                return response.choices[0].message.content
                
            except Exception as e:
                logger.error(f"Report writing error: {e}")
                return f"报告撰写失败: {e}"
        
        @tool(name="write_summary", description="撰写摘要")
        def write_summary(self_agent, content: str, max_length: int = 500) -> str:
            """
            撰写摘要
            
            Args:
                content: 内容
                max_length: 最大长度
                
            Returns:
                摘要
            """
            prompt = f"""请为以下内容撰写一段简洁的摘要（{max_length}字以内）:

{content}

摘要:"""
            
            try:
                response = self_agent.client.chat.completions.create(
                    model=self_agent.llm_config.get('model', 'gpt-4'),
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.5,
                    max_tokens=500
                )
                return response.choices[0].message.content
            except Exception as e:
                logger.error(f"Summary error: {e}")
                return f"摘要撰写失败: {e}"
        
        @tool(name="outline_report", description="生成报告大纲")
        def outline_report(self_agent, topic: str, num_sections: int = 5) -> str:
            """
            生成报告大纲
            
            Args:
                topic: 报告主题
                num_sections: 章节数量
                
            Returns:
                报告大纲
            """
            prompt = f"""请为"{topic}"技术分析报告生成大纲结构。

要求:
- 约{num_sections}个主要章节
- 每个章节有子标题
- 包含引言和结论
- 结构合理，逻辑清晰

请以Markdown格式输出大纲:"""
            
            try:
                response = self_agent.client.chat.completions.create(
                    model=self_agent.llm_config.get('model', 'gpt-4'),
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.5,
                    max_tokens=1500
                )
                return response.choices[0].message.content
            except Exception as e:
                logger.error(f"Outline error: {e}")
                return f"大纲生成失败: {e}"
        
        @tool(name="save_report", description="保存报告到文件")
        def save_report(
            self_agent, 
            filename: str, 
            content: str,
            format: str = "markdown"
        ) -> str:
            """
            保存报告到文件
            
            Args:
                filename: 文件名
                content: 报告内容
                format: 格式 (markdown, text)
                
            Returns:
                保存结果
            """
            # 添加时间戳
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            
            if format == "markdown":
                full_filename = f"{filename}_{timestamp}.md"
            else:
                full_filename = f"{filename}_{timestamp}.txt"
            
            # 添加报告头部信息
            header = f"""---
title: {filename}
date: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
---

"""
            full_content = header + content
            
            # 保存文件
            output_path = self_agent.file_tool.base_dir / full_filename
            return self_agent.file_tool.write(str(output_path), full_content)
        
        @tool(name="improve_writing", description="润色改进文章")
        def improve_writing(
            self_agent, 
            content: str, 
            focus: str = "clarity"
        ) -> str:
            """
            润色改进文章
            
            Args:
                content: 文章内容
                focus: 改进重点 (clarity, depth, style)
                
            Returns:
              改进后的内容
            """
            focus_instruction = {
                "clarity": "提高表达的清晰度和流畅性",
                "depth": "增加技术深度和分析",
                "style": "优化写作风格和表达"
            }.get(focus, "提高清晰度")
            
            prompt = f"""请改进以下文章，重点关注: {focus_instruction}

原文:
{content}

改进后的文章:"""
            
            try:
                response = self_agent.client.chat.completions.create(
                    model=self_agent.llm_config.get('model', 'gpt-4'),
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.6,
                    max_tokens=4000
                )
                return response.choices[0].message.content
            except Exception as e:
                logger.error(f"Improve writing error: {e}")
                return f"文章润色失败: {e}"
        
        # 注册工具
        self.register_tool(write_report._tool_def)
        self.register_tool(write_summary._tool_def)
        self.register_tool(outline_report._tool_def)
        self.register_tool(save_report._tool_def)
        self.register_tool(improve_writing._tool_def)
    
    def format_research_results(self, results: List[Dict[str, Any]]) -> str:
        """
        格式化调研结果
        
        Args:
            results: 各Agent返回的结果
            
        Returns:
            格式化后的字符串
        """
        formatted = ["# 调研结果汇总\n"]
        
        for i, result in enumerate(results, 1):
            task_id = result.get('task_id', f'Task {i}')
            agent = result.get('agent', 'unknown')
            content = result.get('result', '')
            success = result.get('success', False)
            
            status = "✓" if success else "✗"
            formatted.append(f"\n## {status} {task_id} (来源: {agent})\n")
            formatted.append(str(content)[:2000])  # 限制长度
            
            if not success:
                formatted.append(f"\n错误: {result.get('error', 'Unknown')}")
        
        return "\n".join(formatted)
