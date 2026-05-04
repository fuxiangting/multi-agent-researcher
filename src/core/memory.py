"""
Memory模块
管理Agent的上下文记忆，包括短期记忆和工作记忆
"""

import time
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional
from enum import Enum
import tiktoken


class MemoryType(Enum):
    """记忆类型枚举"""
    SYSTEM = "system"      # 系统提示
    USER = "user"          # 用户输入
    ASSISTANT = "assistant" # AI响应
    TOOL = "tool"          # 工具调用
    OBSERVATION = "observation"  # 观察结果


@dataclass
class MemoryItem:
    """记忆条目"""
    content: str
    memory_type: MemoryType
    timestamp: float = field(default_factory=time.time)
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "content": self.content,
            "memory_type": self.memory_type.value,
            "timestamp": self.timestamp,
            "metadata": self.metadata
        }


class Memory:
    """
    上下文记忆管理器
    管理短期记忆（对话历史）和工作记忆（任务状态）
    """
    
    def __init__(
        self,
        max_tokens: int = 8000,
        model: str = "gpt-4"
    ):
        """
        初始化记忆管理器
        
        Args:
            max_tokens: 最大token数
            model: 用于计算token的模型
        """
        self.max_tokens = max_tokens
        self.model = model
        self._short_term: List[MemoryItem] = []
        self._system_prompt: Optional[str] = None
        self._encoder = self._init_encoder()
    
    def _init_encoder(self):
        """初始化token编码器"""
        try:
            return tiktoken.encoding_for_model(self.model)
        except Exception:
            # 回退到cl100k_base编码
            return tiktoken.get_encoding("cl100k_base")
    
    def count_tokens(self, text: str) -> int:
        """计算文本的token数"""
        return len(self._encoder.encode(text))
    
    def set_system_prompt(self, prompt: str):
        """设置系统提示"""
        self._system_prompt = prompt
    
    def add(self, content: str, memory_type: MemoryType, metadata: Dict[str, Any] = None):
        """
        添加记忆
        
        Args:
            content: 内容
            memory_type: 记忆类型
            metadata: 元数据
        """
        item = MemoryItem(
            content=content,
            memory_type=memory_type,
            metadata=metadata or {}
        )
        self._short_term.append(item)
        self._auto_truncate()
    
    def add_user_message(self, content: str):
        """添加用户消息"""
        self.add(content, MemoryType.USER)
    
    def add_assistant_message(self, content: str):
        """添加助手消息"""
        self.add(content, MemoryType.ASSISTANT)
    
    def add_tool_call(self, tool_name: str, args: str, result: str):
        """添加工具调用记录"""
        content = f"[TOOL CALL] {tool_name}\nArgs: {args}\nResult: {result}"
        self.add(content, MemoryType.TOOL, {"tool_name": tool_name})
    
    def add_observation(self, content: str):
        """添加观察结果"""
        self.add(content, MemoryType.OBSERVATION)
    
    def _auto_truncate(self):
        """自动截断超出的记忆"""
        if not self._system_prompt:
            return
            
        system_tokens = self.count_tokens(self._system_prompt)
        available_tokens = self.max_tokens - system_tokens
        
        # 计算当前使用token数
        total_tokens = 0
        items_to_keep = []
        
        # 从最新到最旧遍历
        for item in reversed(self._short_term):
            item_tokens = self.count_tokens(item.content) + 10  # 额外开销
            if total_tokens + item_tokens <= available_tokens:
                items_to_keep.insert(0, item)
                total_tokens += item_tokens
            else:
                break
        
        self._short_term = items_to_keep
    
    def get_context(self) -> List[Dict[str, str]]:
        """
        获取用于LLM的对话上下文
        
        Returns:
            消息列表
        """
        messages = []
        
        # 添加系统提示
        if self._system_prompt:
            messages.append({"role": "system", "content": self._system_prompt})
        
        # 添加对话历史
        for item in self._short_term:
            role = self._get_role(item.memory_type)
            if role:
                messages.append({"role": role, "content": item.content})
        
        return messages
    
    def _get_role(self, memory_type: MemoryType) -> Optional[str]:
        """根据记忆类型获取角色"""
        mapping = {
            MemoryType.USER: "user",
            MemoryType.ASSISTANT: "assistant",
            MemoryType.SYSTEM: "system",
            MemoryType.TOOL: "assistant",
            MemoryType.OBSERVATION: "assistant"
        }
        return mapping.get(memory_type)
    
    def get_recent_items(self, n: int = 5) -> List[MemoryItem]:
        """获取最近N条记忆"""
        return self._short_term[-n:] if self._short_term else []
    
    def clear(self):
        """清空短期记忆"""
        self._short_term.clear()
    
    def get_token_count(self) -> int:
        """获取当前token总数"""
        count = 0
        if self._system_prompt:
            count += self.count_tokens(self._system_prompt)
        for item in self._short_term:
            count += self.count_tokens(item.content) + 10
        return count


class WorkingMemory:
    """
    工作记忆：管理当前任务的中间状态和结果
    """
    
    def __init__(self):
        self._task_state: Dict[str, Any] = {}
        self._intermediate_results: Dict[str, Any] = {}
        self._task_queue: List[Dict[str, Any]] = []
    
    def set_task_state(self, key: str, value: Any):
        """设置任务状态"""
        self._task_state[key] = value
    
    def get_task_state(self, key: str, default: Any = None) -> Any:
        """获取任务状态"""
        return self._task_state.get(key, default)
    
    def store_result(self, task_id: str, result: Any):
        """存储任务结果"""
        self._intermediate_results[task_id] = {
            "result": result,
            "timestamp": time.time()
        }
    
    def get_result(self, task_id: str) -> Optional[Any]:
        """获取任务结果"""
        data = self._intermediate_results.get(task_id)
        return data["result"] if data else None
    
    def add_task(self, task: Dict[str, Any]):
        """添加任务到队列"""
        task["id"] = task.get("id", f"task_{len(self._task_queue)}")
        task["status"] = "pending"
        self._task_queue.append(task)
    
    def get_pending_tasks(self) -> List[Dict[str, Any]]:
        """获取待处理任务"""
        return [t for t in self._task_queue if t.get("status") == "pending"]
    
    def complete_task(self, task_id: str):
        """标记任务完成"""
        for task in self._task_queue:
            if task.get("id") == task_id:
                task["status"] = "completed"
                break
    
    def get_all_results(self) -> Dict[str, Any]:
        """获取所有结果"""
        return {
            task["id"]: self.get_result(task["id"])
            for task in self._task_queue
            if task.get("status") == "completed"
        }
    
    def clear(self):
        """清空工作记忆"""
        self._task_state.clear()
        self._intermediate_results.clear()
        self._task_queue.clear()
