# 架构设计：Self-Evolving Multi-Agent Research Harness

> 本文档描述系统的分层、数据流、关键机制、失败处理和设计取舍。与 `README.md` 的“怎么用”互补，本文档回答“为什么这么设计”。

---

## 1. 目标与非目标

### 目标

1. 用 **Planner + Worker + Writer** 完成一个可评测的调研任务；
2. Agent 之间通过 **严格 JSON 的 A2A + 消息队列** 解耦，而不是直接函数调用；
3. 用确定性代码兜住 LLM 的不确定性：ReAct 三层闸、工具权限、引用校验、预算；
4. 用 **多级记忆 + FAISS** 处理上下文限制；
5. 用 **WorkflowGraph / Loop Graph** 表达复杂任务编排与审查回环；
6. 用 **checkpoint + resume** 做状态持久化与崩溃恢复；
7. 用 **评测 → 诊断 → 提案 → A/B → 晋级/回滚** 做自进化；
8. 同一套代码支持 **离线演示** 与 **真实 DeepSeek/OpenAI、Tavily/GitHub/arXiv、Playwright**。

### 非目标

- 不是生产级分布式 Agent 平台（没有跨机队列、鉴权中心、K8s 部署）；
- 不是模型训练/微调项目；
- 不追求“全自动无人值守”；关键决策保留可审计、可回滚；
- 不把 `code_exec` 宣传成强安全沙箱。

---

## 2. 运行模式

| 模式 | LLM | 搜索 | Embedding | 用途 |
|---|---|---|---|---|
| `real` | DeepSeek / OpenAI（OpenAI 兼容 `AsyncOpenAI`） | Tavily / GitHub / arXiv / DuckDuckGo | OpenAI embedding 或 local | 真实调研 |
| `offline` | `MockLLM`（确定性） | fixture 语料 | `LocalHashEmbedding` | 演示 / 测试 |
| `auto` | 有 Key → real，否则 offline | 同上 | 同上 | 默认 |

离线模式**没有**另写一条产品逻辑：Agent、工具注册、A2A、ReAct、记忆、图引擎、评测全部复用；只是把外部 API 替换成确定性实现。

---

## 3. 分层

```
┌──────────────────────────────────────────────────────────────┐
│ CLI / run_demo.py                                            │
├──────────────────────────────────────────────────────────────┤
│ HarnessRuntime                                               │
│  run_id · EventBus · MetricsCollector · Checkpointer        │
│  RuntimeMonitor · LLM · Evaluator                           │
├──────────────────────────────────────────────────────────────┤
│ Orchestration                                                │
│  Planner（研究）  WorkflowGraph（软件链/Loop）  Evolution    │
├──────────────────────────────────────────────────────────────┤
│ Agents                                                       │
│  Searcher / Reader / Writer / Solo                           │
│  Architect / Coder / Reviewer / Tuner                        │
├──────────────────────────────────────────────────────────────┤
│ Collaboration                                                │
│  A2A Protocol（schema/idempotency/heartbeat）               │
│  MessageBus（mailbox/request-reply/duplicate handling）      │
├──────────────────────────────────────────────────────────────┤
│ Capabilities                                                 │
│  LayeredMemory（short/semantic/FAISS）                       │
│  ToolRegistry（schema/permission/rate limit/audit）          │
│  Search/GitHub/arXiv/Read/Browser/HTTP/SQLite/CodeExec       │
├──────────────────────────────────────────────────────────────┤
│ Providers                                                    │
│  OpenAI / MockLLM · OpenAI embedding / local hash · SQLite   │
└──────────────────────────────────────────────────────────────┘
```

---

## 4. 核心组件

### 4.1 HarnessRuntime

`src/runtime/harness.py` 是单次运行的组合根：

- 生成 `run_id`；
- 创建 run-scoped `EventBus` 和 `MetricsCollector`；
- 创建 `Checkpointer`（`output/checkpoints/harness.db`）；
- 选择 LLM（`build_llm`），离线时安装 Mock handlers；
- 暴露 `research()`、`software()`、`software_langgraph()`、`evaluate()`、`health()`；
- 保存 `research_<run_id>.json`、报告 Markdown、trace JSONL、审计 JSONL。

