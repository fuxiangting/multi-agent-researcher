"""
Multi-Agent Research System - 示例脚本
演示如何使用系统进行技术调研
"""

import sys
from pathlib import Path

# 添加项目根目录到路径
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from src.core.planner import PlannerAgent
from src.agents.search_agent import SearchAgent
from src.agents.reader_agent import ReaderAgent
from src.agents.coder_agent import CoderAgent
from src.agents.writer_agent import WriterAgent
from src.utils.logger import get_logger
import yaml

logger = get_logger("Demo")


def load_config():
    """加载配置"""
    config_path = Path(__file__).parent.parent / "config.yaml"
    
    if config_path.exists():
        with open(config_path, 'r', encoding='utf-8') as f:
            return yaml.safe_load(f)
    return {}


def demo_single_agent():
    """演示单独使用单个Agent"""
    print("\n" + "=" * 60)
    print("Demo 1: 单独使用SearchAgent")
    print("=" * 60 + "\n")
    
    config = load_config()
    llm_config = config.get('llm', {})
    
    # 创建搜索Agent
    search_agent = SearchAgent(llm_config)
    
    # 直接使用工具搜索
    result = search_agent.execute_tool(
        "search",
        {"query": "RAG Retrieval Augmented Generation", "num_results": 5}
    )
    
    print("搜索结果:")
    print(result)


def demo_agent_collaboration():
    """演示多Agent协作"""
    print("\n" + "=" * 60)
    print("Demo 2: 多Agent协作")
    print("=" * 60 + "\n")
    
    config = load_config()
    llm_config = config.get('llm', {})
    
    # 创建所有Agent
    planner = PlannerAgent(llm_config)
    search_agent = SearchAgent(llm_config)
    reader_agent = ReaderAgent(llm_config)
    writer_agent = WriterAgent(llm_config)
    
    # 注册子Agent
    planner.register_sub_agent(search_agent)
    planner.register_sub_agent(reader_agent)
    planner.register_sub_agent(writer_agent)
    
    # 定义调研任务
    topic = "RAG (Retrieval Augmented Generation) 技术原理"
    
    print(f"调研主题: {topic}\n")
    print("流程:")
    print("1. Planner拆解任务")
    print("2. SearchAgent搜索相关信息")
    print("3. ReaderAgent读取关键网页")
    print("4. WriterAgent撰写报告")
    print("-" * 60 + "\n")
    
    # 执行调研
    report = planner.research(topic, parallel=True)
    
    print("\n生成报告:")
    print(report[:1500] + "..." if len(report) > 1500 else report)


def demo_sequential_tasks():
    """演示串行任务执行"""
    print("\n" + "=" * 60)
    print("Demo 3: 串行任务执行")
    print("=" * 60 + "\n")
    
    config = load_config()
    llm_config = config.get('llm', {})
    
    planner = PlannerAgent(llm_config)
    search_agent = SearchAgent(llm_config)
    planner.register_sub_agent(search_agent)
    
    # 串行执行多个任务
    tasks = [
        {"id": "task_1", "type": "search", "description": "搜索Transformer架构"},
        {"id": "task_2", "type": "search", "description": "搜索Attention机制"},
        {"id": "task_3", "type": "search", "description": "搜索BERT模型"},
    ]
    
    print("执行串行任务:")
    for task in tasks:
        print(f"\n>>> 执行: {task['description']}")
        result = planner.execute_single_task(task)
        if result.get('success'):
            print(f"✓ 完成")
        else:
            print(f"✗ 失败: {result.get('error')}")


def demo_tool_usage():
    """演示工具直接使用"""
    print("\n" + "=" * 60)
    print("Demo 4: 直接使用工具")
    print("=" * 60 + "\n")
    
    from src.tools.search_tool import create_search_tool
    from src.tools.code_exec_tool import create_code_exec_tool
    
    # 搜索工具
    search_tool = create_search_tool()
    print("搜索工具: Python programming")
    print("(注意: 由于网络限制，搜索可能无法正常工作)")
    print()
    
    # 代码执行工具（模块已预加载，无需import）
    code_tool = create_code_exec_tool()
    code = '''
# 计算圆的面积（math模块已预加载）
radius = 5
area = 3.14159 * radius ** 2
print(f"半径为 {radius} 的圆面积为: {area:.2f}")

# 使用预加载的math模块
result = math.sqrt(16)
print(f"sqrt(16) = {result}")

# 使用预加载的statistics模块
data = [1, 2, 3, 4, 5]
print(f"平均值: {statistics.mean(data)}")
'''
    print("代码执行结果:")
    result = code_tool.execute_and_format(code)
    print(result)


def main():
    """运行所有演示"""
    print("\n" + "#" * 60)
    print("#  Multi-Agent Research System - 演示脚本")
    print("#" * 60)
    
    # 加载配置检查
    config = load_config()
    llm_config = config.get('llm', {})
    
    if not llm_config.get('api_key') or llm_config.get('api_key') == 'your-api-key':
        print("\n⚠️  警告: 请在 config.yaml 中配置有效的 API Key")
        print("演示将使用工具层功能，但无法调用LLM进行完整调研\n")
    
    try:
        # 运行演示
        demo_tool_usage()
        
        if llm_config.get('api_key') and llm_config.get('api_key') != 'your-api-key':
            demo_single_agent()
            demo_sequential_tasks()
            demo_agent_collaboration()
        else:
            print("\n跳过LLM相关演示（请先配置API Key）")
        
        print("\n" + "#" * 60)
        print("#  演示完成")
        print("#" * 60 + "\n")
        
    except Exception as e:
        logger.error(f"Demo error: {e}")
        print(f"\n演示出错: {e}")


if __name__ == "__main__":
    main()
