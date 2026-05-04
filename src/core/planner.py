"""
PlannerAgent
任务规划Agent，负责拆解任务、分派给垂域Agent、汇总结果
"""

import json
import time
from typing import Any, Dict, List, Optional
from concurrent.futures import ThreadPoolExecutor, as_completed

from .agent import BaseAgent, AgentConfig, tool
from .protocol import Message, MessageType, registry
from ..utils.logger import get_logger

logger = get_logger("PlannerAgent")


class PlannerAgent(BaseAgent):
    """
    Planner Agent - 任务规划器
    核心职责:
    1. 任务拆解: 将用户输入拆分为可执行的子任务
    2. 任务分派: 根据子任务类型选择合适的Agent
    3. 结果汇总: 收集各Agent输出，整合为最终报告
    """
    
    def __init__(self, llm_config: Dict[str, Any] = None):
        config = AgentConfig(
            name="planner",
            role="任务规划专家",
            goal="分析用户需求，拆解任务，协调多个Agent协作完成任务"
        )
        super().__init__(config, llm_config)
        
        # 子Agent引用
        self.sub_agents: Dict[str, BaseAgent] = {}
        
        # 任务队列
        self._pending_tasks: List[Dict[str, Any]] = []
        self._completed_tasks: Dict[str, Any] = {}
    
    def register_sub_agent(self, agent: BaseAgent):
        """
        注册子Agent
        
        Args:
            agent: 子Agent实例
        """
        self.sub_agents[agent.name] = agent
        logger.info(f"Registered sub-agent: {agent.name}")
    
    def _register_agent_tools(self):
        """注册Planner专属工具"""
        
        @tool(name="split_task", description="将复杂任务拆解为子任务列表")
        def split_task(self_agent, task: str) -> str:
            """
            拆解任务
            
            Args:
                task: 原始任务描述
                
            Returns:
                拆解后的子任务列表
            """
            prompt = f"""分析以下任务，将其拆解为可执行的子任务。

任务: {task}

请按以下JSON格式返回子任务列表:
{{
    "tasks": [
        {{"id": "task_1", "type": "search", "description": "任务描述", "priority": 1}},
        ...
    ]
}}

任务类型说明:
- search: 需要搜索信息
- read: 需要阅读网页内容
- code: 需要编写或执行代码
- write: 需要撰写内容

请分析任务，输出JSON格式的子任务列表。"""
            
            try:
                response = self_agent.client.chat.completions.create(
                    model=self_agent.llm_config.get('model', 'gpt-4'),
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.7,
                    max_tokens=2000
                )
                result = response.choices[0].message.content
                
                # 解析JSON
                if "```json" in result:
                    result = result.split("```json")[1].split("```")[0]
                elif "```" in result:
                    result = result.split("```")[1].split("```")[0]
                    
                return result.strip()
            except Exception as e:
                logger.error(f"Task split error: {e}")
                return '{"tasks": []}'
        
        @tool(name="route_task", description="根据任务类型选择合适的Agent")
        def route_task(self_agent, task_type: str) -> str:
            """
            路由任务到合适的Agent
            
            Args:
                task_type: 任务类型
                
            Returns:
                目标Agent名称
            """
            # 任务类型到Agent的映射
            routing = {
                "search": "search_agent",
                "read": "reader_agent", 
                "code": "coder_agent",
                "write": "writer_agent"
            }
            agent_name = routing.get(task_type, "search_agent")
            return agent_name
        
        @tool(name="aggregate_results", description="汇总各Agent的结果")
        def aggregate_results(self_agent, results: str) -> str:
            """
            汇总结果
            
            Args:
                results: 各Agent的结果(JSON格式)
                
            Returns:
                汇总后的报告
            """
            prompt = f"""你是一个技术报告撰写专家。请根据以下调研结果，撰写一份完整的技术分析报告。

调研结果:
{results}

报告要求:
1. 结构清晰，包含摘要、各章节内容
2. 内容全面，覆盖主要技术点
3. 有深度分析，不只是堆砌信息
4. 格式规范，适合技术读者

请撰写完整报告:"""
            
            try:
                response = self_agent.client.chat.completions.create(
                    model=self_agent.llm_config.get('model', 'gpt-4'),
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.5,
                    max_tokens=4000
                )
                return response.choices[0].message.content
            except Exception as e:
                logger.error(f"Aggregation error: {e}")
                return f"报告生成失败: {e}"
        
        # 注册工具
        self.register_tool(split_task._tool_def)
        self.register_tool(route_task._tool_def)
        self.register_tool(aggregate_results._tool_def)
    
    def split_tasks(self, user_input: str) -> List[Dict[str, Any]]:
        """
        拆解用户输入为子任务
        
        Args:
            user_input: 用户输入
            
        Returns:
            子任务列表
        """
        logger.info(f"[{self.name}] Splitting task: {user_input[:50]}...")
        
        tool_result = self.execute_tool("split_task", {"task": user_input})
        
        try:
            # 提取JSON
            tasks_json = tool_result
            if "```json" in tasks_json:
                tasks_json = tasks_json.split("```json")[1].split("```")[0]
            elif "```" in tasks_json:
                tasks_json = tasks_json.split("```")[1].split("```")[0]
                
            tasks_data = json.loads(tasks_json.strip())
            tasks = tasks_data.get('tasks', [])
            
            logger.info(f"Split into {len(tasks)} tasks")
            return tasks
            
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse tasks: {e}")
            return []
    
    def route_to_agent(self, task: Dict[str, Any]) -> Optional[BaseAgent]:
        """
        将任务路由到合适的Agent
        
        Args:
            task: 任务描述
            
        Returns:
            目标Agent或None
        """
        task_type = task.get('type', 'search')
        
        # 使用路由工具
        agent_name = self.execute_tool("route_task", {"task_type": task_type})
        agent_name = agent_name.strip()
        
        agent = self.sub_agents.get(agent_name)
        if not agent:
            logger.warning(f"Agent {agent_name} not found, defaulting to search")
            agent = self.sub_agents.get('search_agent')
        
        return agent
    
    def execute_single_task(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """
        执行单个任务
        
        Args:
            task: 任务描述
            
        Returns:
            执行结果
        """
        task_id = task.get('id', f'task_{time.time()}')
        task_type = task.get('type', 'search')
        description = task.get('description', str(task))
        
        logger.info(f"[{self.name}] Executing task {task_id}: {description[:50]}...")
        
        agent = self.route_to_agent(task)
        if not agent:
            return {
                "task_id": task_id,
                "success": False,
                "error": "No suitable agent found",
                "result": None
            }
        
        try:
            # 创建A2A任务消息
            message = self.protocol.create_task_assign(
                receiver=agent.name,
                task={
                    "id": task_id,
                    "type": task_type,
                    "description": description,
                    "original_task": task
                }
            )
            
            # 直接调用Agent处理
            response = agent.receive_message(message)
            
            if response and response.msg_type == MessageType.RESPONSE:
                result = response.content.get('result', response.content)
                return {
                    "task_id": task_id,
                    "success": True,
                    "agent": agent.name,
                    "result": result
                }
            else:
                return {
                    "task_id": task_id,
                    "success": False,
                    "error": "Agent returned no response",
                    "result": None
                }
                
        except Exception as e:
            logger.error(f"Task {task_id} execution error: {e}")
            return {
                "task_id": task_id,
                "success": False,
                "error": str(e),
                "result": None
            }
    
    def execute_parallel(self, tasks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        并行执行任务
        
        Args:
            tasks: 任务列表
            
        Returns:
            结果列表
        """
        logger.info(f"[{self.name}] Executing {len(tasks)} tasks in parallel")
        
        results = []
        with ThreadPoolExecutor(max_workers=min(len(tasks), 5)) as executor:
            future_to_task = {
                executor.submit(self.execute_single_task, task): task 
                for task in tasks
            }
            
            for future in as_completed(future_to_task):
                task = future_to_task[future]
                try:
                    result = future.result()
                    results.append(result)
                except Exception as e:
                    logger.error(f"Task {task.get('id')} raised exception: {e}")
                    results.append({
                        "task_id": task.get('id'),
                        "success": False,
                        "error": str(e)
                    })
        
        return results
    
    def execute_sequential(self, tasks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        串行执行任务
        
        Args:
            tasks: 任务列表
            
        Returns:
            结果列表
        """
        logger.info(f"[{self.name}] Executing {len(tasks)} tasks sequentially")
        
        results = []
        for task in tasks:
            result = self.execute_single_task(task)
            results.append(result)
            
            # 如果当前是写作任务且有重要结果，后续任务可能需要
            if task.get('type') == 'write' and result.get('success'):
                self.working_memory.store_result(task.get('id'), result.get('result'))
        
        return results
    
    def aggregate(self, results: List[Dict[str, Any]], user_input: str) -> str:
        """
        汇总各Agent结果
        
        Args:
            results: 各任务执行结果
            user_input: 原始用户输入
            
        Returns:
            最终报告
        """
        logger.info(f"[{self.name}] Aggregating {len(results)} results")
        
        # 构建汇总输入
        formatted_results = []
        for r in results:
            if r.get('success'):
                formatted_results.append({
                    "task_id": r.get('task_id'),
                    "agent": r.get('agent', 'unknown'),
                    "result": r.get('result', '')
                })
        
        results_json = json.dumps(formatted_results, ensure_ascii=False, indent=2)
        
        # 调用聚合工具
        return self.execute_tool("aggregate_results", {"results": results_json})
    
    def plan(self, user_input: str, parallel: bool = True) -> str:
        """
        执行完整的规划流程
        
        Args:
            user_input: 用户输入
            parallel: 是否并行执行
            
        Returns:
            最终报告
        """
        logger.info(f"[{self.name}] Starting planning for: {user_input[:50]}...")
        
        # Step 1: 任务拆解
        tasks = self.split_tasks(user_input)
        if not tasks:
            return "任务拆解失败，无法继续执行"
        
        # Step 2: 任务执行
        if parallel:
            results = self.execute_parallel(tasks)
        else:
            results = self.execute_sequential(tasks)
        
        # Step 3: 结果汇总
        report = self.aggregate(results, user_input)
        
        logger.info(f"[{self.name}] Planning complete")
        return report
    
    def handle_message(self, message: Message) -> Optional[Message]:
        """处理A2A消息"""
        if message.msg_type == MessageType.TASK_ASSIGN:
            # 接收用户任务
            task = message.content.get('task', message.content)
            parallel = message.content.get('parallel', True)
            
            report = self.plan(str(task), parallel)
            
            return message.create_response({
                "report": report,
                "success": True
            })
        
        return super().handle_message(message)
    
    def research(self, topic: str, parallel: bool = True) -> str:
        """
        执行完整的技术调研
        
        这是对外的主要接口方法
        
        Args:
            topic: 调研主题
            parallel: 是否并行执行
            
        Returns:
            技术分析报告
        """
        logger.info(f"[{self.name}] Research starting: {topic}")
        
        # 记录任务
        self.working_memory.set_task_state("current_topic", topic)
        self.working_memory.set_task_state("start_time", time.time())
        
        # 执行规划
        report = self.plan(topic, parallel)
        
        # 记录完成状态
        self.working_memory.set_task_state("completed", True)
        self.working_memory.set_task_state("end_time", time.time())
        
        return report