**为什么 run-scoped？** 评测、成本、trace、A/B 对比都需要隔离；复用同一个 metrics 会污染数字。

### 4.2 Planner

`src/core/planner.py`：

1. `plan()`：LLM 拆 3-5 个子问题；输出必须是 JSON；解析失败或 schema 不合法 → 确定性 heuristic 拆解（概念 / 技术路线 / 工程挑战）。
2. `_research_single()`：一个 `SoloResearchAgent` 完成检索 + 写作（基线）。
3. `_research_direct()`：Planner 直接调用 worker 的 `run_react()`（第二代，强耦合）。
4. `_research_mq()`：通过 `MessageBus.send_task()` 投递 `task_dispatch`，等待 `task_result`；超时/失败重试；心跳失联则换 worker。
5. `_compose()`：按 task_id 去重，保留 confidence 更高的结果；来源 canonicalize 成 `S1..Sn`；Writer 汇总；引用校验失败时触发一次 repair。

### 4.3 A2A 协议

`src/core/protocol.py`：

```python
class MessageType(str, Enum):
    TASK_DISPATCH = "task_dispatch"
    TASK_RESULT = "task_result"
    ERROR = "error"
    HEARTBEAT = "heartbeat"
```

必填字段：`message_id / msg_type / sender / receiver / payload / timestamp`；可选：`correlation_id / reply_to / priority / ttl`。

- `from_dict()` 拒绝缺字段、未知字段、非法类型；
- `to_json()` 在发送前校验；
- `publish()` 在接收侧再次 `from_json()`，模拟跨进程边界；
- `IdempotencyStore`：
  - `begin(message_id)` → `new / inflight / done`；
  - `done` 返回缓存结果，`inflight` 等待原执行完成；
  - 结果持久化到 SQLite（`output/idempotency.db`），进程重启后仍可去重；
- `HeartbeatMonitor`：`register/touch/check`，超时 Agent 标记 dead。

### 4.4 MessageBus

`src/core/bus.py`：

- 每 Agent 一个 `asyncio.Queue` mailbox + consumer task；
- `publish()`：JSON 序列化 → 严格解析 → 心跳直接更新 monitor → 回复匹配 pending future → 否则投递 mailbox；
- `request()`：创建 correlation future，发布后 await；
- `send_task()`：`task_dispatch` 的便捷封装，支持显式 `message_id`（用于幂等演示）；
- consumer 对 `task_dispatch` 先查幂等账本；
- Agent 抛异常 → `ERROR` 消息（`retryable: true`）+ 幂等账本标记 failed；
- `heartbeat=False` 的 Agent 不启动心跳循环，monitor 会在超时后标记 dead。

### 4.5 BaseAgent / ReAct

`src/core/agent.py`：

```text
recall(task) → memory.append(system recall note)
→ memory.append(user task)
→ loop:
    compact()                       # 三级记忆压缩
    check token budget
    llm.chat(messages, tools)
    if final: return
    append assistant(tool_calls)
    for call:
        repeat guard
        registry.execute()          # schema/permission/rate limit/audit
        append tool(observation)
    if hard loop or budget: force_final()
```

- `repeat_limit`：同一 `(tool, canonical_args)` 超过阈值 → 注入 `[LOOP DETECTED]`，跳过执行；
- 硬循环（超过 `repeat_limit + 1`）→ `_force_final()`；
- token 预算耗尽 → `_force_final()`，禁用 tools；
- 最大步数 → `_force_final()`；
- `_collect_sources()` 只收集**实际 read 的页面**，不把搜索 snippet 当来源，避免引用虚高。

### 4.6 多级记忆

`src/core/memory.py`：

```
short_term: list[message]          # 最近原文
semantic:   list[summary]          # 中间摘要
long_term:  FAISS IndexFlatIP     # 旧原文向量 + records[id]
```

