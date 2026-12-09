# Self-Evolving Multi-Agent Research Harness

> 从零实现的多智能体调研系统，补齐 Harness 工程、多级记忆、A2A、工作流/Loop Graph、自进化与稳定性治理。
>
> 目标不是“再写一个 Agent demo”，而是把 `bigtech-deep-interview` 里对 **Multi-Agent 调研系统** 的技术描述逐项落到可运行代码，并给出可演示、可评测、可恢复、可进化的工程实现。
>
> 完整算法/设计/调用时机见 [docs/design.md](docs/design.md)；全函数签名与 docstring 索引见 [docs/function_reference.md](docs/function_reference.md)。

---

## 1. 项目定位

这个项目回答三个问题：

1. **多 Agent 为什么值得拆？** 单 Agent 工具一多，Prompt 维护和上下文都会失控。项目提供 `single / direct / mq` 三种架构，用同一套评测直接对比。
2. **多 Agent 怎么组织才可靠？** Planner 拆解 → Worker 并行检索 → Writer 汇总；Agent 之间走严格 JSON 的 A2A 消息 + 消息队列，带幂等、心跳、重试、降级。
3. **怎么让系统越跑越好？** 评测 → 诊断 → 提案 → A/B → 晋级/回滚 的自进化闭环；策略版本化持久化，失败经验回灌 Prompt。

同时，项目把“Agent 可靠性”拆成确定性代码可以兜住的部分：

- ReAct 最大步数 / 重复模式检测 / token 预算三层闸；
- 工具参数 schema 校验、权限白名单、限流、熔断、重试、降级、审计；
- 引用可溯源与幻觉检查；
- 每个节点 checkpoint，进程崩溃后从最近锚点恢复；
- 成本、延迟、token、成功率、工具有效率、循环率全链路可观测。

---

## 2. 与 `bigtech-deep-interview` 的逐项对应

| 文档里的技术点 | 本项目实现 | 可演示场景 |
|---|---|---|
| Planner / ReAct / 任务拆解 | `src/core/planner.py`、`src/core/agent.py` | `research`、`loop` |
| 多 Agent 三代演进（单 Agent → 直接调用 → 消息队列 + A2A） | `architecture=single / direct / mq` | `baseline` |
| A2A 标准化 JSON、四类消息（任务/结果/错误/心跳） | `src/core/protocol.py` | `a2a` |
| `message_id` 幂等去重、重试不重复扣费 | `IdempotencyStore` + `MessageBus` | `a2a` |
| 心跳检测失联 Agent | `HeartbeatMonitor` + `bus.dead_agents()` | `a2a` |
| 消息队列解耦（不直接函数调用） | `src/core/bus.py`（每 Agent 一个 mailbox） | `research` |
| ReAct 死循环：最大步数 + 重复模式 + token 动态截断 | `BaseAgent.run_react` 三层闸 | `loop` |
| 分层上下文截断：最近原文 / 中间摘要 / 最老向量化 | `src/core/memory.py` | `memory` |
| FAISS 长期记忆 + 按 id 关联 | `LongTermMemory`（IndexFlatIP） | `memory` |
| 装饰器工具注册 + 参数 schema 校验 + 失败回填 observation | `src/core/tools.py` | `loop`、单测 |
| 工具权限控制 / 危险工具显式授权 / 审计 | `ToolRegistry` + `audit.jsonl` | 单测、`software` |
| 并发竞态：幂等键 + 结果去重/合并 | `IdempotencyStore` + `Planner._compose` | `a2a`、`research` |
| 成本控制：搜索缓存 / token 预算 / 按 Agent 分配 | `SearchCache`、`TokenBudget`、`CostBudget` | `research` |
| 五件套评测：完成率 / 质量 / 工具有效率 / 效率 / 单多基线 | `src/evaluation/` | `research`、`baseline` |
| Agentic Search（每轮决定再搜什么、再读什么） | `SearcherAgent` 的 ReAct 循环 | `research` |
| 架构师-编码-审查-调优协作链 | `architect/coder/reviewer/tuner` + `WorkflowGraph` | `software` |
| Workflow / Loop Graph Engineering | 自研 `WorkflowGraph`（条件边、环、上限） | `software`、`recovery` |
| LangGraph / DeepAgents 类编排 | 可选 LangGraph 后端（`StateGraph` + 条件边 + checkpointer） | `langgraph` |
| Harness：状态记录 / 结果检查 / 异常恢复 / 监控 / 持久化 | `HarnessRuntime`、`Checkpointer`、`RuntimeMonitor` | `recovery` |
| 自进化 | `SelfEvolutionEngine`（诊断→提案→A/B→晋级/回滚） | `evolution` |
| 幻觉治理 | `[S#]` 引用校验、四维质量评分、证据不足标注 | `research`、单测 |
| 外部工具 / API / 数据库 / 浏览器自动化 | `search`、`read_page`、`browser_*`、`http_request`、`query_sqlite` | `research`、`software` |
| 单 Agent vs 多 Agent 基线 | `SoloResearchAgent` + `Planner` | `baseline` |

