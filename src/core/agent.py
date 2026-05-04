"""
BaseAgent基类
实现Agent的基础框架，包括工具注册、ReAct循环等
"""

import json
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Type
from functools import wraps

from openai import OpenAI
import yaml
from pathlib import Path

from .memory import Memory, WorkingMemory, MemoryType
from .protocol import A2AProtocol, Message, MessageType, registry
from ..utils.logger import get_logger

logger = get_logger("BaseAgent")


@dataclass
class Tool:
    """
    工具定义
    {
        name: str,           # 工具名称
        description: str,    # 工具描述
        parameters: Dict,    # 参数定义
        func: Callable       # 执行函数
    }
    """
    name: str
    description: str
    parameters: Dict[str, Any]
    func: Callable
    
    def to_openai_format(self) -> Dict[str, Any]:
        """转换为OpenAI工具格式"""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters
            }
        }


def tool(name: str = None, description: str = None):
    """
    工具注册装饰器
    
    用法:
        @tool(name="search", description="搜索网络")
        def search(query: str) -> str:
            ...
    """
    def decorator(func: Callable) -> Callable:
        # 提取函数签名作为参数定义
        import inspect
        sig = inspect.signature(func)
        properties = {}
        required = []
        
        for param_name, param in sig.parameters.items():
            if param_name == 'self':
                continue
            param_type = "string"
            if param.annotation == int:
                param_type = "integer"
            elif param.annotation == float:
                param_type = "number"
            elif param.annotation == bool:
                param_type = "boolean"
            elif param.annotation == list:
                param_type = "array"
            elif param.annotation == dict:
                param_type = "object"
                
            properties[param_name] = {
                "type": param_type,
                "description": f"Parameter {param_name}"
            }
            if param.default == inspect.Parameter.empty:
                required.append(param_name)
        
        tool_def = Tool(
            name=name or func.__name__,
            description=description or func.__doc__ or "",
            parameters={
                "type": "object",
                "properties": properties,
                "required": required
            },
            func=func
        )
        
        @wraps(func)
        def wrapper(*args, **kwargs):
            return func(*args, **kwargs)
        
        # 将工具定义附加到函数上
        wrapper._tool_def = tool_def
        return wrapper
    
    return decorator


@dataclass
class AgentConfig:
    """Agent配置"""
    name: str
    role: str
    goal: str
    max_steps: int = 10
    retry_times: int = 3
    model: str = "gpt-4"
    temperature: float = 0.7
    max_tokens: int = 4096


