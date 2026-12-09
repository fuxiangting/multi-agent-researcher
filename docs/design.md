# 完整设计文档：算法、调用时机与设计思路

> 读者：要维护/面试讲解/二次开发这个项目的人。
>
> 本文档回答三件事：**每个算法怎么工作**、**在什么时候被调用**、**为什么这样设计**。
> 函数级签名与 docstring 见自动生成的 [function_reference.md](function_reference.md)。

---

## 目录

1. [项目目标与总览](#1-项目目标与总览)
2. [模块职责](#2-模块职责)
3. [一次请求的完整生命周期](#3-一次请求的完整生命周期)
4. [算法详解](#4-算法详解)
   - 4.1 [任务拆解](#41-任务拆解llm-json--启发式回退)
   - 4.2 [难度路由与多 Provider](#42-难度路由与多-provider)
   - 4.3 [ReAct 与三层闸](#43-react-与三层闸)
   - 4.4 [A2A 协议](#44-a2a-协议)
   - 4.5 [消息队列](#45-消息队列)
   - 4.6 [多级记忆](#46-多级记忆)
   - 4.7 [Embedding 与 BGE 的调用时机](#47-embedding-与-bge-的调用时机)
   - 4.8 [工具治理](#48-工具治理)
   - 4.9 [Workflow / Loop Graph](#49-workflow--loop-graph)
   - 4.10 [软件协作链](#410-软件协作链)
   - 4.11 [自进化](#411-自进化)
   - 4.12 [评测](#412-评测)
   - 4.13 [检索源](#413-检索源)
   - 4.14 [代码执行沙箱](#414-代码执行沙箱)
   - 4.15 [SQLite 只读](#415-sqlite-只读)
   - 4.16 [浏览器自动化](#416-浏览器自动化)
   - 4.17 [并发、成本与延迟](#417-并发成本与延迟)
   - 4.18 [安全模型](#418-安全模型)
5. [状态、Checkpoint 与可观测性](#5-状态checkpoint-与可观测性)
6. [配置参考](#6-配置参考)
7. [设计取舍与诚实边界](#7-设计取舍与诚实边界)
8. [常见问题](#8-常见问题)

---

## 1. 项目目标与总览

系统目标不是“让一个模型回答一个问题”，而是把 LLM 能力组织成**可靠、可评测、可恢复、可进化**的调研系统：

```text
用户主题
  → Planner 拆子问题
  → 多个 Searcher 并行检索（Agentic Search）
  → Planner 合并证据
  → Writer 生成带 [S#] 引用的报告
  → Evaluator 五件套评分
  → 失败/低分 → 诊断 → 自进化 Playbook → 再评测
```

四条主线：

1. **规划与执行分离**：Planner 决定“做什么”，Worker 决定“怎么查”，Writer 决定“怎么组织”。
2. **确定性代码兜底**：步数、重复模式、token 预算、权限、schema、SQL、沙箱、checkpoint 都由代码控制，不依赖模型自觉。
3. **多级记忆**：短期原文、语义摘要、FAISS 长期向量，解决上下文限制。
4. **闭环进化**：评测 → 诊断 → 提案 → A/B → 晋级/回滚，只改策略、不改代码。

---

## 2. 模块职责

| 模块 | 核心类/函数 | 职责 |
|---|---|---|
| `src/config.py` | `Settings`、`LLMSettings`、`TierSettings` | 配置、模式、Provider/tier、权限矩阵、`.env` 加载 |
| `src/core/agent.py` | `BaseAgent`、`AgentRunResult` | ReAct 循环、三层闸、工具调用、来源收集、置信度估计 |
| `src/core/planner.py` | `PlannerAgent`、`SubQuestion`、`Plan` | 任务拆解、难度路由、MQ/直接/单 Agent 三种架构、结果合并 |
| `src/core/protocol.py` | `A2AMessage`、`IdempotencyStore`、`HeartbeatMonitor` | 严格 JSON schema、幂等账本、心跳失联 |
| `src/core/bus.py` | `MessageBus`、`Endpoint` | mailbox、consumer、request/reply、重复消息处理 |
| `src/core/memory.py` | `LayeredMemory`、`LongTermMemory`、`OpenAIEmbedding`、`LocalHashEmbedding` | 三级记忆、压缩、FAISS、embedding |
| `src/core/tools.py` | `ToolRegistry`、`ToolSpec`、`RateLimiter` | schema 校验、权限、限流、熔断、重试、审计 |
| `src/core/evolution.py` | `Playbook`、`SelfEvolutionEngine` | 自进化策略、诊断、A/B、晋级/回滚 |
| `src/runtime/llm.py` | `OpenAILLM`、`MockLLM`、`RoutingLLM` | Provider 客户端、按 tier 路由、离线 mock |
| `src/runtime/model_router.py` | `ModelRouter` | 难度打分、tier/model 选择 |
| `src/runtime/graph.py` | `WorkflowGraph`、`GraphNode`、`GraphEdge` | 工作流/环图、条件边、max_visits |
| `src/runtime/checkpoint.py` | `Checkpointer` | SQLite + JSON checkpoint |
| `src/runtime/harness.py` | `HarnessRuntime` | 单次运行的组合根、研究/软件链、评测 |
| `src/runtime/langgraph_backend.py` | — | 可选 LangGraph 对照实现 |
| `src/runtime/events.py` | `EventBus`、`MetricsCollector` | 事件、trace、指标 |
| `src/evaluation/` | `Evaluator`、`HeuristicJudge`、`LLMJudge` | 五件套评测、四维质量分 |
| `src/agents/` | Searcher/Reader/Writer/Solo/Architect/Coder/Reviewer/Tuner | 具体角色 |
| `src/tools/` | search/github/arxiv/web_reader/browser/code_exec/sqlite/http/file/verify | 真实工具 |
| `src/demo/` | fixtures/mocks/scenarios | 离线语料、确定性 mock、10 个演示场景 |

---

## 3. 一次请求的完整生命周期

### 3.1 研究链路（MQ 架构）

```text
HarnessRuntime.research(topic)
  └─ PlannerAgent.research(topic)
       ├─ plan(topic)                         # 4.1 任务拆解
       │    ├─ LLM 输出 JSON 子问题
       │    ├─ 解析失败 → heuristic_plan
       │    └─ _annotate_routes               # 4.2 难度路由
       ├─ _research_mq(subquestions)
       │    ├─ MessageBus.start()
       │    ├─ register(searcher_1..N, writer)
       │    ├─ send_task(...) × N             # 4.4/4.5 A2A + MQ
       │    │    └─ SearcherAgent.run_react   # 4.3 ReAct
       │    │         ├─ memory.recall         # 4.7 可能调用 BGE
       │    │         ├─ llm.chat + tools
       │    │         └─ memory.compact        # 4.6 可能调用 BGE
       │    └─ gather(results)
       ├─ _compose(results)
       │    ├─ dedupe by task_id
       │    ├─ canonical sources S1..Sn
       │    ├─ Writer.compose
       │    └─ citation_check → repair
       └─ Evaluator.evaluate                 # 4.12 五件套
```

### 3.2 软件协作链（Loop Graph）

```text
Architect.write design.md
  → Coder.write solution.py + code_exec 自测
  → Reviewer.read + code_exec 边界测试 + JSON verdict
       ├─ pass → Tuner.write solution_optimized.py + 复跑测试 → END
       └─ fail → Coder（带 review issues）→ Review …
                  最多 max_loop_iterations 轮，超限降级 Tuner
```

### 3.3 自进化闭环

```text
run suite (fixture topics)
  → evaluate each run (success/quality/coverage/citation/tool efficiency/loops/latency)
  → diagnose(actions)
  → propose(candidate Playbook)
  → run suite with candidate (A/B)
  → decide(promote / reject)
  → persist playbook.json {current, history}
```

---

## 4. 算法详解

### 4.1 任务拆解：LLM JSON + 启发式回退

**位置**：`PlannerAgent.plan()`、`_parse_plan()`、`_heuristic_plan()`。

**算法**：

1. 构造 Prompt：要求只输出 JSON：
   ```json
   {"strategy":"parallel","subquestions":[{"id":"q1","question":"..."}]}
   ```
2. 调 LLM（`kind="plan"`，通常走 hard tier）。
3. 解析：
   - 去掉 Markdown ```json 包裹；
   - `json.loads`；
   - 取 `subquestions` / `tasks`；
   - 每条必须有非空 `question`；
   - 最多 6 条；按 worker 数轮转分配 `searcher_i`。
4. 任何一步失败（异常、非 JSON、空列表）→ **heuristic fallback**：
   - q1：核心概念、最新进展与代表性工作；
   - q2：关键技术路线、架构与实现要点；
   - q3：工程挑战、失败模式与最佳实践。
5. `max_angles` 截断（自进化可控制规划角度数）。
6. `_annotate_routes` 给每条子问题打难度、tier、model（4.2）。

**设计思路**：规划是“最贵、最影响下游”的一步；LLM 规划质量高但可能输出非法 JSON，所以必须有确定性回退。回退不是降级到“不规划”，而是保证流程永远有 3 个可执行角度。

---

### 4.2 难度路由与多 Provider

**位置**：`src/runtime/model_router.py`、`src/config.py` 的 `LLMSettings`。

**打分公式**（`ModelRouter.classify`）：

```text
score = 0
if len(text) >= 140: score += 0.25
elif len(text) >= 70: score += 0.12

score += min(0.45, 0.10 * count(HARD_SIGNALS))
score -= min(0.22, 0.08 * count(EASY_SIGNALS))

if question_marks >= 2: score += 0.10
if contains digit/formula/code/dataset/experiment: score += 0.05

if kind == "plan":  score += 0.20
if kind == "write": score += 0.10
if kind == "summarize": score -= 0.20

score = clamp(score, 0, 1)
```

- `HARD_SIGNALS`：设计、架构、权衡、证明、对比、为什么、多跳、编排、一致性、幂等、崩溃恢复、评测、优化、推理、推导、实现、协议、系统、实验、消融、形式化、并发、分布式。
- `EASY_SIGNALS`：是什么、定义、介绍、列出、查询、简述、总结一下、有哪些。
- 阈值：`easy_threshold=0.30`，`hard_threshold=0.60`。
  - `score >= 0.60` → hard
  - `score <= 0.30` → easy
  - 否则 medium

**模型选择**：

```text
model_for_tier(tier, kind):
  cfg = tiers[tier]
  if cfg and tier_active(tier):
      if kind == "react" and cfg.tool_model: return cfg.tool_model
      if cfg.model: return cfg.model
  if kind == "react" and global tool_model: return tool_model
  return easy/medium/hard_model   # 默认 Provider 的兜底
```

**tier_active**（跨 Provider Key 隔离）：

```text
if cfg.provider != default_provider:
    return bool(cfg.api_key)          # 必须显式配置该 Provider 的 Key
else:
    return bool(cfg.api_key or default_api_key)
```

**RoutingLLM**：

- `clients[tier]` 是独立的 `OpenAILLM`（各自的 `base_url/api_key/model/prices`）。
- `chat(tier="hard")` → `clients["hard"]`，否则 default client。
- 因此 easy 可以接 DeepSeek、hard 可以接 SiliconFlow/Zhipu/OpenAI，互不影响。

**设计思路**：
- 难度是“每道子问题”的属性，不是全局属性；所以路由发生在 Planner 拆完题之后。
- 工具调用是硬约束：某些推理模型不支持 function calling，所以单独有 `tool_model`。
- 跨 Provider 的 tier 如果没有 Key，**不能**借用默认 Provider 的 Key（会 401/串账），必须显式 `tier_active`，并回退到默认 Provider 的 `*_model`。

---

### 4.3 ReAct 与三层闸

**位置**：`BaseAgent.run_react()`。

**循环**：

```text
recall(task)                          # 4.7，可能调用 BGE
memory.append(user, task)

for step in range(max_steps):
    memory.compact()                  # 4.6，超预算时压缩
    messages = memory.get_messages()  # 4.6，硬 token 预算裁剪
    response = llm.chat(messages, tools, tier, model)

    if no tool_calls:
        return response.content       # 正常收敛
    memory.append(assistant(tool_calls))

    for call in response.tool_calls:
        key = (call.name, canonical_json(call.arguments))
        repeat_counts[key] += 1
        if repeat_counts[key] > repeat_limit:
            loop_detected = True
            memory.append(tool, "[LOOP DETECTED] …")
            if repeat_counts[key] > repeat_limit + 1:
                hard_loop = True
            continue
        result = tool_registry.execute(agent, call)
        memory.append(tool, result.observation())

    if hard_loop:
        return force_final("hard loop")
else:
    max_steps_reached = True
    return force_final("max steps")

if token_budget exhausted:
    return force_final("token budget exhausted")
```

**三层闸**：

1. **最大步数**：`max_steps`（默认 8）。
2. **重复模式检测**：同一 `(tool, canonical JSON args)` 出现次数 > `repeat_limit`（默认 2）→ 跳过执行并注入警告；超过 `repeat_limit+1` → 强制收敛。
3. **token 预算**：每任务 `token_budget_per_task`；每次 LLM 调用后扣减，耗尽 → 禁用工具、强制收敛。

**强制收敛** `_force_final()`：

- 在上下文末尾追加 `[HARNESS] 收敛原因…不要再调用工具…`；
- `tools=None` 调一次 LLM；
- 返回内容作为最终答案，并在结果中记录 `loop_detected/max_steps_reached/budget_exceeded`。

**设计思路**：LLM 的“自觉”不可靠；步数、重复、预算都是确定性代码，能单测、能观测、能复现。

---

### 4.4 A2A 协议

**位置**：`src/core/protocol.py`。

**消息类型**（四种）：

| 类型 | 方向 | 作用 |
|---|---|---|
| `task_dispatch` | Supervisor → Worker | 任务下发 |
| `task_result` | Worker → Supervisor | 结果返回 |
| `error` | 双向 | 错误 + 可重试语义 |
| `heartbeat` | Worker → Supervisor | 失联检测 |

**严格 schema**：

必填：`message_id / msg_type / sender / receiver / payload / timestamp`。
可选：`correlation_id / reply_to / priority / ttl`。

- `from_dict` 拒绝：缺字段、未知字段、非法类型、未知 `msg_type`；
- `to_json` 发送前校验；
- `publish` 在接收侧再次 `from_json`，模拟跨进程边界。

**幂等账本 `IdempotencyStore`**：

```text
begin(message_id):
  if done:     return ("done", cached_result)
  if inflight: return ("inflight", None)   # 调用方 wait
  else:        mark inflight; return ("new", None)

complete(message_id, result):
  mark done; cache result; resolve future

wait(message_id, timeout):
  await inflight future
```

- 结果持久化到 SQLite（`output/idempotency.db`），进程重启后仍可去重；
- 重复 `task_dispatch` 不会重复执行，也不会重复扣 LLM 费用。

**心跳 `HeartbeatMonitor`**：

```text
register(agent): last_seen[agent] = now
touch(agent):    last_seen[agent] = now
check(now):
  for agent:
    if now - last_seen > timeout and not dead:
      dead.add(agent)
```

- `MessageBus` 的 heartbeat 不进入 mailbox，只刷新 liveness；
- `heartbeat=False` 的 Agent 不启动心跳循环，超时后被标记 dead；
- Planner 在分派前检查 `alive`，死了就换 worker 或降级。

**设计思路**：Agent 之间传的是**数据**，不是 Python 对象。严格 schema + 幂等 + 心跳，是把“多 Agent 协作”从 demo 变成可运维系统的三件套。

---

### 4.5 消息队列

**位置**：`src/core/bus.py`。

**结构**：

```text
MessageBus
  endpoints: name -> Endpoint(agent, mailbox, consumer task, heartbeat task)
  pending:   correlation_id -> Future
  idempotency: IdempotencyStore
  heartbeat: HeartbeatMonitor
```

**publish 路由**：

1. `to_json` → `from_json`（校验）；
2. heartbeat → `heartbeat.touch(sender)`，返回；
3. 若 `correlation_id` 在 pending 且消息类型是 `task_result/error` → resolve future；
4. `receiver == "*"` → 广播到所有其他 mailbox；
5. 否则投递到 `receiver.mailbox`。

**consumer**：

```text
while running:
  msg = await mailbox.get()
  if task_dispatch:
     status, cached = idempotency.begin(msg.message_id)
     if done:     publish cached task_result; continue
     if inflight: cached = await idempotency.wait(); publish cached; continue
  try:
     reply = await agent.handle_message(msg)
     if task_dispatch and reply: idempotency.complete(msg.message_id, reply.payload)
     publish(reply)
  except Exception:
     idempotency.fail(...)
     publish(error message with retryable=True)
```

**request/reply**：

- `request()` 创建 `correlation_id` future，`publish()` 后 `await`；
- 只有 `task_result/error` 会 resolve future，避免“请求消息自己 resolve 自己”的 bug（项目里真实踩过）。

**设计思路**：mailbox + JSON 边界让 Agent 解耦；幂等账本让重试安全；correlation_id 让请求-响应可追踪。

---

### 4.6 多级记忆

**位置**：`src/core/memory.py`。

**三层**：

| 层 | 存法 | 保留策略 | 用途 |
|---|---|---|---|
| 短期 `short_term` | 会话滑动窗口，原文 | 最近逐字精确 | 当前任务指令、工具结果 |
| 语义 `semantic` | 摘要字符串 | 有损压缩 | 中间历史，控制长度 |
| 长期 `long_term` | FAISS `IndexFlatIP` + `records[id]` | 按需召回 | 翻旧账、复用案例 |

**压缩算法 `LayeredMemory.compact()`**：

1. 计算 `short_tokens + semantic_tokens`；
2. 如果 `short_tokens <= short_term_tokens` 且总量 <= `context_tokens` → 不压缩；
3. 按**消息组**切分：`assistant(tool_calls)` 与其后续 `tool` 消息必须同组，不能拆（否则下一次 OpenAI 调用非法）；
4. 保留最近组，直到约 `short_term_tokens * 0.55`；
5. 更老的组：
   - 调 `LLMSummarizer`（或 extractive fallback）生成摘要；
   - 摘要进 `semantic`；
   - 原文进 `long_term`（**这里调用 BGE**）；
   - 从 `short_term` 移除；
6. 如果 `semantic` 超过 `semantic_tokens`：把最老摘要合并、原文进 long_term，只保留合并摘要；
7. 发 `memory_compacted` 事件，记录 before/after tokens、removed、long_term_added。

**上下文构造 `get_messages()`**：

```text
system prompt
[历史摘要] semantic[0..]
short_term[0..]
```

- 如果超过 `context_tokens`：
  - 先丢最老摘要；
  - 再丢最老消息组；
  - 最后必要时硬截断单条超大消息；
  - 每步发 `context_truncated` 事件。

**召回**：

- `recall(query)` → `long_term.search(query, top_k)`；
- `LongTermMemory.search` 先判断 `records` 是否为空；为空直接返回，不调用 embedding；
- 有记录时：embed query → FAISS top-k → 返回 `(record, score)`。

**设计思路**：
- “热路径走专列、冷数据走 JSON”：高频字段（id/role/ts）独立，正文进记录；
- 摘要只用于中间层，最近指令和工具结果永远保留原文；
- 压缩必须保持 tool_calls 组完整，这是 OpenAI 协议约束，不是可选优化。

---

### 4.7 Embedding 与 BGE 的调用时机

**位置**：`build_embedder()`、`OpenAIEmbedding`、`LongTermMemory.add/search`。

#### 什么时候会调用 BGE？

BGE-M3（`BAAI/bge-m3`）只通过 `OpenAIEmbedding.embed()` 调用，触发点只有两个：

1. **写入长期记忆**：`LongTermMemory.add(records)`
   - 由 `LayeredMemory.compact()` 调用；
   - 触发条件：上下文超过 `short_term_tokens` 或 `context_tokens`，需要把老消息移到长期层；
   - 一次调用会**批量** embed 这一批老消息（`input=[...]`）。
2. **召回长期记忆**：`LongTermMemory.search(query, k)`
   - 由 `LayeredMemory.recall(query)` 调用；
   - 触发条件：Agent 开始一个任务时 `run_react` 调一次 `memory.recall(task)`；
   - 但 `long_term.records` 为空时直接返回，**不会**调用 BGE；
   - 有记录时，每次任务开始 embed 一次 query。

**不会调用 BGE 的场景**：

- `embedding.provider: local` → 使用 `LocalHashEmbedding`，纯本地哈希，不联网；
- 上下文没有超预算 → 不发生压缩 → 不 add；
- 长期记忆为空 → recall 提前返回；
- 正常 LLM 对话/工具调用本身不触发 embedding。

**调用链（代码级）**：

```text
BaseAgent.run_react()
  ├─ self.memory.recall(task)
  │    └─ LayeredMemory.recall()
  │         └─ LongTermMemory.search()      # 有 records 时 embed query
  └─ for step:
       self.memory.compact()
         └─ LayeredMemory.compact()
              └─ LongTermMemory.add(old_messages)   # 压缩时批量 embed
```

**成本/频率**：

- 每个 Agent 任务最多 1 次 recall embedding（且只有长期记忆非空时）；
- 每次压缩 1 次批量 add embedding（批量大小 = 被移出的消息数）；
- 不是每轮 LLM 调用都 embed。

**当前配置**：

- 默认 [config.yaml](../config.yaml)：`embedding.provider: local` → 不调用 BGE；
- [config.siliconflow.yaml](../config.siliconflow.yaml)：`provider: openai`, `model: BAAI/bge-m3`, `base_url: https://api.siliconflow.cn/v1`；
  - 但当前 SiliconFlow 账户余额不足（402），调用会失败；充值后才可用。
- Jina 方案：`EMBEDDING_API_KEY` + `https://api.jina.ai/v1` + `jina-embeddings-v3`。

#### LocalHashEmbedding 算法

离线模式使用确定性哈希向量：

1. 正则分词：`[A-Za-z0-9_]+` 与单个 CJK 字符；
2. CJK 相邻字组成 bigram；
3. 每个 token：`md5(token)`；
4. 取前 4 字节 → 向量下标；第 5 字节最低位 → 正负号；
5. 累加到 `dim` 维向量；
6. L2 归一化。

它不保证语义质量，但保证：
- 完全离线、确定性；
- 相似文本有较高余弦相似度；
- FAISS 召回路径可被测试。

#### FAISS 算法

- `IndexFlatIP`：内积索引；
- 向量先 L2 归一化 → 内积 = 余弦相似度；
- `add`：批量向量写入；
- `search`：query 向量 top-k；
- `records[id]` 保存原文，索引只保存向量，按 id 关联。

---

### 4.8 工具治理

**位置**：`src/core/tools.py`。

**装饰器 `@tool`**：

- 从函数签名 + `typing.get_type_hints` 生成 JSON Schema；
- 支持 `str/int/float/bool/list/dict/Literal`；
- 有默认值 → 非 required。

**执行流水线 `ToolRegistry.execute`**：

```text
1. 工具存在？
2. agent 有权限？          → 否则 tool_denied + audit
3. 熔断器打开？            → 否则 circuit_open
4. validate_arguments:     → 必填、类型、enum、未知字段
5. RateLimiter.acquire:    → 滑动窗口 (calls, seconds)
6. 执行 (async 直接 await；sync 用 to_thread)
7. 失败：retry（指数退避）→ fallback tool → 连续 3 次失败熔断 15s
8. 结果规范化：JSON/str，截断 max_output_chars
9. audit JSONL：agent/tool/args/ok/denied/invalid/error/latency
```

**权限矩阵**：

- `settings.permissions[agent]` 是允许的工具列表；
- `searcher_N` 继承 `searcher`；
- `dangerous=True` 的工具（code_exec/写文件/SQL）必须显式授权；
- `"*"` 不会放行 dangerous 工具。

**失败回填**：

- 失败结果转成 observation（`[PERMISSION DENIED]` / `[INVALID ARGUMENTS]` / `[TOOL ERROR]`）；
- ReAct 下一轮看到 observation，换策略。

**设计思路**：LLM 只负责“想调什么”，代码负责“能不能调、参数对不对、调多少次、失败了怎么办”。

---

### 4.9 Workflow / Loop Graph

**位置**：`src/runtime/graph.py`。

**模型**：

- `GraphNode(name, fn, retries, timeout, max_visits)`；
- `GraphEdge(source, target, condition, label)`；
- `WorkflowGraph(entry, nodes, edges, checkpointer, run_id)`。

**执行算法**：

```text
state = initial_state (or latest checkpoint state if resume)
current = entry (or latest.next_node)

while current:
    visits[current] += 1
    if visits[current] > node.max_visits: raise GraphLoopError

    save_checkpoint(node=current, next_node=current, status=running, state)
    result = execute_with_retry_and_timeout(node, state)
    state.update(result)

    nxt = first edge from current whose condition(state) is True
    save_checkpoint(node=current, next_node=nxt, status=finished/running, state)
    current = nxt
```

**失败/恢复**：

- 节点失败：保存 `status=failed, next_node=current`，抛异常；
- `run(resume=True)`：读最新 checkpoint，从 `next_node` 继续，不重跑已完成节点；
- `max_visits` 限制环，避免无限循环。

**与 LangGraph 的映射**：

| 自研 | LangGraph |
|---|---|
| `add_node/add_edge` | `StateGraph.add_node/add_edge` |
| `condition` | `add_conditional_edges` |
| `max_visits` | `recursion_limit` |
| SQLite `Checkpointer` | checkpointer（MemorySaver / SQLite saver） |
| `resume` | thread checkpoint 恢复 |

**设计思路**：软件链需要“环”（review 不过回 coder），但环必须有上限、可持久化、可恢复。自研引擎把这三件事显式化；LangGraph 后端作为对照。

---

### 4.10 软件协作链

**位置**：`HarnessRuntime.software()`、`src/agents/architect|coder|reviewer|tuner_agent.py`。

**节点**：

1. **Architect**：`inspect_schema` → 写 `design.md`（目标、模块、接口、边界、验收标准）。
2. **Coder**：读 `design.md` → 写 `solution.py` → `code_exec` 自测。
3. **Reviewer**：读 `solution.py` → `code_exec` 跑边界测试（非 list、非法 threshold、缺 cpu 等）→ 输出 JSON `{pass, score, issues}`。
4. **Tuner**：按 review 意见写 `solution_optimized.py` → 复跑测试。

**审查回环**：

```text
architect → coder → review
review --pass--> tuner → END
review --fail & iteration<max--> coder
review --fail & iteration>=max--> tuner (degrade)
```

- `ReviewerAgent.parse_verdict` 解析 JSON；解析失败视为 fail（保守）。
- 审查结论由真实 `code_exec` 输出决定，不是脚本写死。
- `max_loop_iterations` 限制回环轮数。

**设计思路**：把“代码生成”变成“设计 → 实现 → 测试 → 修复 → 优化”的闭环；审查不是 LLM 看代码，而是跑测试。

---

### 4.11 自进化

**位置**：`src/core/evolution.py`。

**Playbook 字段**：

```text
version, parent, workers, plan_angles, max_steps, repeat_limit,
search_max_results, require_citation, worker_model, lessons, changelog
```

**诊断 `diagnose(reports)`**：

| 指标 | 条件 | 动作 |
|---|---|---|
| coverage | < 0.82 | plan_angles=3, search_max_results=4 |
| citation | < 0.82 | require_citation=True |
| max_steps_reached | >0 | max_steps=8 |
| loop_detections | >0 | repeat_limit=2 + lesson |
| tool_efficiency | <0.85 | search_max_results=4 + lesson |
| success/quality | 低 | workers=3 + lesson |
| latency | >8s 且 success>=0.8 | workers=3 |

**提案 `propose`**：

- 复制当前 Playbook；
- 版本 +1，parent=当前版本；
- 应用动作；
- 追加去重后的 lessons（最多 8 条）；
- 写 changelog。

**A/B 决策 `decide`**：

```text
score(reports) = 0.55 * success_rate + 0.45 * avg_quality
cost(reports)  = avg(cost_usd)

promote if:
  candidate_score >= current_score + 0.02
  and candidate_cost / current_cost <= 1 + max_cost_increase
  and candidate_success >= current_success
```

- 通过 → `promote`，保存为 current；
- 不通过 → `reject`，保留 current，但历史写入 `history`。

**设计思路**：只改策略（prompt 约束、规划角度、worker 数、引用要求），不改代码；所有变更可审计、可回滚、有 A/B 证据。

---

### 4.12 评测

**位置**：`src/evaluation/judge.py`、`evaluator.py`。

**四维质量分 `HeuristicJudge`**：

- **coverage**：`expected keywords` 命中数 / 总数；只统计**证据正文**，剔除标题、问题标签、参考列表；
- **relevance**：包含关键词的句子数 / `max(4, keywords*2)`；
- **citation_traceability**：`0.7 * valid_ref_ratio + 0.3 * source_links_ratio`；
  - `valid_ref_ratio`：`[S#]` 中存在于 sources 的比例；
  - `source_links_ratio`：sources URL 出现在报告中的比例；
  - 无引用时按 `require_citation` 给 0 或 0.2；
- **structure_completeness**：必需章节命中数 / 总数。

**总分**：

```text
score = 0.35*coverage + 0.20*relevance + 0.30*citation + 0.15*structure
```

**五件套 `Evaluator.evaluate`**：

1. **completion**：报告长度 > 200 且章节 >= 3；
2. **quality**：上面的四维分；
3. **tool_efficiency**：`1 - (failures+denied+invalid)/tool_calls`；
4. **efficiency**：tokens/cost/wall/LLM calls/tool calls/avg latency；
5. **stability**：loop/max_steps/retry/denied/invalid/budget/dead/citation error。

**success**：

```text
complete
and quality.score >= threshold (默认 0.72)
and (not require_citation or citation >= 0.6)
and budget_exceeded == 0
```

**引用校验**：

- `citation_check(report, sources)`：
  - `[S#]` 引用是否存在；
  - 带数字但无引用的句子（uncited numeric claims）。
- Writer 发现无效引用时触发一次 repair。

**设计思路**：评测必须可复现、口径明确；启发式 judge 保证离线确定性，LLM judge 作为可选增强。

### 4.12.1 引用可溯源：从工具结果到 [S#]

**目标**：报告中每个事实性结论都能回到一个真实来源；没有来源支持的判断必须显式写“证据不足”，不能伪装成事实。

**完整链路**：

```text
Searcher: search / github_search / arxiv_search / read_page
  → 工具结果
  → BaseAgent._collect_sources()
      只收集“实际 read 的页面”和“结构化仓库/论文结果”
      不把普通搜索 snippet 当来源
  → Planner._canonical_sources()
      按 URL 去重，重新编号 S1..Sn
  → Writer prompt
      只允许引用这些 S#；每个事实性结论后加 [S#]
  → Writer 输出
  → citation_check(report, sources)
      ① 提取 [S#]，检查是否存在
      ② 找“带数字但无引用”的句子
      ③ 返回 unsupported / uncited_numeric_claims / coverage
  → 无效引用 → Writer repair 一次
  → Evaluator citation_traceability =
      0.7 * valid_ref_ratio + 0.3 * source_links_ratio
  → Web UI「引用溯源」面板
      列出每个 [S#] 的标题/URL/来源工具，显示 refs/invalid/links
```

**关键代码**：

- `BaseAgent._collect_sources`：只对 `read_page` / `browser_*` / `github_search` / `arxiv_search` 收集来源；
- `PlannerAgent._canonical_sources`：URL 去重 + 重新编号；
- `WriterAgent.compose`：system prompt 强制 `[S#]`；无效引用时 repair；
- `verify.citation_check`：引用存在性 + 无来源数字断言；
- `HeuristicJudge`：`citation_traceability` 单独一维，权重 0.30；
- Web UI：`renderSources()` 把 `[S#]` 映射到可点击 URL。

**为什么不是把所有搜索结果都当来源**：

- search snippet 是“线索”，不是“证据”；
- 如果把所有 snippet 都算来源，citation 会虚高，报告看起来“引用了”，实际没读；
- 项目只把**实际读过的页面/结构化结果**计为来源。

**诚实边界**：

- 引用只能证明“有来源”，不能证明来源本身正确；
- 需要人工抽检、来源质量评估、时效性复核；
- 评测集上的 citation 是相对口径，不是“事实正确率”。

### 4.12.2 算法优化、数据集与效果验证

**优化对象不是模型权重，而是编排策略（Playbook）**：

- `workers`：并行 Worker 数；
- `plan_angles`：规划子问题数量；
- `max_steps` / `repeat_limit`：ReAct 收敛策略；
- `search_max_results`：检索广度；
- `require_citation`：是否强制引用；
- `lessons`：从失败中沉淀的提示约束。

**验证集**：

- `src/demo/fixtures.py` 的 3 个主题 × 3 个文档 × 3 个子问题，作为**受控小数据集**；
- 同一套主题、同一 Mock LLM、同一评测口径，v0 和 v1 各跑一遍；
- 评测指标：success rate、quality、coverage、citation、tokens、cost、wall time；
- 自进化：`diagnose → propose → A/B → decide`，成本 guardrail `max_cost_increase=0.9`。

**离线实测结果**（2026-12-08，3 条 fixture 主题）：

| 版本 | workers | angles | require_citation | success | quality | coverage | citation | tokens |
|---|---|---|---|---|---|---|---|---|
| v0 baseline | 1 | 2 | false | 0.00 | 0.575 | 0.75 | 0.14 | 7,139 |
| v1 candidate | 3 | 3 | true | 1.00 | 0.946 | 0.92 | 1.00 | 11,903 |

决策：**PROMOTED**，score `0.259 → 0.976`，cost `x1.56`（在阈值内）。

**因果解释**：

1. `plan_angles 2→3`：补齐第三类子问题（概念/技术路线/工程挑战），coverage 0.75→0.92；
2. `require_citation true`：强制 `[S#]`，citation 0.14→1.00；
3. `workers 1→3`：并行降低墙钟时间；代价是 tokens 增加，但仍在预算内；
4. `lessons` 注入：把“覆盖不足/必须有引用/并行 worker”写进后续 prompt。

**需要数据集做验证吗？**

需要。没有固定评测集，就无法区分“真的变好”和“这次模型随机性好”。但要区分两类验证：

| 层级 | 本项目 | 生产建议 |
|---|---|---|
| 冒烟/闭环 | 3 条 fixture 主题，v0/v1 A/B | 100+ 查询，人工标注 gold sources/subquestions |
| 统计显著性 | 单次运行，只能证明方向 | 多 seed/多次运行，均值 + 置信区间 |
| 泛化 | 领域内 fixture | dev/test 切分，held-out 主题，避免在 test 上调 prompt |
| 检索质量 | 关键词覆盖 + 引用存在性 | Hit@10 / MRR / NDCG + 人工相关性标注 |
| 报告质量 | 启发式四维 + 可选 LLM judge | LLM-Judge + 人工抽检，人机不一致复查 |
| 线上效果 | 无 | 在线 A/B、用户反馈、成本/延迟 guardrail |

**诚实结论**：3 条 fixture 是 smoke test，只能证明“闭环和方向”，不足以证明生产泛化；但指标口径、A/B 方法和代码都在，换更大数据集可以直接复用。

### 4.12.3 面试讲法：工作流 / 输入输出 / 中间状态 / 传递信息

**30 秒锚点**：

> 这是一个多 Agent 调研系统：Planner 拆子问题，Worker 并行检索，Writer 汇总成带 `[S#]` 引用的报告；外层有 A2A、三级记忆、评测和自进化闭环。我用 3 个固定主题做 A/B，v0 到 v1 的成功率 0→1、质量 0.575→0.946、引用 0.14→1.00。

**工作流（输入 → 输出）**：

```text
输入 topic / requirement
  → Planner: Plan JSON（子问题 + 难度 + model）
  → A2A task_dispatch → Worker: findings + sources
  → Planner: canonical sources S1..Sn
  → Writer: report with [S#]
  → Verify: citation_check + repair
  → Evaluator: success / quality / efficiency / stability
  → Evolution: diagnose → candidate Playbook → A/B → promote/reject
```

**输入 / 输出 / 中间状态 / 传递信息**：

| 阶段 | 输入 | 输出 | 中间状态 | 传递信息 |
|---|---|---|---|---|
| Plan | topic | Plan JSON | subquestions、difficulty、model | `task_dispatch` payload |
| Worker | 子问题 | findings、sources | ReAct messages、tool observations、memory | `task_result` payload |
| Compose | findings、sources | report | canonical sources、citation errors | `[S#]` → URL 映射 |
| Evaluate | report、sources、metrics | EvalReport | quality/stability/efficiency | success/score |
| Evolve | eval reports | Playbook vN+1 | actions、changelog、lessons | A/B decision |

**做了什么 / 怎么做 / 怎么迭代 / 效果**：

| 维度 | 回答 |
|---|---|
| 做了什么 | Planner/Worker/Writer + A2A + 三级记忆 + 工具治理 + 评测 + 自进化 |
| 怎么做 | 确定性代码兜底（三层闸、schema、权限、checkpoint）；事件/指标可观测 |
| 怎么迭代 | v0 → 诊断（coverage/citation）→ v1（3 angles、强制引用、3 workers） |
| 效果 | success 0→1、quality 0.575→0.946、citation 0.14→1.00、cost x1.56 |

**高频追问**：

- **引用怎么保证可溯源？** 只收集实际读过的来源；`[S#]` 强制；citation check；Writer repair；评测单独一维；UI 映射 URL。
- **数据集多大？** fixture 3 主题用于 smoke test；生产 100+ 查询、dev/test 切分、多 seed、人工标注。
- **为什么不微调模型？** 优化对象是编排策略；模型权重不变；Playbook 版本化、可 A/B、可回滚。
- **怎么避免过拟合？** dev/test 分离、held-out 主题、多 seed、线上 A/B；不在 test 上调 prompt。
- **指标口径？** success/quality/coverage/citation/structure/token/cost/wall；citation 是相对口径，不是事实正确率。
- **失败怎么恢复？** A2A 幂等/重试/心跳；图节点 checkpoint/resume；工具 retry/fallback/circuit breaker。

---

### 4.13 检索源

**位置**：`src/tools/search.py`、`github_search.py`、`arxiv_search.py`、`web_reader.py`。

**统一结果结构**：

```json
{"query": "...", "provider": "tavily|mock|github|arxiv", "cached": false,
 "results": [{"title": "...", "url": "...", "snippet": "..."}]}
```

**Tavily**：

- `POST https://api.tavily.com/search`；
- 支持 `include_domains=["github.com"]` / `["arxiv.org"]`；
- 返回 results，统一成 title/url/snippet。

**GitHub Search API**：

- `GET https://api.github.com/search/repositories?q=...&sort=stars&per_page=N`；
- 返回 full_name/html_url/description/stars/language/updated_at/topics；
- 未登录约 10 次/分钟；`GITHUB_TOKEN` 提高限额；
- 403/429 返回明确 rate-limit 错误。

**arXiv Atom API**：

- `GET https://export.arxiv.org/api/query?search_query=all:"..."`；
- 解析 XML `entry`：title/id/summary/published/author/category；
- 不需要 Key。

**缓存**：

- `SearchCache`：LRU + TTL（默认 900s）；
- key 含 query/max_results/domains/provider；
- 命中直接返回，不再发请求。

**网页读取**：

- `httpx` + BeautifulSoup；
- 拒绝 localhost/私网地址（基础 SSRF 防护）；
- 清理 script/style/nav/footer，提取正文。

**设计思路**：通用搜索负责“广”，GitHub/arXiv 负责“专”；统一结果结构让 Agent 不需要关心来源差异。

---

### 4.14 代码执行沙箱

**位置**：`src/tools/code_exec.py`。

**两层防线**：

1. **AST 白名单**：
   - 允许 import：math/statistics/json/re/collections/itertools/random/datetime/decimal/fractions/string/textwrap；
   - 禁止：eval/exec/compile/open/input/getattr/setattr/globals/locals/`__import__`/dunder attribute 等；
   - 允许 cwd 中已存在的本地模块（如 `solution.py`）；
   - 代码长度上限 12000。
2. **子进程**：
   - `python -I runner.py`；
   - 受限 `__builtins__` + 白名单 `__import__`；
   - 超时（默认 6s）、输出截断、临时 runner、cwd=workspace；
   - `sys.path.insert(0, cwd)` 支持 `from solution import ...`。

**写入 `.py` 时也校验**：

- `Workspace.write` 对 `.py` 先 `validate_code`，避免写入恶意模块再被 import。

**设计思路**：不是强安全沙箱（对抗恶意用户需要容器/VM），而是“LLM 代码 + 确定性白名单 + 子进程 + 超时”的工程护栏。

---

### 4.15 SQLite 只读

**位置**：`src/tools/sqlite_db.py`。

- 连接 URI：`file:...?mode=ro`；
- `set_authorizer`：只允许 `SQLITE_SELECT/READ/FUNCTION`，且 READ 表白名单 `incidents/customers/orders`；
- SQL 清洗：只允许 `SELECT/WITH`，拒绝多语句；
- 结果行数上限；
- 演示库自动 seed 三张表。

**设计思路**：即使 LLM 生成 `DROP TABLE`，数据库层在授权器就拒绝；安全不靠 prompt。

---

### 4.16 浏览器自动化

**位置**：`src/tools/browser.py`。

- 真实模式：Playwright `chromium.launch(headless=True)` → `goto` → `title/inner_text`；
- 未安装 Playwright：返回明确的安装提示，不静默降级；
- 离线模式：fixture 页面；
- URL 校验：拒绝私网/回环地址。

**设计思路**：浏览器工具是“真实可达”的可选能力；演示模式用 fixture 保证确定性。

---

### 4.17 并发、成本与延迟

**并发**：

- Planner 用 `asyncio.gather` + `Semaphore(workers)` 并行分派子问题；
- 每个 worker 是独立 Agent，独立记忆；
- MQ 模式下每个 Agent 一个 mailbox/consumer。

**成本**：

- `LLMResponse` 带 prompt/completion tokens + 按价格估算 cost；
- `MetricsCollector` 聚合 tokens/cost/wall/latency；
- `TokenBudget` 每任务上限；
- `CostBudget` 全局上限；
- 搜索缓存避免重复检索；
- Planner/Writer 可用强模型，Worker 用便宜模型（`tier`/`tool_model`）。

**延迟**：

- 并行 worker；
- 工具 rate limit / timeout / retry / fallback；
- `--check-llm` 对推理模型放宽到 30s；
- 真实 LLM 调用默认 120s 超时。

---

### 4.18 安全模型

| 风险 | 控制 |
|---|---|
| 越权工具 | 权限矩阵；危险工具显式授权 |
| 非法参数 | JSON Schema 校验；未知字段拒绝 |
| SQL 写操作 | 只读 URI + authorizer + SELECT-only |
| 文件穿越 | `Workspace.resolve` + 扩展名白名单 |
| 恶意 Python | AST 白名单 + 受限 builtins + 子进程 + 超时 |
| SSRF | 私网/回环 URL 拒绝 |
| 外部 API | host allowlist + GET/POST |
| 密钥泄露 | `.env` gitignored；`.env.example` 只放占位符 |
| 幻觉 | `[S#]` 引用校验 + 无来源数字断言标记 |
| 死循环/成本 | 三层闸 + 预算 + 缓存 |

---

## 5. 状态、Checkpoint 与可观测性

### 5.1 状态

- `run_id`：一次运行；
- `state`：图节点共享字典（requirement/iteration/verdict/...）；
- `AgentRunResult`：output/steps/tokens/tool_calls/sources/guards/model/tier/confidence；
- `ResearchResult`：report/plan/findings/sources/metrics/citation_errors。

### 5.2 Checkpoint

SQLite 表：

```sql
runs(run_id, kind, status, created_at, updated_at, state_json, result_json)
checkpoints(id, run_id, node, next_node, status, state_json, created_at)
```

- 每个节点前保存 `next_node=current`；
- 成功后保存 `next_node=next`；
- 失败保存 `status=failed, next_node=current`；
- `resume=True` 从最新 checkpoint 继续；
- 同时写人类可读 `<run_id>.<node>.json`。

### 5.3 事件 / trace / metrics / audit

- `EventBus`：内存事件 + 可选 JSONL trace（`output/traces/<run_id>.jsonl`）；
- `MetricsCollector`：llm_calls/tokens/cost/tool_calls/failures/denied/invalid/loop/max_steps/retry/heartbeat/...
- `AuditLog`：`output/audit.jsonl`，每次工具调用一条；
- 报告/结果：`output/reports/`、`output/runs/`。

---

## 6. 配置参考

### 6.1 模式

- `auto`：有 Provider Key → real，否则 offline；
- `real`：真实 LLM + 真实搜索；
- `offline`：MockLLM + fixture 语料（演示/测试）。

### 6.2 默认 `config.yaml`

- 默认 DeepSeek：easy/medium `deepseek-flash`，hard `deepseek-v4-pro`；
- embedding 默认 `local`（零 Key）；
- 搜索：Tavily（`TAVILY_API_KEY`）、GitHub、arXiv。

### 6.3 Profiles

| 文件 | 用途 | Key |
|---|---|---|
| `config.yaml` | 默认 DeepSeek | `DEEPSEEK_API_KEY` |
| `config.free.yaml` | 智谱 GLM + 智谱 embedding-3 | `ZHIPU_API_KEY` |
| `config.siliconflow.yaml` | SiliconFlow V4.1-Flash/V4-Pro + BGE-M3 | `SILICONFLOW_API_KEY`（当前 402，需充值） |

### 6.4 环境变量

| 变量 | 作用 |
|---|---|
| `DEEPSEEK_API_KEY` | DeepSeek |
| `SILICONFLOW_API_KEY` | SiliconFlow chat + embedding |
| `ZHIPU_API_KEY` | 智谱 |
| `OPENAI_API_KEY` | OpenAI 兼容 |
| `EMBEDDING_API_KEY` | Jina/SiliconFlow 独立 embedding |
| `TAVILY_API_KEY` | Tavily 搜索 |
| `GITHUB_TOKEN` | GitHub Search 限额 |
| `HTTP_ALLOWLIST` | HTTP API host 白名单 |

### 6.5 Key 放哪里

- **项目根目录 `.env`**（gitignored），不是 `.env.example`；
- 查看：`python -m src.main --check-env`；
- 编辑：`notepad .env` 或 VS Code `Ctrl+P` 输入 `.env`。

---

## 7. 设计取舍与诚实边界

| 决策 | 选择 | 理由 | 代价 |
|---|---|---|---|
| 编排 | 自研 WorkflowGraph + 可选 LangGraph | 可控、可持久化、可讲清 | 自己维护边/环/恢复 |
| 通信 | A2A JSON + asyncio 队列 | 跨进程语义、幂等、心跳 | 单机队列不是分布式 MQ |
| 幂等 | message_id + SQLite | 重试不重复扣费 | 需要持久化状态 |
| 记忆 | 三级 + FAISS | 保真度/成本分层 | 摘要是有损的 |
| 工具 | 装饰器 + schema + 权限 | LLM 只做判断，代码管确定性 | 新工具要写 schema |
| 代码执行 | AST + 子进程 | 比 in-process 安全 | 不是容器级隔离 |
| 自进化 | Playbook + A/B | 可审计、可回滚 | 需要评测套件 |
| 离线 | Mock + fixture | 无 Key 可演示/测试 | 数字不代表真实模型 |
| 路由 | 确定性打分 | 可解释、无额外成本 | 不是最优语义分类 |

**诚实边界**：

- 个人项目，没有企业级评测、鉴权、多租户、跨机队列；
- `code_exec` 不是强安全沙箱；
- 离线数字来自 3 条 fixture 主题，不代表真实模型；
- SiliconFlow Key 有效但当前 402；默认 DeepSeek 可用；
- OpenAI 端点在该网络超时；
- DuckDuckGo 在该网络超时，真实搜索用 Tavily。

---

## 8. 常见问题

### Q1：BGE 到底什么时候调用？

只在两处：

1. `LayeredMemory.compact()` → `LongTermMemory.add()`（上下文超预算、老消息移入长期记忆时，批量 embed）；
2. `LayeredMemory.recall()` → `LongTermMemory.search()`（任务开始且长期记忆非空时，embed query）。

不是每轮 LLM 调用都 embed；`embedding.provider: local` 时完全不调用 BGE。

### Q2：SiliconFlow 402 怎么办？

- Key 有效，但账户余额不足；
- 充值 https://cloud.siliconflow.cn/ 后：
  ```bash
  python -m src.main "..." --config config.siliconflow.yaml
  ```
- 不充值：默认 DeepSeek 可跑；embedding 用 `local` 或 Jina 免费 Key。

### Q3：Key 应该贴哪里？

`E:\演示项目\multi-agent-researcher\.env`，不是 `.env.example`。

```bash
python -m src.main --check-env
notepad .env
```

### Q4：为什么有时 hard 模型会超时？

`deepseek-v4-pro` 是推理模型，单次响应可能 >20s；`--check-llm` 已放宽到 30s，正式调用 120s。

### Q5：为什么引用/评测分数和真实模型不完全一致？

离线评测是 fixture 套件，用于验证机制；真实模型输出会变化，但评测口径（coverage/citation/structure）不变。

---

## 9. Web 演示界面

**位置**：`web/server.py`、`web/static/`、`run_web.py`。

### 9.1 架构

```text
Browser (index.html + app.js)
   │ POST /api/runs
   ▼
FastAPI server
   │ asyncio.create_task
   ▼
HarnessRuntime (per run)
   │ EventBus.subscribe
   ▼
run.events (replayable) + run.queue (wakeup)
   │ GET /api/runs/{id}/events (SSE)
   ▼
Browser EventSource → timeline / metrics / report
```

- 每次运行独立 `run_id`，输出目录 `output/web/<run_id>/`；
- SSE 支持**重放**：客户端晚连也能看到完整事件；
- 引擎没有为 UI 加特殊分支，UI 只是事件消费者；
- `/api/config` 返回脱敏配置（不返回 Key）。

### 9.2 页面

| Tab / 面板 | 内容 |
|---|---|
| 调研工作台 | 主题、架构（mq/direct/single）、Worker 数、规划角度、实时时间线、指标、评测、报告 |
| 引用溯源 | 每个 `[S#]` 的标题/URL/来源工具；refs/invalid/links 计数 |
| 链路分析 | PLAN、A2A 类型/路由、工具分布、模型/tier、记忆压缩、Guard、Agent 贡献 |
| 软件协作链 | 需求、Architect → Coder → Reviewer → Tuner、审查回环、PASS/FAIL、产物、图结构 |
| 自进化实验 | v0 baseline → 诊断 → v1 candidate → A/B → PROMOTED/REJECTED、指标对比、changelog/lessons |

截图：

- [web-research.png](screenshots/web-research.png)
- [web-analysis.png](screenshots/web-analysis.png)
- [web-software.png](screenshots/web-software.png)
- [web-evolution.png](screenshots/web-evolution.png)

### 9.3 事件映射

| Event | UI 展示 |
|---|---|
| `run_started` | 开始运行 |
| `plan_created` | 子问题、难度、模型 |
| `model_routed` | tier → model |
| `a2a_sent/received` | sender → receiver |
| `tool_call` | 工具、成功/失败、延迟 |
| `memory_compacted` | 移除条数、token before→after、long-term 增量 |
| `loop_detected` | 重复工具与次数 |
| `node_started/finished` | 软件链节点 |
| `evaluation_finished` | success/score/coverage/citation |
| `run_finished` | 总耗时、来源数 |
| `run_result` | 报告 / 软件链结果 / 自进化 A/B |
| `evolution_baseline_*` | 基线 suite 开始/完成、指标 |
| `evolution_diagnosed` | 诊断动作 |
| `evolution_candidate_*` | 候选版本开始/完成、指标 |
| `evolution_decided` | PROMOTED / REJECTED、score/cost |
| `run_error` | 错误（402、超时、Key 缺失等） |

### 9.4 运行

```bash
python run_web.py
# http://127.0.0.1:8000
```

默认离线；切「真实 API」时使用 `config.yaml` / `.env` 的 Provider。

---

*最后更新：2026-12-08*