> 说明：`offline` 模式使用确定性 Mock LLM / Mock 搜索 / fixture 语料，仅用于无 Key 演示和测试；真实实现（OpenAI、Tavily/DuckDuckGo、Playwright、FAISS、SQLite）全部保留，`--real` 或配置 Key 后自动启用。

---

## 3. 快速开始（conda 隔离环境）

```bash
# 1. 创建隔离环境
conda env create -f environment.yml
conda activate ma-researcher

# 2. 一键离线演示（无需任何 API Key）
python run_demo.py

# 2b. 真实模式：把 Key 贴到项目根目录的 .env（不是 .env.example）
#     python -m src.main --check-env   # 查看 .env 路径和已配置的 Key
#     默认：DEEPSEEK_API_KEY / TAVILY_API_KEY
#     hard/高级调研：deepseek-v4-pro（不需要额外 Key）
#     免费方案：python -m src.main "..." --config config.free.yaml

# 3. 只跑某个场景
python run_demo.py --scenario research
python run_demo.py --scenario a2a
python run_demo.py --scenario memory
python run_demo.py --scenario loop
python run_demo.py --scenario software
python run_demo.py --scenario langgraph
python run_demo.py --scenario recovery
python run_demo.py --scenario baseline
python run_demo.py --scenario evolution
```

如果不想用 `environment.yml`：

```bash
conda create -n ma-researcher python=3.12 -y
conda activate ma-researcher
pip install -r requirements-dev.txt
```

> 浏览器自动化真实路径需要额外下载 Chromium：`playwright install chromium`。未安装时 `browser_open` 会返回明确的安装提示，不会静默降级。

### 3.1 Web 演示界面（推荐）

无需 Node，FastAPI + 原生 HTML/CSS/JS：

```bash
conda activate ma-researcher
python run_web.py
# 浏览器打开 http://127.0.0.1:8000
```

- **默认离线模式**：Mock LLM + fixture 语料，不需要任何 API Key；
- 左侧选主题/架构/Worker 数/规划角度，点击「开始调研」；
- 中间实时时间线：Plan、模型路由、A2A 消息、工具调用、记忆压缩、评测；
- 右侧：tokens/成本/工具/A2A/来源/墙钟、四维评测、Markdown 报告、下载 .md、复制 JSON；
- 「软件协作链」标签页：Architect → Coder → Reviewer → Tuner，展示审查回环、PASS/FAIL、产物与图结构；
- 「自进化实验」标签页：v0 baseline → 诊断 → v1 candidate → A/B → PROMOTED/REJECTED，展示指标对比和策略变更；
- 「引用溯源」面板：每个 `[S#]` 映射到标题/URL/来源工具，并显示 `refs/invalid/links`；
- 「链路分析」面板：A2A 类型/路由、工具分布、模型/tier、记忆压缩、Guard 异常、Agent 贡献；
- 运行模式可切「真实 API」，会使用 `config.yaml`/`.env` 的 Provider；402/超时会在时间线显示错误。

![调研工作台](docs/screenshots/web-research.png)

![软件协作链](docs/screenshots/web-software.png)

![自进化 A/B](docs/screenshots/web-evolution.png)

![链路分析](docs/screenshots/web-analysis.png)

### 3.2 效果验证口径（面试可直接讲）

**引用可溯源**：只把实际读过的页面/结构化 GitHub/arXiv 结果计为来源；Writer 强制 `[S#]`；`citation_check` 校验无效引用；评测 `citation_traceability` 单独一维；UI「引用溯源」把 `[S#]` 映射到 URL。

**算法优化 → 整体能力提升**：优化对象是编排策略（Playbook），不是模型权重。用 `src/demo/fixtures.py` 的 3 条 fixture 主题做受控 A/B：

