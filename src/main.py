"""
Multi-Agent Research System - 主入口
命令行交互界面
"""

import argparse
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
from src.tools.file_io_tool import create_file_io_tool

logger = get_logger("Main")


class MultiAgentResearchSystem:
    """
    Multi-Agent技术调研系统
    整合所有Agent，提供统一入口
    """
    
    def __init__(self, llm_config: dict = None):
        """
        初始化系统
        
        Args:
            llm_config: LLM配置
        """
        self.llm_config = llm_config or {}
        self.file_tool = create_file_io_tool()
        
        # 初始化所有Agent
        self._init_agents()
    
    def _init_agents(self):
        """初始化所有Agent"""
        logger.info("Initializing Multi-Agent Research System...")
        
        # 创建PlannerAgent
        self.planner = PlannerAgent(self.llm_config)
        
        # 创建垂域Agent
        self.search_agent = SearchAgent(self.llm_config)
        self.reader_agent = ReaderAgent(self.llm_config)
        self.coder_agent = CoderAgent(self.llm_config)
        self.writer_agent = WriterAgent(self.llm_config)
        
        # 注册子Agent到Planner
        self.planner.register_sub_agent(self.search_agent)
        self.planner.register_sub_agent(self.reader_agent)
        self.planner.register_sub_agent(self.coder_agent)
        self.planner.register_sub_agent(self.writer_agent)
        
        logger.info("All agents initialized successfully")
        logger.info(f"Registered agents: {list(self.planner.sub_agents.keys())}")
    
    def research(self, topic: str, parallel: bool = True) -> str:
        """
        执行技术调研
        
        Args:
            topic: 调研主题
            parallel: 是否并行执行
            
        Returns:
            技术分析报告
        """
        logger.info(f"Starting research on: {topic}")
        
        # 使用Planner执行完整流程
        report = self.planner.research(topic, parallel)
        
        return report
    
    def save_report(self, report: str, filename: str = None) -> str:
        """
        保存报告到文件
        
        Args:
            report: 报告内容
            filename: 文件名（不含扩展名）
            
        Returns:
            保存结果
        """
        if not filename:
            from datetime import datetime
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"research_report_{timestamp}"
        
        return self.writer_agent.file_tool.write(
            str(self.writer_agent.file_tool.base_dir / f"{filename}.md"),
            report
        )


def load_config():
    """加载配置文件"""
    import yaml
    config_path = Path(__file__).parent.parent / "config.yaml"
    
    if not config_path.exists():
        logger.warning("config.yaml not found, using defaults")
        return {}
    
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            return yaml.safe_load(f)
    except Exception as e:
        logger.error(f"Failed to load config: {e}")
        return {}


def main():
    """主函数"""
    parser = argparse.ArgumentParser(
        description="Multi-Agent Research System - 智能技术调研助手",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python main.py "RAG技术最新进展"
  python main.py "分析Transformer架构" --sequential
  python main.py "调研量子计算" --output my_report
        """
    )
    
    parser.add_argument(
        'topic',
        nargs='?',
        help='调研主题'
    )
    
    parser.add_argument(
        '--sequential',
        action='store_true',
        help='串行执行任务（默认并行）'
    )
    
    parser.add_argument(
        '--output',
        '-o',
        help='输出文件名（不含扩展名）'
    )
    
    parser.add_argument(
        '--interactive',
        '-i',
        action='store_true',
        help='交互模式'
    )
    
    parser.add_argument(
        '--list-agents',
        action='store_true',
        help='列出所有可用的Agent'
    )
    
    args = parser.parse_args()
    
    # 加载配置
    config = load_config()
    llm_config = config.get('llm', {})
    
    # 列出Agent
    if args.list_agents:
        print("=" * 50)
        print("Available Agents:")
        print("=" * 50)
        agents = [
            ("planner", "任务规划Agent - 协调整个调研流程"),
            ("search_agent", "搜索Agent - 执行网络搜索"),
            ("reader_agent", "阅读Agent - 读取网页内容"),
            ("coder_agent", "代码Agent - 执行Python代码"),
            ("writer_agent", "写作Agent - 撰写分析报告"),
        ]
        for name, desc in agents:
            print(f"  • {name}: {desc}")
        print("=" * 50)
        return
    
    # 交互模式
    if args.interactive or not args.topic:
        print("=" * 60)
        print("  Multi-Agent Research System - 交互模式")
        print("=" * 60)
        print("\n输入您想调研的技术主题，按回车确认。输入 'quit' 退出。\n")
        
        system = MultiAgentResearchSystem(llm_config)
        
        while True:
            try:
                topic = input("\n调研主题> ").strip()
                
                if not topic:
                    continue
                
                if topic.lower() in ['quit', 'exit', 'q']:
                    print("感谢使用，再见！")
                    break
                
                print("\n正在调研，请稍候...\n")
                print("-" * 60)
                
                report = system.research(topic, parallel=not args.sequential)
                
                print(report)
                print("-" * 60)
                
                # 保存报告
                save = input("\n是否保存报告? (y/n) ").strip().lower()
                if save == 'y':
                    result = system.save_report(report, args.output)
                    print(result)
                
            except KeyboardInterrupt:
                print("\n\n已取消，再见！")
                break
            except Exception as e:
                logger.error(f"Error: {e}")
                print(f"\n发生错误: {e}")
        
        return
    
    # 单次执行
    if not args.topic:
        parser.print_help()
        return
    
    print("=" * 60)
    print(f"  调研主题: {args.topic}")
    print("=" * 60)
    print("\n初始化系统...\n")
    
    try:
        system = MultiAgentResearchSystem(llm_config)
        print("开始调研...\n")
        
        report = system.research(args.topic, parallel=not args.sequential)
        
        print("\n" + "=" * 60)
        print("  调研报告")
        print("=" * 60 + "\n")
        print(report)
        
        # 保存报告
        if args.output:
            result = system.save_report(report, args.output)
            print(f"\n{result}")
        else:
            save = input("\n是否保存报告? (y/n) ").strip().lower()
            if save == 'y':
                result = system.save_report(report, args.output)
                print(result)
        
    except Exception as e:
        logger.error(f"System error: {e}")
        print(f"\n系统错误: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