`compact()`：

1. 按 token 计算是否需要压缩；
2. 将消息按 `assistant(tool_calls)+tool` 分组，避免拆坏调用协议；
3. 保留最近组（约 `short_term_tokens * 0.55`）；
4. 对更老的组调用 `LLMSummarizer`（或 extractive fallback）；
5. 摘要进 `semantic`，原文进 `long_term`；
6. `semantic` 超预算时，把最老摘要合并并向量化；
7. 发 `memory_compacted` 事件，记录 before/after tokens。

`get_messages()` 再做一次硬预算裁剪：先丢最老摘要，再丢最老消息组，保证不超过 `context_tokens`。

### 4.7 ToolRegistry

`src/core/tools.py`：

- `build_schema(func)` 用 `typing.get_type_hints` 解析 `from __future__ import annotations` 的字符串注解；
- `validate_arguments`：必填、类型、enum、未知字段；
- `allowed(agent, tool)`：权限矩阵；`searcher_N` 继承 `searcher`；危险工具必须显式授权；
- `RateLimiter`：每工具每 Agent 的滑动窗口；
- `CircuitBreaker`：连续失败 3 次 → 打开 15 秒；
- retry / fallback tool；
- `AuditLog`：JSONL 记录 agent/tool/args/ok/denied/invalid/error/latency；
- 失败结果转成 observation 回填模型。

检索工具通过统一的 `SearchCache` 复用缓存：`search`（Tavily/DDG，支持 `include_domains`）、`github_search`（GitHub Search API）、`arxiv_search`（arXiv Atom API）。GitHub 未登录时约 10 次/分钟，设置 `GITHUB_TOKEN` 可提高限额。

### 4.8 WorkflowGraph

`src/runtime/graph.py`：

- `GraphNode(name, fn, retries, timeout, max_visits)`；
- `GraphEdge(source, target, condition, label)`；
- 执行：每个节点前保存 checkpoint（`next_node=current`），成功后保存 `next_node=next`；
- 条件边按声明顺序求值；
- `max_visits` 限制环；
- 失败：保存 `status=failed, next_node=current`，抛出异常；
- `resume=True`：读取最新 checkpoint 的 state 和 next_node，从失败节点继续；
- `mermaid()`：输出图结构，便于文档/演示。

### 4.9 自进化

`src/core/evolution.py`：

- `Playbook`：版本化策略（workers / plan_angles / max_steps / repeat_limit / search_max_results / require_citation / lessons / changelog / parent）；
- `diagnose(reports)`：根据 coverage / citation / tool_efficiency / max_steps / loops / latency / success 生成动作；
- `propose(current, actions)`：生成候选版本，追加 lessons；
- `decide(current, candidate)`：`0.55*success + 0.45*quality` 提升 ≥0.02，成本增幅 ≤ 阈值，成功率不下降 → promote；
- `PlaybookStore`：`current + history` 持久化；
- `apply_playbook(settings, playbook)`：深拷贝 settings 并应用策略。

**为什么只改策略不改代码？** 可审计、可回滚、可 A/B；避免“模型改写自己的安全边界”。

### 4.10 评测

`src/evaluation/`：

- `HeuristicJudge`：四维（coverage / relevance / citation / structure），覆盖度只统计**证据正文**，剔除标题、问题标签和参考列表；
- `LLMJudge`：可用真实 LLM，失败回退 heuristic；
- `Evaluator`：五件套
  1. 完成度（报告长度 + 章节）；
  2. 质量（四维加权）；
  3. 工具有效率（失败/拒绝/非法调用占比）；
  4. 效率（tokens / cost / wall time / LLM calls / tool calls）；
  5. 稳定性（loop / max_steps / retry / denied / invalid / budget / dead / citation error）。

### 4.11 难度路由与多 Provider（DeepSeek / Zhipu / OpenAI）

`src/runtime/model_router.py` + `src/runtime/llm.py`：