| 版本 | workers | angles | require_citation | success | quality | coverage | citation |
|---|---|---|---|---|---|---|---|
| v0 baseline | 1 | 2 | false | 0.00 | 0.575 | 0.75 | 0.14 |
| v1 candidate | 3 | 3 | true | 1.00 | 0.946 | 0.92 | 1.00 |

决策：**PROMOTED**，score 0.259→0.976，cost x1.56。因果：angles 2→3 补齐第三类子问题；强制引用让 citation 0.14→1.00；3 workers 并行降低墙钟。

**需要数据集吗？** 需要。3 条 fixture 是 smoke test，只能证明闭环和方向；生产需要 100+ 查询、人工标注 gold sources、dev/test 切分、多 seed、Hit@10/MRR/NDCG、LLM-Judge + 人工抽检、在线 A/B。详见 [docs/design.md](docs/design.md) 的 **4.12.1 / 4.12.2 / 4.12.3**。

**实现方式**：`web/server.py` 为每次运行创建一个 `HarnessRuntime`，把 `EventBus` 的事件桥接到 SSE（`/api/runs/{id}/events`）；前端用 `EventSource` 消费并渲染。引擎代码没有为 UI 做任何特殊分支。

**Web API**：

| 方法 | 路径 | 作用 |
|---|---|---|
| `GET` | `/api/config` | 脱敏后的 Provider/tier/embedding 配置 + 示例主题 |
| `POST` | `/api/runs` | 创建调研/软件链运行，返回 `run_id` |
| `GET` | `/api/runs/{id}` | 查询状态、结果、事件数 |
| `GET` | `/api/runs/{id}/events` | SSE 事件流（支持重放） |
| `GET` | `/api/health` | 健康检查 |

---

## 4. 十个演示场景分别证明什么

| 场景 | 证明的技术点 | 通过判据（代码里可查） |
|---|---|---|
| `research` | Planner → 并行 Worker → Writer；A2A/MQ；引用校验；五件套评测 | 报告成功、来源 ≥2、工具调用 ≥4、无无效引用 |
| `routing` | 按问题难度选择 easy/medium/hard 模型（可接不同 Provider） | 三个难度都能命中，hard/planning 命中强模型 |
| `a2a` | 严格 JSON schema、`message_id` 幂等、心跳/失联 | 重复消息只执行 1 次、缺字段被拒、dead agent 被识别、心跳 >0 |
| `memory` | 短期原文 / 语义摘要 / FAISS 长期召回 | 发生压缩、long-term >0、近期消息逐字保留、召回有命中、上下文不超预算 |
| `loop` | 最大步数 / 重复模式 / token 预算三层闸 | 检测到 loop、步数受限、预算耗尽后强制收敛 |
| `recovery` | checkpoint 持久化、崩溃恢复 | 失败后 checkpoint 指向失败节点、resume 后跑完剩余节点 |
| `software` | 架构师-编码-审查-调优；审查回环；自研 Loop Graph | 审查先 fail 后 pass、coder 至少执行 2 轮、产物齐全 |
| `langgraph` | LangGraph 条件边 + checkpointer 对照实现 | 同一协作链在 LangGraph 下跑通、审查回环、产物齐全 |
| `baseline` | 单 Agent vs 多 Agent | 多 Agent 成功率与质量高于单 Agent |
| `evolution` | 评测→诊断→提案→A/B→晋级 | 候选版本成功率/质量提升且成本在阈值内，被持久化晋级 |

一次完整演示的典型输出（离线、确定性）：

```text
SUMMARY: 10/10 scenarios passed
  [PASS] 多 Agent 调研（Planner → 并行 Worker → Writer）
  [PASS] 模型路由：按问题难度选择 easy/medium/hard 模型
  [PASS] A2A 协议：消息幂等 / 严格 schema / 心跳失联
  [PASS] 多级记忆：短期原文 / 语义摘要 / FAISS 长期召回
  [PASS] ReAct 三层闸：最大步数 / 重复模式 / token 预算
  [PASS] 状态持久化与崩溃恢复（checkpoint + resume）
  [PASS] 架构师 → 编码 → 审查 → 调优（带审查回环）
  [PASS] LangGraph 编排后端（对照自研 WorkflowGraph）
  [PASS] 单 Agent vs 多 Agent 基线对比
  [PASS] 自进化：评测 → 诊断 → 提案 → A/B → 晋级/回滚
```