class BaseAgent(ABC):
    """
    Agent基类
    实现ReAct循环和工具调用机制
    """
    
    def __init__(
        self,
        config: AgentConfig,
        llm_config: Dict[str, Any] = None
    ):
        """
        初始化Agent
        
        Args:
            config: Agent配置
            llm_config: LLM配置
        """
        self.config = config
        self.name = config.name
        self.role = config.role
        self.goal = config.goal
        
        # 加载LLM配置
        self.llm_config = self._load_llm_config(llm_config)
        
        # 初始化组件
        self.memory = Memory(
            max_tokens=self.llm_config.get('max_context_tokens', 8000),
            model=self.llm_config.get('model', 'gpt-4')
        )
        self.working_memory = WorkingMemory()
        self.protocol = A2AProtocol(self.name)
        
        # 工具注册
        self._tools: Dict[str, Tool] = {}
        self._register_default_tools()
        self._register_agent_tools()
        
        # LLM客户端
        self.client = OpenAI(
            api_key=self.llm_config.get('api_key'),
            base_url=self.llm_config.get('base_url')
        )
        
        # 注册到全局注册表
        registry.register(self.name, self, self.protocol)
        
        # 设置系统提示
        self._setup_system_prompt()
        
        logger.info(f"Initialized {self.name} with role: {self.role}")
    
    def _load_llm_config(self, override: Dict[str, Any] = None) -> Dict[str, Any]:
        """从配置文件加载LLM配置"""
        config_path = Path(__file__).parent.parent.parent / "config.yaml"
        default_config = {
            'base_url': 'https://api.openai.com/v1',
            'api_key': 'your-api-key',
            'model': 'gpt-4',
            'max_tokens': 4096,
            'temperature': 0.7,
            'timeout': 120,
            'max_context_tokens': 8000
        }
        
        if config_path.exists():
            try:
                with open(config_path, 'r', encoding='utf-8') as f:
                    yaml_config = yaml.safe_load(f)
                    llm_cfg = yaml_config.get('llm', {})
                    agent_cfg = yaml_config.get('agent', {})
                    default_config.update(llm_cfg)
                    default_config.update(agent_cfg)
            except Exception as e:
                logger.warning(f"Failed to load config: {e}")
        
        if override:
            default_config.update(override)
        
        return default_config
    
    def _setup_system_prompt(self):
        """设置系统提示"""
        system_prompt = f"""你是 {self.role}。
        
目标: {self.goal}

能力:
- 理解用户请求
- 使用可用工具完成任务
- 通过A2A协议与其他Agent协作

工作流程:
1. 理解任务要求
2. 选择合适的工具
3. 执行并观察结果
4. 根据需要调整策略

响应格式:
请按照以下格式回复:
Thought: 你的思考过程
Action: 工具名称
Action Input: 工具参数(JSON格式)
"""
        self.memory.set_system_prompt(system_prompt)
    
    @abstractmethod
    def _register_agent_tools(self):
        """子类实现：注册Agent专属工具"""
        pass
    
    def _register_default_tools(self):
        """注册默认工具"""
        # 通用工具可以在此添加
        pass
    
    def register_tool(self, tool: Tool):
        """手动注册工具"""
        self._tools[tool.name] = tool
        logger.debug(f"Registered tool: {tool.name}")
    
    def get_tools(self) -> List[Tool]:
        """获取所有工具"""
        return list(self._tools.values())
    
    def get_tools_for_llm(self) -> List[Dict[str, Any]]:
        """获取LLM可用的工具格式"""
        return [tool.to_openai_format() for tool in self._tools.values()]
    
    def execute_tool(self, tool_name: str, params: Dict[str, Any]) -> str:
        """
        执行工具
        
        Args:
            tool_name: 工具名称
            params: 参数
            
        Returns:
            执行结果
        """
        tool = self._tools.get(tool_name)
        if not tool:
            return f"Error: Tool '{tool_name}' not found"
        
        try:
            logger.info(f"Executing tool: {tool_name} with params: {params}")
            result = tool.func(self, **params)
            
            # 记录到记忆
            params_str = json.dumps(params, ensure_ascii=False)
            self.memory.add_tool_call(tool_name, params_str, str(result)[:500])
            
            return str(result)
        except TypeError as e:
            # 参数不匹配
            logger.error(f"Tool parameter error: {e}")
            return f"Error: Parameter mismatch - {e}"
        except Exception as e:
            logger.error(f"Tool execution error: {e}")
            return f"Error: {e}"
    
    def think(self, user_input: str) -> str:
        """
        让LLM进行思考，决定下一步行动
        
        Args:
            user_input: 用户输入
            
        Returns:
            LLM响应
        """
        messages = self.memory.get_context()
        messages.append({"role": "user", "content": user_input})
        
        tools = self.get_tools_for_llm()
        
        try:
            response = self.client.chat.completions.create(
                model=self.llm_config.get('model', 'gpt-4'),
                messages=messages,
                tools=tools if tools else None,
                temperature=self.config.temperature,
                max_tokens=self.config.max_tokens
            )
            
            assistant_message = response.choices[0].message
            content = assistant_message.content or ""
            
            # 记录助手响应
            self.memory.add(content, MemoryType.ASSISTANT)
            
            return content, assistant_message
            
        except Exception as e:
            logger.error(f"LLM call error: {e}")
            return f"Error: {e}", None
    
    def react_loop(self, task: str, max_steps: int = None) -> str:
        """
        ReAct主循环
        Think → Act → Observe → Think...
        
        Args:
            task: 任务描述
            max_steps: 最大步数
            
        Returns:
            最终结果
        """
        max_steps = max_steps or self.config.max_steps
        logger.info(f"[{self.name}] Starting ReAct loop for task: {task}")
        
        self.memory.add_user_message(task)
        
        for step in range(max_steps):
            logger.info(f"[{self.name}] Step {step + 1}/{max_steps}")
            
            # Think
            content, assistant_msg = self.think(task)
            
            if assistant_msg is None:
                return "LLM调用失败"
            
            # 检查是否需要调用工具
            if assistant_msg.tool_calls:
                for tool_call in assistant_msg.tool_calls:
                    tool_name = tool_call.function.name
                    try:
                        args = json.loads(tool_call.function.arguments)
                    except json.JSONDecodeError:
                        args = {}
                    
                    # Act
                    logger.info(f"[{self.name}] Calling tool: {tool_name}")
                    result = self.execute_tool(tool_name, args)
                    
                    # Observe - 将结果反馈给LLM
                    self.memory.add(result, MemoryType.OBSERVATION, 
                                  {"tool": tool_name, "step": step})
                    
                    # 将工具结果加入上下文
                    messages = self.memory.get_context()
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": result
                    })
                
                # 继续下一轮
                task = "Based on the tool results, continue your work."
            else:
                # 没有工具调用，任务完成
                logger.info(f"[{self.name}] No more tools to call, task completed")
                break
        
        # 获取最终结果
        recent = self.memory.get_recent_items(2)
        if recent:
            return recent[-1].content
        
        return "任务完成，但未返回有效结果"
    
    def handle_message(self, message: Message) -> Optional[Message]:
        """
        处理收到的A2A消息
        
        Args:
            message: 收到的消息
            
        Returns:
            可选的响应消息
        """
        logger.info(f"[{self.name}] Handling message: {message.msg_type}")
        
        if message.msg_type == MessageType.TASK_ASSIGN:
            # 执行分配的任务
            task_content = message.content
            task = task_content.get('task', task_content)
            task_id = task_content.get('id', message.msg_id)
            
            try:
                result = self.react_loop(str(task))
                self.working_memory.store_result(task_id, result)
                return message.create_response({
                    "task_id": task_id,
                    "result": result,
                    "success": True
                })
            except Exception as e:
                logger.error(f"Task execution error: {e}")
                return message.create_error_response(str(e))
        
        elif message.msg_type == MessageType.QUERY:
            query = message.content.get('query', message.content)
            result = self.react_loop(str(query))
            return message.create_response(result)
        
        else:
            return message.create_response("Message type not handled")
    
    def receive_message(self, message: Message):
        """接收并处理消息"""
        response = self.handle_message(message)
        return response
    
    def reset(self):
        """重置Agent状态"""
        self.memory.clear()
        self.working_memory.clear()
        logger.info(f"[{self.name}] Reset complete")