- `ModelRouter` 用确定性特征给任务打分：长度、复杂词（设计/架构/权衡/证明/编排/幂等/一致性/崩溃恢复…）、简单词（是什么/定义/列出…）、问句数量、技术信号；映射到 easy / medium / hard。
- `LLMSettings.tiers` 为每个 tier 配置独立的 `provider / base_url / api_key / model / tool_model`。
- `RoutingLLM` 按 `tier` 选择底层 `OpenAILLM` 客户端。默认配置：easy/medium → `deepseek-flash`；hard/高级调研 → `deepseek-v4-pro`（工具调用也用 pro）。
- 可选 `config.siliconflow.yaml`：easy/medium → `deepseek-ai/DeepSeek-V4.1-Flash`，hard → `deepseek-ai/DeepSeek-V4-Pro`，embedding → `BAAI/bge-m3`。当前 SiliconFlow 账户返回 402 余额不足，充值后可用 `--config` 切换。
- `tier_active()` 做跨 Provider 的 Key 隔离：如果未来把某个 tier 改成智谱/OpenAI，缺少对应 Key 时该 tier 自动回退到默认 provider 的模型，不会静默复用别的 provider 的 Key，也不会 401。
- 工具型 Agent（Searcher/Reader/…）走 `tool_model`；不同 Provider/model 对 function calling 的支持不同，用 `tool_model` 显式指定。当前账号实测 DeepSeek 两个模型都支持 function calling。
- Planner/Writer 走 plan/write 模型（无工具），可以使用更强的推理模型。
- Embedding：默认 `local`（零 Key，演示级）；免费可选 Jina `jina-embeddings-v3`（10M 一次性）或 SiliconFlow BGE-M3（需实名）；有智谱 Key 时可用 `embedding-3`（1024 维，¥0.5/M tokens）。
- `python -m src.main --check-env` 打印 `.env` 路径和 Key 配置状态；`--check-llm` 对 default/easy/medium/hard 各发一个极小请求。

---

## 5. 关键时序

### 5.1 研究（MQ）

```text
User
 │ research(topic)
 ▼
HarnessRuntime → Planner.plan()
 │
 ▼
Planner ──task_dispatch(msg_id)──► MessageBus ──mailbox──► Searcher_1
 │                                                    Searcher_2
 │                                                    Searcher_3
 │                                                        │
 │                       task_result(correlation_id) ◄────┘
 ▼
IdempotencyStore（重复投递直接返回缓存）
 │
 ▼
Planner._compose() → canonical sources → Writer.compose()
 │
 ▼
citation_check → (invalid refs ? Writer repair : done)
 │
 ▼
Evaluator → report + trace + audit + checkpoint
```

### 5.2 软件链（Loop Graph）

```text
architect ──► coder ──► review ──pass──► tuner ──► END
                 ▲          │
                 └──issues──┘
                 max_loop_iterations 用尽 → tuner（degrade，保留失败原因）
```

节点产物落在 `output/.../workspace/`：

- `design.md`
- `solution.py`
- `solution_optimized.py`

Reviewer 不是“看代码猜”，而是实际 `code_exec` 跑边界测试（非 list 输入、非法 threshold、缺 cpu 字段）；测试不过就要求 coder 重写。

### 5.3 崩溃恢复

```text
run a  → checkpoint(a, next=b) → run b 失败
       → checkpoint(b, next=b, failed)
进程被杀/重启
       → resume(run_id) → 从 next=b 的 state 继续
```

SQLite 表：

- `runs(run_id, kind, status, state_json, result_json, ...)`
- `checkpoints(id, run_id, node, next_node, status, state_json, ...)`

同时写人类可读的 `<run_id>.<node>.json` 快照。

---

## 6. 失败处理矩阵