`evolution` 场景的一次真实离线结果：

```text
v0 baseline: success=0.00, quality=0.575, coverage=0.75, citation=0.14
diagnosis: plan_angles 2->3, require_citation False->True, workers 1->3
v1 candidate: success=1.00, quality=0.946, coverage=0.92, citation=1.00
decision: PROMOTED (cost x1.56, within the allowed guardrail)
```

这些数字来自 **3 条 fixture 主题的离线评测**，用于证明闭环有效，不是生产环境指标。

---

## 5. 架构

```text
                         ┌──────────────────────────────┐
                         │        HarnessRuntime         │
                         │ run_id / events / metrics     │
                         │ checkpointer / health / cost  │
                         └──────────────┬───────────────┘
                                        │
              ┌─────────────────────────┼─────────────────────────┐
              ▼                         ▼                         ▼
     ┌────────────────┐      ┌──────────────────┐      ┌──────────────────┐
     │   Planner      │      │  WorkflowGraph   │      │  SelfEvolution   │
     │ plan/route/agg │      │ nodes+edges+loops│      │ diagnose/propose │
     └───────┬────────┘      │ SQLite checkpoint│      │ A/B + promote    │
             │               └────────┬─────────┘      └──────────────────┘
             │ A2A JSON / MQ          │
   ┌─────────┴─────────┐              │
   ▼         ▼         ▼              ▼
Searcher  Searcher   Writer      Architect → Coder → Reviewer ──┐
   │         │         │              ▲                         │
   └────┬────┴────┬────┘              └───────── loop ──────────┘
        ▼         ▼                              │
   ToolRegistry (schema / permission / rate limit / audit)  ▼
        │                                    Tuner → artifacts
        ├── search / read_page / browser_*
        ├── http_request (host allowlist)
        ├── query_sqlite (read-only authorizer)
        └── code_exec (AST whitelist + subprocess)
```

### 研究链路

```text
topic
  → Planner 拆 3-5 个子问题
  → MessageBus 把 task_dispatch 投递到 worker mailbox
  → N 个 Searcher 并行 ReAct（search → read_page → 结论）
  → task_result 回到 Planner（幂等、超时重试、失联降级）
  → 结果去重/合并 → Writer 生成带 [S#] 的报告
  → 引用校验（无效引用回写 Writer 修复）
  → Evaluator 五件套评分 → 保存报告/轨迹/审计
```

### A2A 消息

```json
{
  "message_id": "msg_...",
  "msg_type": "task_dispatch | task_result | error | heartbeat",
  "sender": "planner",
  "receiver": "searcher_1",
  "payload": {"task_id": "q1", "question": "..."},
  "timestamp": 1710000000.0,
  "correlation_id": "corr_...",
  "reply_to": "msg_..."
}
```

- 严格 schema：缺字段 / 未知字段 / 非法类型直接拒收。
- JSON 序列化跨过队列边界，而不是传 Python dict。
- `message_id` 幂等：重复投递返回缓存结果，不重复执行、不重复扣费。
- 心跳：Agent 定期发布 heartbeat；超时标记 dead，Planner 重派或降级。

---

## 6. 核心机制

### 6.1 ReAct 三层闸

```text
for step in range(max_steps):
    context = memory.get_messages()      # 超预算先压缩
    response = llm.chat(context, tools)
    if no tool_calls: return final
    for call in tool_calls:
        if (tool, args) repeated > repeat_limit:
            inject "[LOOP DETECTED]" observation; skip execution
        else:
            result = tool_registry.execute(...)   # schema/permission/rate limit/audit
    if hard loop or token budget exhausted:
        force final answer without tools
```

三层闸全部是确定性代码，不依赖模型“自觉”：

1. 最大步数；
2. 重复模式检测（同一工具 + 同一参数）；
3. token 预算 + 动态上下文截断。

### 6.2 多级记忆

| 层 | 存法 | 保留策略 | 用途 |
|---|---|---|---|
| 短期 | 会话滑动窗口 | 最近逐字精确 | 当前任务的指令与工具结果 |
| 语义 | 摘要 | 有损压缩 | 中间历史，控制上下文长度 |
| 长期 | FAISS `IndexFlatIP` + id 关联 | 按需召回 | 翻旧账、复用历史案例 |

压缩时不会拆开 `assistant(tool_calls) + tool` 组，否则下一次 OpenAI 调用非法；最近的指令和工具结果永远保留原文。

