"""
CoderAgent - 代码执行Agent
负责编写和执行Python代码，完成数据分析等任务
"""

from typing import Dict, Any
from ..core.agent import BaseAgent, AgentConfig, tool
from ..tools.code_exec_tool import CodeExecTool, create_code_exec_tool
from ..utils.logger import get_logger

logger = get_logger("CoderAgent")


class CoderAgent(BaseAgent):
    """
    代码执行Agent
    专门负责编写和执行Python代码
    """
    
    def __init__(self, llm_config: Dict[str, Any] = None):
        config = AgentConfig(
            name="coder_agent",
            role="编程专家",
            goal="编写和执行Python代码，完成数据分析、计算等任务"
        )
        super().__init__(config, llm_config)
        
        # 初始化代码执行工具
        self.code_tool = create_code_exec_tool()
    
    def _register_agent_tools(self):
        """注册代码Agent专属工具"""
        
        @tool(name="run_code", description="执行Python代码")
        def run_code(self_agent, code: str) -> str:
            """
            执行Python代码
            
            Args:
                code: Python代码
                
            Returns:
                代码执行结果
            """
            logger.info(f"CoderAgent running code")
            logger.debug(f"Code: {code[:200]}...")
            
            result = self_agent.code_tool.execute(code)
            return self_agent.code_tool.format_result(result)
        
        @tool(name="analyze_data", description="数据分析代码模板")
        def analyze_data(
            self_agent, 
            data_description: str,
            analysis_type: str = "basic"
        ) -> str:
            """
            生成数据分析代码模板
            
            Args:
                data_description: 数据描述
                analysis_type: 分析类型 (basic, statistical, visualization)
                
            Returns:
                数据分析代码
            """
            templates = {
                "basic": '''
import json

# 数据分析代码
# 数据: {data_description}

data = []  # 请提供实际数据

# 基本统计
print("数据长度:", len(data))
print("数据类型:", type(data))

# 计算均值（如果数据是数值型）
if data and isinstance(data[0], (int, float)):
    mean = sum(data) / len(data)
    print("均值:", mean)
'''.format(data_description=data_description),
                
                "statistical": '''
import statistics
import math

# 统计分析代码
# 数据: {data_description}

data = []  # 请提供实际数据

# 描述性统计
print("样本数:", len(data))
if data and isinstance(data[0], (int, float)):
    print("均值:", statistics.mean(data))
    print("中位数:", statistics.median(data))
    print("标准差:", statistics.stdev(data))
    print("方差:", statistics.variance(data))
'''.format(data_description=data_description),
                
                "visualization": '''
import matplotlib.pyplot as plt
import numpy as np

# 数据可视化代码
# 数据: {data_description}

# 设置中文字体（如果可用）
try:
    plt.rcParams['font.sans-serif'] = ['SimHei', 'Arial Unicode MS']
    plt.rcParams['axes.unicode_minus'] = False
except:
    pass

# 示例数据
x = []
y = []

# 绘制图表
plt.figure(figsize=(10, 6))
plt.plot(x, y, 'b-o')
plt.title('{data_description}')
plt.xlabel('X轴')
plt.ylabel('Y轴')
plt.grid(True)
plt.show()
print("可视化代码已生成")
'''.format(data_description=data_description)
            }
            
            return templates.get(analysis_type, templates["basic"])
        
        @tool(name="validate_code", description="验证代码语法")
        def validate_code(self_agent, code: str) -> str:
            """
            验证Python代码语法
            
            Args:
                code: Python代码
                
            Returns:
                验证结果
            """
            import ast
            
            try:
                ast.parse(code)
                return "代码语法正确 ✓"
            except SyntaxError as e:
                return f"语法错误: {e}"
        
        @tool(name="generate_code", description="根据需求生成代码")
        def generate_code(self_agent, requirement: str) -> str:
            """
            根据需求描述生成代码
            
            Args:
                requirement: 需求描述
                
            Returns:
                生成的代码
            """
            prompt = f"""根据以下需求，生成Python代码:

需求: {requirement}

请只输出代码，不要其他解释。使用清晰的注释。"""
            
            try:
                response = self_agent.client.chat.completions.create(
                    model=self_agent.llm_config.get('model', 'gpt-4'),
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.5,
                    max_tokens=2000
                )
                return response.choices[0].message.content
            except Exception as e:
                logger.error(f"Code generation error: {e}")
                return f"代码生成失败: {e}"
        
        # 注册工具
        self.register_tool(run_code._tool_def)
        self.register_tool(analyze_data._tool_def)
        self.register_tool(validate_code._tool_def)
        self.register_tool(generate_code._tool_def)
