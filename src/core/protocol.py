"""
A2A (Agent-to-Agent) 通信协议
定义Agent之间的消息格式和路由机制
"""

import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Callable
from typing import Union
from ..utils.logger import get_logger

logger = get_logger("A2A-Protocol")


class MessageType(Enum):
    """消息类型枚举"""
    TASK_ASSIGN = "TASK_ASSIGN"      # 任务分配
    TASK_RESULT = "TASK_RESULT"       # 任务结果
    QUERY = "QUERY"                   # 查询请求
    RESPONSE = "RESPONSE"             # 响应
    ERROR = "ERROR"                   # 错误
    HEARTBEAT = "HEARTBEAT"           # 心跳


@dataclass
class Message:
    """
    A2A消息格式
    {
        sender: str,          # 发送者
        receiver: str,        # 接收者 (None表示广播)
        msg_type: MessageType,# 消息类型
        content: Any,         # 消息内容
        timestamp: float,     # 时间戳
        msg_id: str,          # 消息ID
        correlation_id: str,  # 关联ID (用于请求-响应匹配)
        metadata: Dict        # 元数据
    }
    """
    sender: str
    receiver: Optional[str]
    msg_type: MessageType
    content: Any
    timestamp: float = field(default_factory=time.time)
    msg_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    correlation_id: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "msg_id": self.msg_id,
            "sender": self.sender,
            "receiver": self.receiver,
            "msg_type": self.msg_type.value,
            "content": self.content,
            "timestamp": self.timestamp,
            "correlation_id": self.correlation_id,
            "metadata": self.metadata
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Message":
        """从字典创建消息"""
        return cls(
            msg_id=data.get("msg_id", str(uuid.uuid4())),
            sender=data["sender"],
            receiver=data.get("receiver"),
            msg_type=MessageType(data["msg_type"]),
            content=data["content"],
            timestamp=data.get("timestamp", time.time()),
            correlation_id=data.get("correlation_id"),
            metadata=data.get("metadata", {})
        )
    
    def create_response(self, content: Any, **kwargs) -> "Message":
        """创建响应消息"""
        return Message(
            sender=self.receiver or "",
            receiver=self.sender,
            msg_type=MessageType.RESPONSE,
            content=content,
            correlation_id=self.msg_id,
            **kwargs
        )
    
    def create_error_response(self, error: str, **kwargs) -> "Message":
        """创建错误响应消息"""
        return Message(
            sender=self.receiver or "",
            receiver=self.sender,
            msg_type=MessageType.ERROR,
            content={"error": error},
            correlation_id=self.msg_id,
            **kwargs
        )