### 6.3 工具治理

- `@tool` 装饰器从函数签名生成 JSON Schema；
- 执行前：schema 校验 → 权限白名单 → 限流 → 熔断检查；
- 执行后：结果规范化 → 截断 → 审计落盘；
- 失败时把错误作为 observation 回填给模型，让 ReAct 换策略；
- 危险工具（`code_exec` / 写文件 / SQL）必须显式授权，`*` 不会放行。

检索侧现在有三类真实来源：

- `search`：Tavily / DuckDuckGo，支持 `include_domains`（如 `["github.com"]`）；
- `github_search`：GitHub Search API，返回仓库、star、语言、更新时间；
- `arxiv_search`：arXiv Atom API，返回论文标题、作者、摘要、arXiv 链接。

### 6.4 按难度路由模型（可跨 Provider）

`ModelRouter` 是确定性分类器：按长度、复杂信号（设计/架构/权衡/证明/编排/幂等/一致性…）、简单信号、问句数量、技术信号打分，映射到 easy/medium/hard。

每个 tier 可以配置**完全不同的 API**：

```yaml
llm:
  provider: deepseek
  tiers:
    easy:
      provider: deepseek
      base_url: https://api.deepseek.com/v1
      api_key: "${DEEPSEEK_API_KEY}"
      model: deepseek-flash
    medium:
      provider: deepseek
      model: deepseek-flash
    hard:
      provider: deepseek
      model: deepseek-v4-pro
      tool_model: deepseek-v4-pro   # 显式指定工具型模型；不同 Provider 可按需拆分
```

`RoutingLLM` 按 tier 选择对应的 `base_url/api_key/model` 客户端；Planner/Writer 走 plan/write 模型，Searcher 等工具型 Agent 走 `tool_model`。也可以 easy 用 DeepSeek、hard 用 OpenAI，互不影响。

### 6.5 Workflow / Loop Graph

自研 `WorkflowGraph` 与 LangGraph 的核心概念一一对应：

| 自研 | LangGraph |
|---|---|
| `add_node` / `add_edge` | `StateGraph.add_node` / `add_edge` |
| `condition` 边 | `add_conditional_edges` |
| `max_visits` 限制环 | `recursion_limit` |
| `Checkpointer`（SQLite） | checkpointer（如 `MemorySaver` / SQLite saver） |
| `resume(run_id)` | 从 thread checkpoint 恢复 |

软件链：`architect → coder → review → (issues ? coder : tuner) → tuner → END`。审查不通过会回到 coder，最多 `max_loop_iterations` 轮，超过则降级到 tuner 并保留失败原因。

### 6.6 自进化

```text
run suite → evaluate (5 metrics)
          → diagnose (coverage/citation/loop/cost/latency)
          → propose Playbook vN+1 (policy knobs + lessons)
          → A/B run suite
          → decide: promote if score↑ and cost within guardrail, else rollback
          → persist playbook.json (current + history)
```

Playbook 是**策略**而不是代码：worker 数、规划角度数、ReAct 步数、重复阈值、检索条数、是否强制引用、经验教训。所有变更都有 changelog、parent version 和 A/B 证据，不做“模型自己改自己代码”。

### 6.7 稳定性治理

| 风险 | 兜底 |
|---|---|
| 幻觉 | `[S#]` 引用校验、无来源数字断言标记、四维质量分 |
| 工具误调用 | schema 校验、权限白名单、危险工具显式授权 |
| 死循环 | 最大步数、重复模式、token 预算 |
| 任务失败 | 工具重试/降级、节点重试、检查点恢复 |
| 成本失控 | 搜索缓存、token/cost 预算、按 Agent 分配 |
| 延迟 | 并行 worker、超时、快速失败 |
| 权限 | 每 Agent 工具矩阵、审计 JSONL、SQLite 只读 authorizer |
| 成功率 | 单/多基线、五件套评测、自进化 A/B |

---

## 7. 真实模式（默认 DeepSeek）

把 Key 贴到项目根目录的 `.env`（已被 `.gitignore` 忽略）：

```dotenv
DEEPSEEK_API_KEY=sk-你的DeepSeekKey
TAVILY_API_KEY=tvly-你的TavilyKey
```

