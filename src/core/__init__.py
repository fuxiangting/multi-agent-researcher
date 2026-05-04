"""
Core module for Multi-Agent Research System
包含Agent基类、Planner、A2A协议和Memory管理
"""

from .agent import BaseAgent
from .planner import PlannerAgent
from .protocol import A2AProtocol, Message, MessageType
from .memory import Memory, WorkingMemory

__all__ = [
    "BaseAgent",
    "PlannerAgent",
    "A2AProtocol",
    "Message",
    "MessageType",
    "Memory",
    "WorkingMemory",
]