class A2AProtocol:
    """
    A2A通信协议实现
    负责消息的发送、接收和路由
    """
    
    def __init__(self, agent_name: str):
        """
        初始化A2A协议
        
        Args:
            agent_name: 当前Agent名称
        """
        self.agent_name = agent_name
        self._message_handlers: Dict[MessageType, List[Callable]] = {
            msg_type: [] for msg_type in MessageType
        }
        self._pending_requests: Dict[str, Message] = {}
        self._message_queue: List[Message] = []
        logger.info(f"A2A Protocol initialized for agent: {agent_name}")
    
    def register_handler(
        self, 
        msg_type: MessageType, 
        handler: Callable[[Message], Optional[Message]]
    ):
        """
        注册消息处理器
        
        Args:
            msg_type: 消息类型
            handler: 处理函数，接收Message返回可选的响应Message
        """
        self._message_handlers[msg_type].append(handler)
        logger.debug(f"Registered handler for {msg_type.value} in {self.agent_name}")
    
    def send_message(
        self,
        receiver: str,
        msg_type: MessageType,
        content: Any,
        metadata: Dict[str, Any] = None
    ) -> Message:
        """
        发送消息
        
        Args:
            receiver: 接收者名称
            msg_type: 消息类型
            content: 消息内容
            metadata: 元数据
            
        Returns:
            发送的消息
        """
        message = Message(
            sender=self.agent_name,
            receiver=receiver,
            msg_type=msg_type,
            content=content,
            metadata=metadata or {}
        )
        logger.info(f"[{self.agent_name}] -> [{receiver}]: {msg_type.value}")
        return message
    
    def receive_message(self, message: Message) -> Optional[Message]:
        """
        接收并处理消息
        
        Args:
            message: 收到的消息
            
        Returns:
            可选的响应消息
        """
        # 检查是否是发给自己的消息
        if message.receiver and message.receiver != self.agent_name:
            logger.warning(f"Message not for {self.agent_name}, received anyway for routing")
        
        logger.info(f"[{self.agent_name}] received: {message.msg_type.value} from {message.sender}")
        
        # 调用注册的处理器
        handlers = self._message_handlers.get(message.msg_type, [])
        response = None
        
        for handler in handlers:
            try:
                result = handler(message)
                if result:
                    response = result
                    break
            except Exception as e:
                logger.error(f"Handler error: {e}")
                response = message.create_error_response(str(e))
        
        return response
    
    def create_task_assign(
        self,
        receiver: str,
        task: Dict[str, Any],
        priority: int = 0
    ) -> Message:
        """
        创建任务分配消息
        
        Args:
            receiver: 接收者Agent
            task: 任务内容
            priority: 优先级
        """
        return self.send_message(
            receiver=receiver,
            msg_type=MessageType.TASK_ASSIGN,
            content=task,
            metadata={"priority": priority}
        )
    
    def create_result_message(
        self,
        receiver: str,
        task_id: str,
        result: Any,
        success: bool = True
    ) -> Message:
        """
        创建任务结果消息
        
        Args:
            receiver: 接收者
            task_id: 关联的任务ID
            result: 结果内容
            success: 是否成功
        """
        return self.send_message(
            receiver=receiver,
            msg_type=MessageType.TASK_RESULT,
            content={
                "task_id": task_id,
                "result": result,
                "success": success
            }
        )
    
    def create_query(
        self,
        receiver: str,
        query: str,
        timeout: float = 30.0
    ) -> tuple[Message, str]:
        """
        创建查询请求并记录pending状态
        
        Args:
            receiver: 接收者
            query: 查询内容
            timeout: 超时时间
            
        Returns:
            (消息, correlation_id)
        """
        msg_id = str(uuid.uuid4())
        message = Message(
            sender=self.agent_name,
            receiver=receiver,
            msg_type=MessageType.QUERY,
            content={"query": query},
            correlation_id=msg_id,
            metadata={"timeout": timeout}
        )
        self._pending_requests[msg_id] = message
        logger.info(f"[{self.agent_name}] Query to [{receiver}]: {query[:100]}")
        return message, msg_id
    
    def resolve_response(self, correlation_id: str, response: Message):
        """
        解析响应，更新pending状态
        
        Args:
            correlation_id: 关联ID
            response: 响应消息
        """
        if correlation_id in self._pending_requests:
            del self._pending_requests[correlation_id]
            logger.debug(f"Resolved pending request: {correlation_id}")
    
    def broadcast(
        self,
        msg_type: MessageType,
        content: Any,
        receivers: List[str]
    ) -> List[Message]:
        """
        广播消息给多个接收者
        
        Args:
            msg_type: 消息类型
            content: 内容
            receivers: 接收者列表
        """
        messages = []
        for receiver in receivers:
            msg = self.send_message(receiver, msg_type, content)
            messages.append(msg)
        return messages


class AgentRegistry:
    """
    Agent注册表
    管理所有可用的Agent
    """
    
    _instance = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance
    
    def __init__(self):
        if self._initialized:
            return
        self._initialized = True
        self._agents: Dict[str, Any] = {}
        self._protocols: Dict[str, A2AProtocol] = {}
        logger.info("Agent Registry initialized")
    
    def register(self, name: str, agent: Any, protocol: A2AProtocol = None):
        """
        注册Agent
        
        Args:
            name: Agent名称
            agent: Agent实例
            protocol: A2A协议实例
        """
        self._agents[name] = agent
        if protocol:
            self._protocols[name] = protocol
        logger.info(f"Registered agent: {name}")
    
    def get(self, name: str) -> Optional[Any]:
        """获取Agent"""
        return self._agents.get(name)
    
    def get_protocol(self, name: str) -> Optional[A2AProtocol]:
        """获取Agent的协议实例"""
        return self._protocols.get(name)
    
    def list_agents(self) -> List[str]:
        """列出所有注册的Agent"""
        return list(self._agents.keys())
    
    def unregister(self, name: str):
        """注销Agent"""
        if name in self._agents:
            del self._agents[name]
        if name in self._protocols:
            del self._protocols[name]
        logger.info(f"Unregistered agent: {name}")


# 全局注册表实例
registry = AgentRegistry()