```bash
# 1. 检查检索源（不调用 LLM）
python -m src.main --check-sources

# 2. 检查各难度层级的 LLM（会发极小请求）
python -m src.main --check-llm

# 3. 真实调研
python -m src.main "RAG 技术最新进展" --architecture mq --workers 3

# 软件协作链
python -m src.main --software "实现告警分析函数，统计 CPU 超阈值次数并按设备聚合"

# 用 LangGraph 后端
python -m src.main --software "..." --langgraph

# 恢复某个软件运行
python -m src.main --software "..." --resume <run_id> --output <原输出目录>

# 使用自进化产出的 playbook
python -m src.main "RAG 技术最新进展" --playbook output/.../playbook.json
```

真实模式下的组件：

- LLM：默认 DeepSeek（OpenAI 兼容 `AsyncOpenAI` + `base_url`），`config.yaml` 可切回 OpenAI；
- 分层模型：easy/medium = `deepseek-flash`；hard/高级调研 = `deepseek-v4-pro`（工具调用也用 pro）。不需要智谱 Key；
- 搜索：Tavily HTTP API、GitHub Search API、arXiv Atom API；DuckDuckGo（`ddgs`）在部分网络会被屏蔽；
- Embedding：默认 `local`（DeepSeek 不提供 embedding），需要更好语义召回时配置 OpenAI 兼容 embedding 端点；
- 浏览器：Playwright（已安装 Chromium）；
- 数据库：SQLite 演示业务库，只读连接 + authorizer；
- 外部 API：host allowlist + GET/POST。

> 当前机器实测：
> - 现有 Key 实际是有效的 **DeepSeek** Key（`/v1/models` 返回 200），可用模型为 `deepseek-flash` 与 `deepseek-v4-pro`，两者都支持 function calling。
> - `--check-llm` 四个层级全部通过：default/easy/medium = `deepseek-flash`，hard = `deepseek-v4-pro`。
> - `--check-env` 会打印 `.env` 的绝对路径和 Key 是否已配置（不显示值）。
> - 真实 Searcher 用 `deepseek-flash` + `github_search` + `arxiv_search` + `browser_open` 跑通，5 步约 14k tokens，输出 6 条带 URL 的结论。
> - Tavily、GitHub、arXiv 均可用（网络偶发 ConnectError，`--check-sources` 已带 3 次重试）；OpenAI 端点在该网络下连接超时，原有 `OPENAI_API_KEY` 直接打 OpenAI 会 401，因此默认走 DeepSeek。
> - 新增的 SiliconFlow Key 本身有效，但账户返回 **402 balance insufficient**，所有模型（含 BGE-M3）都无法调用；已准备 [config.siliconflow.yaml](config.siliconflow.yaml)，充值后可直接切换。
> - 真实 Key 已从 `.env.example` 迁移到 `.env`（gitignored）；不要再把 Key 写进 `.env.example`。

### 7.1 默认 DeepSeek（hard 用 v4-pro）+ embedding 方案

**Key 到底贴哪里**：贴到项目根目录的 `.env`，不是 `.env.example`。`.env` 是隐藏文件；在项目目录运行：

```bash
python -m src.main --check-env    # 打印 .env 绝对路径 + 哪些 Key 已配置
notepad .env                      # 直接打开编辑；或 VS Code 里 Ctrl+P 输入 .env
```

默认只需要：

```dotenv
DEEPSEEK_API_KEY=...
TAVILY_API_KEY=...        # 可选，实时搜索
```

- easy/medium：DeepSeek `deepseek-flash`
- hard/高级调研：DeepSeek `deepseek-v4-pro`（工具调用也用 pro）
- 不需要智谱 Key；`config.free.yaml` 才是智谱免费方案

| 用途 | 服务 | 模型 | Key | 说明 |
|---|---|---|---|---|
| easy/medium | DeepSeek | `deepseek-flash` | `DEEPSEEK_API_KEY` | 默认，便宜稳定 |
| hard/高级调研 | DeepSeek | `deepseek-v4-pro` | `DEEPSEEK_API_KEY` | 默认 |
| Embedding（免费） | Jina | `jina-embeddings-v3` | `EMBEDDING_API_KEY` | 免费 10M tokens 一次性，无需实名 |
| Embedding（免费） | 硅基流动 | `BAAI/bge-m3` | `EMBEDDING_API_KEY` | 免费，但需实名认证 |
| Embedding（零 Key） | 本地 | 哈希向量 | 无 | `provider: local`，质量仅供演示 |
| 可选免费 Chat | 智谱 | `glm-4-flash/4.5-flash` | `ZHIPU_API_KEY` | 仅 `config.free.yaml` 使用 |