| 失败 | 检测 | 处理 |
|---|---|---|
| LLM 返回非法 JSON（plan） | `json.loads` 失败 | heuristic 拆解 |
| 工具参数非法 | schema 校验 | observation 回填，模型换策略 |
| 工具无权限 | 权限矩阵 | `tool_denied` + 审计 |
| 工具瞬时失败 | 异常/超时 | retry → fallback → circuit open |
| Agent 失联 | heartbeat timeout | dead 标记；Planner 重派/降级 |
| Worker 任务失败 | ERROR / timeout | 重试到另一 worker（max_retries） |
| ReAct 死循环 | 重复模式 | 注入警告 → 强制收敛 |
| 上下文超限 | token 预算 | 三级压缩 → 硬裁剪 |
| 预算耗尽 | TokenBudget/CostBudget | 强制收敛/停止 |
| 引用无效 | `[S#]` 校验 | Writer repair 一次；仍失败则记录 |
| 节点失败 | graph 异常 | checkpoint 保存，`resume` 重试 |
| 审查不通过 | Reviewer JSON verdict | 回环 coder；超限降级 tuner |
| 自进化变差 | A/B 决策 | reject，保留 current |

---

## 7. 安全边界

1. **权限**：每个 Agent 只暴露允许的工具；危险工具必须显式授权。
2. **参数**：JSON Schema 校验，未知字段拒绝。
3. **SQL**：只读 URI + SQLite authorizer 拒绝非 SELECT/READ；表白名单；多语句拒绝。
4. **文件**：workspace 根目录 + `resolve()` 防路径穿越；扩展名白名单；Python 文件写入前做 AST 校验。
5. **代码执行**：
   - AST 白名单（禁止 import os/sys/subprocess、dunder、eval/exec/open/getattr…）；
   - 子进程 `python -I`；
   - 受限 `__builtins__` + 白名单 `__import__`；
   - 超时、输出截断、临时目录；
   - 明确声明：不是强安全沙箱。
6. **网络**：
   - 读页面拒绝 localhost/私网地址（基础 SSRF 防护）；
   - `http_request` host allowlist；
   - 浏览器工具在 Playwright 缺失时返回可操作的错误，不静默降级。
7. **审计**：所有工具调用写 JSONL；A2A 消息和节点事件写 trace。

---

## 8. 与 LangGraph / DeepAgents 的映射

自研 `WorkflowGraph` 是主引擎，原因是：

- 需要 SQLite 持久化 checkpoint（服务重启可恢复）；
- 需要显式 `max_visits` 控制环；
- 需要把“节点/边/条件/状态”讲清楚，而不是藏在框架 API 后面；
- 依赖少，离线可跑。

同时提供 `src/runtime/langgraph_backend.py` 作为对照：

- `StateGraph(SoftwareState)`；
- `add_conditional_edges("review", route_review, {...})`；
- `MemorySaver` checkpointer；
- `ainvoke(..., config={"configurable": {"thread_id": run_id}})`。

DeepAgents 类“supervisor + sub-agents”模式在本项目中由 `Planner` 承担：Planner 是 supervisor，Searcher/Writer/Architect/Coder/Reviewer/Tuner 是 sub-agents；区别是我们把消息协议、幂等、心跳和 checkpoint 显式实现，而不是依赖框架默认行为。

---

## 9. 取舍记录

| 决策 | 选择 | 理由 | 代价 |
|---|---|---|---|
| 编排 | 自研图引擎 + 可选 LangGraph | 可控、可持久化、可讲清 | 需要自己维护边/环/恢复 |
| 通信 | A2A JSON + asyncio 队列 | 跨进程语义、幂等、心跳 | 单机队列不是分布式 MQ |
| 幂等 | message_id + SQLite | 重试不重复扣费 | 需要持久化状态 |
| 记忆 | 三级 + FAISS | 保真度/成本分层 | 摘要是有损的 |
| 工具 | 装饰器 + schema + 权限 | LLM 只做判断，代码管确定性 | 新工具要写 schema |
| 代码执行 | AST + 子进程 | 比 in-process 安全 | 不是容器级隔离 |
| 自进化 | Playbook + A/B | 可审计、可回滚 | 需要评测套件 |
| 离线 | Mock + fixture | 无 Key 可演示/测试 | 数字不代表真实模型 |
