# Multi-Agent Research System - 架构设计文档

> 本文档详细描述了Multi-Agent技术调研系统的技术架构、设计理念和实现细节

## 目录

1. [设计理念](#1-设计理念)
2. [系统架构](#2-系统架构)
3. [核心模块设计](#3-核心模块设计)
4. [A2A通信协议](#4-a2a通信协议)
5. [Agent实现](#5-agent实现)
6. [工具层设计](#6-工具层设计)
7. [设计原则总结](#7-设计原则总结)
8. [扩展与演进](#8-扩展与演进)

---

## 1. 设计理念

### 1.1 背景

随着大语言模型(LLM)能力的不断提升，单一Agent在处理复杂任务时面临诸多局限：
- 知识边界受限
- 工具能力单一
- 难以处理多步骤复杂任务

Multi-Agent系统通过多个专业Agent的协作，可以有效解决这些问题。

### 1.2 设计目标

本系统旨在实现：
1. **任务自动拆解**：将复杂任务分解为可执行的子任务
2. **专业Agent协作**：不同Agent负责不同领域的专业任务
3. **标准化通信**：通过A2A协议实现Agent间消息传递
4. **上下文管理**：有效管理长对话的上下文
5. **工具生态**：丰富可扩展的工具集

### 1.3 核心原则

- **模块化**：各组件职责清晰，可独立测试
- **可扩展**：易于添加新的Agent和工具
- **容错性**：完善的错误处理和恢复机制
- **可观测性**：完整的日志记录

---

## 2. 系统架构

### 2.1 整体架构图

```
┌─────────────────────────────────────────────────────────────────┐
│                        用户层 (User Layer)                       │
│                    命令行界面 / API接口 / Web界面                  │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                     系统入口 (Main Entry)                         │
│                      MultiAgentResearchSystem                     │
└─────────────────────────────────────────────────────────────────┘
                              │
        ┌─────────────────────┼─────────────────────┐
        │                     │                     │
        ▼                     ▼                     ▼
┌───────────────┐    ┌───────────────┐    ┌───────────────┐
│  PlannerAgent │◄──►│  DomainAgents │◄──►│  Tools Layer  │
│  (规划协调)    │    │  (垂域执行)    │    │  (工具生态)   │
└───────────────┘    └───────────────┘    └───────────────┘
        │                     │                     │
        └─────────────────────┼─────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                     A2A Protocol (通信层)                         │
│                  消息格式 / 路由机制 / 协议规范                     │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                     Memory System (记忆层)                        │
│            短期记忆 / 工作记忆 / 上下文截断                         │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                        LLM Provider (LLM层)                       │
│                    OpenAI / Azure / 本地模型                      │
└─────────────────────────────────────────────────────────────────┘
```

### 2.2 模块职责

| 模块 | 职责 | 关键组件 |
|------|------|----------|
| 用户层 | 用户交互 | CLI、API |
| 系统入口 | 流程编排 | MultiAgentResearchSystem |
| PlannerAgent | 任务规划协调 | 任务拆解、结果汇总 |
| DomainAgents | 具体任务执行 | Search/Reader/Coder/Writer |
| 工具层 | 原子能力提供 | Search、WebReader、CodeExec、FileIO |
| A2A Protocol | Agent通信 | Message、Router |
| Memory | 上下文管理 | Memory、WorkingMemory |
| LLM Provider | 推理能力 | OpenAI SDK |

---

## 3. 核心模块设计

### 3.1 BaseAgent

BaseAgent是所有Agent的基类，提供通用能力：

```python
class BaseAgent(ABC):
    def __init__(self, config, llm_config):
        self.memory = Memory()           # 上下文记忆
        self.working_memory = WorkingMemory()  # 工作记忆
        self.protocol = A2AProtocol()    # A2A通信
        self._tools = {}                   # 已注册工具
        self.client = OpenAI()             # LLM客户端
```

**核心方法：**
- `react_loop()`: ReAct主循环
- `execute_tool()`: 工具执行
- `think()`: LLM推理
- `handle_message()`: 消息处理

### 3.2 ReAct循环

ReAct (Reasoning + Acting) 是Agent的核心推理范式：

```
┌─────────────────────────────────────────┐
│            Think (思考)                  │
│  LLM分析当前状态，决定下一步行动          │
└─────────────────────────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────┐
│            Act (行动)                    │
│  调用工具执行操作                         │
└─────────────────────────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────┐
│          Observe (观察)                 │
│  获取工具执行结果                         │
└─────────────────────────────────────────┘
                   │
                   └──────────► (循环直到完成)
```

**终止条件：**
1. 任务完成（LLM判断无需继续）
2. 超过最大步数 (`max_steps`)
3. 工具调用失败重试超过限制

### 3.3 工具注册机制

使用装饰器模式注册工具：

```python
@tool(name="search", description="搜索网络")
def search(self, query: str) -> str:
    # 工具实现
    pass
```

**装饰器自动完成：**
- 从函数签名提取参数定义
- 生成OpenAI工具格式
- 绑定到Agent实例

---

## 4. A2A通信协议

### 4.1 协议设计

参考蚂蚁通义Agent简历协议，设计如下消息格式：

```python
@dataclass
class Message:
    msg_id: str           # 消息唯一ID
    sender: str           # 发送者
    receiver: str         # 接收者 (None=广播)
    msg_type: MessageType # 消息类型
    content: Any          # 消息内容
    timestamp: float      # 时间戳
    correlation_id: str   # 关联ID (请求-响应匹配)
    metadata: Dict       # 元数据
```

### 4.2 消息类型

| 消息类型 | 说明 | 典型场景 |
|----------|------|----------|
| TASK_ASSIGN | 任务分配 | Planner→DomainAgent |
| TASK_RESULT | 任务结果 | DomainAgent→Planner |
| QUERY | 查询请求 | Agent间查询 |
| RESPONSE | 响应 | 响应QUERY |
| ERROR | 错误 | 异常情况 |
| HEARTBEAT | 心跳 | 状态检测 |

### 4.3 路由机制

```
User Request
     │
     ▼
┌──────────────┐
│   Planner    │◄── A2A消息中枢
└──────────────┘
     │
     ├──► SearchAgent ──► TASK_RESULT ──┐
     │                                   │
     ├──► ReaderAgent ──► TASK_RESULT ──┼──► Result Aggregation
     │                                   │
     └──► WriterAgent ──► TASK_RESULT ──┘
```

**路由规则：**
1. Planner作为消息中枢
2. 子Agent只与Planner通信
3. 支持直接调用和消息队列两种模式

### 4.4 请求-响应模式

```python
# 发送查询
message, correlation_id = planner.protocol.create_query(
    receiver="search_agent",
    query="查找RAG相关论文"
)

# 处理请求
response = search_agent.handle_message(message)

# Planner解析响应
planner.protocol.resolve_response(correlation_id, response)
```

---

## 5. Agent实现

### 5.1 PlannerAgent

**职责：**
- 任务拆解 (Task Splitting)
- 任务路由 (Task Routing)
- 结果聚合 (Result Aggregation)

**任务拆解Prompt：**
```
分析以下任务，将其拆解为可执行的子任务。
任务: {user_input}

任务类型：
- search: 需要搜索信息
- read: 需要阅读网页内容
- code: 需要编写或执行代码
- write: 需要撰写内容
```

### 5.2 垂域Agent

| Agent | 工具 | 专长 |
|-------|------|------|
| SearchAgent | search, search_with_filter | 网络搜索 |
| ReaderAgent | read_page, batch_read | 网页解析 |
| CoderAgent | run_code, analyze_data | 代码执行 |
| WriterAgent | write_report, save_report | 报告撰写 |

### 5.3 Agent协作模式

**串行执行：**
```
Task1 → Task2 → Task3 → Result
```
适用于有依赖关系的任务链

**并行执行：**
```
Task1 ─┐
Task2 ─┼─► Aggregation → Result
Task3 ─┘
```
适用于相互独立的任务

---

## 6. 工具层设计

### 6.1 工具接口

```python
@dataclass
class Tool:
    name: str              # 工具名称
    description: str       # 工具描述
    parameters: Dict        # 参数定义 (JSON Schema)
    func: Callable         # 执行函数
```

### 6.2 内置工具

| 工具 | 功能 | 安全性 |
|------|------|--------|
| SearchTool | 网络搜索 | ✓ 安全 |
| WebReaderTool | 网页读取 | ✓ 安全 |
| CodeExecTool | Python执行 | ⚠️ 沙箱 |
| FileIOTool | 文件读写 | ⚠️ 受限 |

### 6.3 安全性设计

**CodeExecTool沙箱：**
- 禁用危险函数: `eval`, `exec`, `__import__`
- 禁用系统模块: `os`, `sys`, `subprocess`
- 执行超时: 10秒
- 输出截断: 10KB
- 内存限制: 128MB

**FileIOTool限制：**
- 限定工作目录
- 白名单扩展名
- 禁止路径穿越

---

## 7. 设计原则总结

在从零搭建Multi-Agent系统的过程中，我总结出以下核心设计原则：

1. **分层解耦**：Planner/Agent/Tools/Protocol各层职责清晰，可独立测试和替换
2. **协议驱动**：Agent间通信通过标准化A2A协议，避免硬编码依赖，新增Agent只需遵循协议即可接入
3. **工具抽象**：统一的工具接口（name/description/run），新增工具无需修改Agent代码
4. **上下文感知**：分层记忆管理（短期+工作记忆），在有限上下文窗口内保留关键信息
5. **容错优先**：每个环节都有重试和降级机制，单点失败不阻断整体流程

---

## 8. 扩展与演进

### 8.1 短期扩展

- [ ] 支持更多搜索API (SerpAPI, Google)
- [ ] 增加数据分析Agent
- [ ] 支持流式输出
- [ ] 添加Web界面

### 8.2 中期演进

- [ ] 多Planner协同
- [ ] 任务优先级调度
- [ ] 跨会话记忆
- [ ] Agent能力评估

### 8.3 长期规划

- [ ] 分布式部署
- [ ] 多模态Agent
- [ ] 自主学习能力
- [ ] 企业级工作流

---

## 附录

### A. 配置说明

```yaml
# config.yaml
llm:
  base_url: "https://api.openai.com/v1"
  api_key: "your-api-key"
  model: "gpt-4"

agent:
  max_steps: 10
  retry_times: 3
```

### B. API调用示例

```python
from src.main import MultiAgentResearchSystem

system = MultiAgentResearchSystem()
report = system.research("RAG技术最新进展")
print(report)
```

### C. 扩展新Agent

```python
class NewAgent(BaseAgent):
    def __init__(self, llm_config):
        config = AgentConfig(
            name="new_agent",
            role="新角色",
            goal="新目标"
        )
        super().__init__(config, llm_config)
    
    def _register_agent_tools(self):
        @tool(name="new_tool", description="新工具")
        def new_tool(self, param: str) -> str:
            return f"处理: {param}"
        self.register_tool(new_tool._tool_def)

# 注册到Planner
planner.register_sub_agent(NewAgent(llm_config))
```

---

*文档版本: v0.1.0*
*最后更新: 2024年*