**方案 A：Jina 免费 embedding（推荐，不想实名）**

1. 打开 https://jina.ai/ 注册，拿 API Key（无需实名）；
2. `.env` 填 `EMBEDDING_API_KEY=...`；
3. 配置：
   ```yaml
   embedding:
     provider: openai
     base_url: "https://api.jina.ai/v1"
     api_key: "${EMBEDDING_API_KEY}"
     model: "jina-embeddings-v3"
     send_dimensions: false
   ```
   免费额度约 10M tokens 一次性；限额以控制台为准。

**方案 B：硅基流动 BGE-M3（免费但要实名）**

1. 打开 https://cloud.siliconflow.cn/ ，注册并实名认证；
2. 创建 API Key，填 `EMBEDDING_API_KEY`；
3. 配置：
   ```yaml
   embedding:
     provider: openai
     base_url: "https://api.siliconflow.cn/v1"
     api_key: "${EMBEDDING_API_KEY}"
     model: "BAAI/bge-m3"
     dim: 1024
     send_dimensions: false
   ```
   免费模型只在 `.cn` 站点；国内站 Key 配国际站 `.com` 地址会 401。

**方案 C：零 Key 本地**

```yaml
embedding:
  provider: local
  dim: 256
```

其他可选的免费/试用 Chat Provider：

| Provider | 免费模型 | OpenAI 兼容 base_url | 备注 |
|---|---|---|---|
| Google Gemini | Gemini Flash 系列 | `https://generativelanguage.googleapis.com/v1beta/openai/` | 免费额度 + embedding；部分地区/网络不可用，免费层数据可能用于训练 |
| Groq | Llama 3.3 70B / GPT-OSS-120B | `https://api.groq.com/openai/v1` | 速度极快；手机验证、RPM/RPD 限制 |
| OpenRouter | 多个 `:free` 模型 | `https://openrouter.ai/api/v1` | 一个 Key 多模型；免费额度约 50 RPD |
| Cerebras | Qwen3 / GPT-OSS | `https://api.cerebras.ai/v1` | 速度快；现在多为试用额度 |

免费层通常有速率/每日限额，且可能使用数据改进服务；生产/隐私场景建议用 DeepSeek 或自建。所有 URL/限额以各平台当前文档为准。

### 7.2 SiliconFlow 方案（模型已选好，等待余额）

已按你的 Key 实测并选好模型，写入 [config.siliconflow.yaml](config.siliconflow.yaml)：

| 用途 | 模型 |
|---|---|
| easy/medium | `deepseek-ai/DeepSeek-V4.1-Flash` |
| hard/高级调研 | `deepseek-ai/DeepSeek-V4-Pro` |
| embedding | `BAAI/bge-m3`（1024 维） |

```bash
# 充值后（https://cloud.siliconflow.cn/）
python -m src.main "RAG 技术最新进展" --config config.siliconflow.yaml
```

当前 SiliconFlow 账户余额不足（402），所以默认仍用 DeepSeek；`config.siliconflow.yaml` 已就绪。

---

## 8. 目录结构

