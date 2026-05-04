# Multi-Agent Researcher

> 一个从零搭建的Multi-Agent技术调研系统

## 🎯 项目简介

Multi-Agent Researcher 是一个智能技术调研助手，基于Multi-Agent架构设计。用户输入技术主题后，系统自动进行任务拆解、多Agent协作调研，最终输出专业级技术分析报告。

**核心特性：**
- 🔄 自动任务拆解与并行执行
- 📡 A2A协议实现Agent间通信
- 🧠 ReAct推理框架
- 🔧 丰富的工具生态

## 🏗️ 架构图

```
┌─────────────────────────────────────────────────────────────────┐
│                        User Input                               │
│                    (技术主题输入)                                 │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                     Planner Agent                               │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐             │
│  │ Task Split  │→ │ Task Route  │→ │ Result Agg  │             │
│  └─────────────┘  └─────────────┘  └─────────────┘             │
│         │              │               │                        │
│         └──────────────┴───────────────┘                       │
│                        │                                        │
│              A2A Protocol (消息路由)                            │
└─────────────────────────────────────────────────────────────────┘
                              │
        ┌─────────────────────┼─────────────────────┐
        ▼                     ▼                     ▼
┌───────────────┐    ┌───────────────┐    ┌───────────────┐
│ Search Agent  │    │ Reader Agent  │    │  Writer Agent │
│  (搜索调研)   │    │  (网页阅读)   │    │  (报告撰写)   │
└───────────────┘    └───────────────┘    └───────────────┘
        │                     │                     │
        └─────────────────────┼─────────────────────┘
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                        Tools Layer                              │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐        │
│  │ Search   │  │ WebRead  │  │ CodeExec │  │ FileIO   │        │
│  └──────────┘  └──────────┘  └──────────┘  └──────────┘        │
└─────────────────────────────────────────────────────────────────┘
```

## 🚀 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 配置API

编辑 `config.yaml`，填入你的LLM API配置：

```yaml
llm:
  base_url: "https://api.openai.com/v1"
  api_key: "your-api-key"
  model: "gpt-4"
```

### 3. 运行示例

```bash
python examples/demo.py
```

或直接使用命令行：

```bash
python src/main.py "分析RAG技术最新进展"
```

## 📁 项目结构

```
multi-agent-researcher/
├── README.md                    # 项目介绍
├── requirements.txt             # 依赖清单
├── config.yaml                  # 配置文件
├── src/
│   ├── main.py                  # 命令行入口
│   ├── core/
│   │   ├── agent.py             # BaseAgent基类
│   │   ├── planner.py           # PlannerAgent
│   │   ├── protocol.py          # A2A协议
│   │   └── memory.py            # 上下文管理
│   ├── agents/
│   │   ├── search_agent.py      # 搜索Agent
│   │   ├── reader_agent.py      # 阅读Agent
│   │   ├── coder_agent.py       # 代码Agent
│   │   └── writer_agent.py      # 写作Agent
│   ├── tools/
│   │   ├── search_tool.py       # 搜索工具
│   │   ├── web_reader_tool.py   # 网页读取
│   │   ├── code_exec_tool.py    # 代码执行
│   │   └── file_io_tool.py      # 文件读写
│   └── utils/
│       └── logger.py            # 日志工具
├── examples/
│   └── demo.py                  # 示例脚本
└── docs/
    └── architecture.md          # 架构文档
```

## 💡 核心设计决策

### 1. A2A协议设计
- 采用JSON消息格式，包含sender、receiver、msg_type、content、timestamp
- Planner作为消息中枢，负责路由和协调
- 支持TASK_ASSIGN、TASK_RESULT、QUERY、ERROR四种消息类型

### 2. ReAct循环
```
Think (推理) → Act (执行工具) → Observe (观察结果) → Think...
```
- 最大步数限制防止无限循环
- 失败重试机制提高鲁棒性

### 3. 上下文管理
- 短期记忆：当前对话历史
- 工作记忆：任务状态和中间结果
- 智能截断：token超限时保留关键信息

### 4. 工具注册机制
- 装饰器方式注册工具
- 统一接口：name、description、run(params)
- 支持动态扩展

## 🔮 扩展方向

- [ ] 支持更多垂域Agent（数据分析Agent、图像处理Agent）
- [ ] 集成更多搜索API（Tavily、SerpAPI）
- [ ] 支持流式输出
- [ ] 增加Agent能力评估机制
- [ ] Web界面集成

## 📄 License

MIT License