```text
multi-agent-researcher/
├── run_demo.py                 # 一键演示（10 个场景）
├── run_web.py                  # Web 演示入口
├── web/
│   ├── server.py               # FastAPI + SSE
│   └── static/                 # index.html / styles.css / app.js
├── src/
│   ├── main.py                 # 真实模式 CLI
│   ├── config.py               # 配置 / 模式 / 权限矩阵
│   ├── core/
│   │   ├── protocol.py         # A2A 严格 JSON / 幂等 / 心跳
│   │   ├── bus.py              # 异步消息队列 / mailbox / request-reply
│   │   ├── agent.py            # BaseAgent / ReAct 三层闸
│   │   ├── planner.py          # 任务拆解 / 并行分派 / 结果合并
│   │   ├── memory.py           # 三级记忆 / FAISS / 上下文压缩
│   │   ├── tools.py            # 工具注册 / schema / 权限 / 限流 / 审计
│   │   └── evolution.py        # 自进化 Playbook
│   ├── agents/                 # Planner 之外的 8 个 Agent
│   ├── tools/                  # search / github / arxiv / read / browser / code / db / api
│   ├── runtime/
│   │   ├── harness.py          # 组合根 / 运行生命周期
│   │   ├── graph.py            # Workflow / Loop Graph
│   │   ├── checkpoint.py       # SQLite + JSON checkpoint
│   │   ├── langgraph_backend.py# 可选 LangGraph 后端
│   │   ├── model_router.py     # 难度分类 + 分层模型选择
│   │   ├── llm.py              # DeepSeek/OpenAI/Mock + RoutingLLM
│   │   ├── events.py           # 事件总线 / trace / metrics
│   │   └── monitor.py          # 健康快照
│   ├── evaluation/             # 五件套评测 / heuristic+LLM judge
│   └── demo/                   # fixtures / mocks / scenarios
├── tests/                      # 45 个确定性测试
├── docs/
│   ├── design.md               # 完整算法、调用时机与设计思路
│   ├── function_reference.md   # 自动生成的全函数签名/docstring 索引
│   ├── architecture.md         # 架构设计
│   ├── interview.md            # 面试讲解与追问
│   └── screenshots/            # Web 演示截图
├── config.yaml                 # 默认 DeepSeek 配置
├── config.free.yaml            # 免费方案：智谱 GLM + 智谱 embedding-3
├── config.siliconflow.yaml     # SiliconFlow 方案（V4.1-Flash/V4-Pro + BGE-M3）
├── environment.yml
├── requirements.txt
└── README.md
```

---

## 9. 测试

```bash
conda activate ma-researcher
pytest
```

覆盖：

- A2A schema / 幂等 / 心跳；
- 消息队列重复执行、失联检测；
- 工具 schema / 权限 / 限流 / 审计；
- code_exec AST 白名单与子进程隔离；
- SQLite 只读 authorizer、文件路径穿越；
- 三级记忆压缩与召回；
- ReAct 循环检测与 token 预算；
- WorkflowGraph 环上限与 checkpoint resume；
- 自进化诊断/提案/决策；
- 难度路由（easy/medium/hard、tier tool_model、RoutingLLM 分发）；
- GitHub/arXiv 解析与离线域名过滤；
- 离线研究链路与软件协作链端到端。

当前结果：`45 passed`。

---

## 10. 诚实边界

- **离线模式是演示/测试夹具**，不是真实模型能力；所有真实路径都保留，但需要 API Key 和网络。
- **OpenAI 端点在本机不可用**：原有 `OPENAI_API_KEY` 返回 401，且 `api.openai.com` 连接超时；DeepSeek 端点可达，所以默认切到 DeepSeek。换网络或换 Key 后可在 `config.yaml` 切回 `provider: openai`。
- 本账号可用的 DeepSeek 模型是 `deepseek-flash` 与 `deepseek-v4-pro`（实测两者都支持 function calling）；`tool_model` 仍保留为显式控制项，便于换 Provider 时隔离“工具兼容性”。
- **Embedding**：默认 `local`（零 Key，演示级）；免费可选 Jina（10M 一次性，无需实名）或硅基流动 BGE-M3（需实名）；如果有智谱 Key，也可以用 `embedding-3`（¥0.5/M tokens）。
- **免费层有限制**：智谱 GLM-4-Flash/4.5-Flash 在高峰可能 429；Jina/SiliconFlow 免费额度有限；Gemini 免费层在部分地区不可用且可能用数据改进服务；OpenRouter 免费额度约 50 RPD。免费模型适合演示/低并发，不适合直接承载生产流量。
- 当前环境的 DuckDuckGo 直连会超时（网络策略导致），所以真实搜索建议使用 Tavily Key；GitHub/arXiv API 与 Playwright 浏览器自动化已在本机实测通过。
- **SQLite 演示库**是业务系统的替身，用于证明只读权限与参数化查询边界，不代表企业数据规模。
- **自进化只改策略，不改代码**；A/B 使用小型 fixture 套件，生产上需要更大评测集和在线反馈。
- **LangGraph 后端使用 MemorySaver**（进程内）做对照；持久化恢复由自研 `WorkflowGraph + SQLite Checkpointer` 负责。
- **code_exec 不是强安全沙箱**，而是“LLM 代码 + 确定性 AST 白名单 + 子进程 + 超时”的工程护栏；对抗恶意用户需要容器/VM 级隔离。
- 没有企业级可观测平台；项目提供事件流、JSONL trace、metrics 快照和审计日志，足以演示排障思路。

---

## 11. License

MIT
