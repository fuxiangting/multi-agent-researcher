# 面试深挖指南：多 Agent 调研系统 + Harness

> 对应 `bigtech-deep-interview` 的「04 · Multi-Agent 调研系统」，并补上 Harness 工程、自进化、记忆、工作流/Loop Graph、稳定性治理。
>
> 讲法原则：先给锚点，被追问再展开；每个结论后面跟一个工程细节；不把 demo 吹成生产系统。

---

## 一、30 秒锚点

> 我用 Python 从零写了一个多 Agent 调研系统：Planner 拆任务，多个 Searcher 并行检索，Writer 汇总成带引用报告。演进到第三代用消息队列 + A2A 协议解耦，消息带幂等和心跳；后来又补了 Harness 工程——三级记忆、工具权限、检查点恢复、五件套评测，以及“评测→诊断→A/B→晋级”的自进化闭环。

如果面试官只给 30 秒，到这里停；不要主动展开。

---

## 二、2 分钟讲述

**背景**

单 Agent 做调研，工具一多（20+）Prompt 维护崩溃、上下文爆炸，而且搜索、阅读、写作混在一个上下文里，出错难归因。所以拆成 Planner / Searcher / Writer：Planner 拆子问题，Searcher 做 Agentic Search，Writer 负责结构化与引用。

**三代演进（被问题逼出来的）**

1. 单 Agent + 多工具 → 上下文爆炸；
2. Planner 直接调用 Worker → 耦合重、超时传导、通信混乱；
3. 消息队列 + A2A：Planner 发 `task_dispatch`，Worker 回 `task_result`；消息是严格 JSON，带 `message_id` 幂等和心跳；一个 Worker 挂了不会拖垮整个系统。

**A2A 协议**

四类消息：任务下发、结果返回、错误、心跳。必填字段缺一个直接拒收；`message_id` 去重保证同一意图只执行一次，重试不重复扣费；心跳超时把 Agent 标记 dead，Planner 重派或降级。

**可靠性**

ReAct 三层闸全部是确定性代码：最大步数、重复模式检测（同一工具同一参数）、token 预算；不指望模型自觉。工具层做 schema 校验、权限白名单、限流、熔断、审计；失败作为 observation 回填，让模型换策略。

**结果**

离线 3 条 fixture 主题的评测里，v0 策略成功率 0、coverage 0.75、citation 0.14；自进化提出 v1（3 个规划角度 + 强制引用 + 3 worker），成功率 1.0、coverage 0.92、citation 1.0，成本 x1.56，在阈值内晋级。这些是演示夹具上的数字，不是生产指标。

---

## 三、5 分钟深挖

在 2 分钟基础上按顺序展开，每块一句话结论 + 一个实现细节：

1. **为什么拆多 Agent**：职责能独立描述、上下文能隔离才值得拆；否则通信成本吃掉分工收益。
2. **A2A**：标准化 JSON + 四类消息 + 幂等 + 心跳；JSON 跨队列边界，不是传 dict。
3. **ReAct 三层闸**：步数、重复模式、token 预算；强制收敛走 `_force_final()`。
4. **三级记忆**：短期原文、语义摘要、FAISS 长期；压缩不拆 tool_calls 组。
5. **工具治理**：装饰器 + schema + 权限 + 限流 + 审计；危险工具显式授权。
6. **Harness**：run-scoped 事件、trace、metrics、checkpoint；节点失败可 resume。
7. **Workflow / Loop Graph**：架构师→编码→审查→调优；审查不过回环 coder，超限降级 tuner。
8. **自进化**：只改 Playbook 策略，不改代码；A/B 通过才晋级，否则回滚。
9. **稳定性治理**：幻觉、误调用、失败率、成本、延迟、权限、成功率分别有兜底。
10. **边界**：离线是夹具；code_exec 不是强沙箱；LangGraph 后端是可选对照。

---

## 四、高频追问与回答

### Q1：为什么从单 Agent 演进到多 Agent？拆分的边界是什么？

**结论**：边界 = 职责能否独立描述、上下文能否隔离。单 Agent 的问题是工具一多 Prompt 维护崩溃、上下文爆炸；拆完每个 Worker 的 Prompt 更短、上下文更干净、可横向扩展。

**实现**：`single / direct / mq` 三种架构共用同一套评测；`SoloResearchAgent` 是单 Agent 基线，`Planner._research_mq` 是最终形态。

**诚实**：拆分不是越多越好，通信开销和调试难度会上升；问题会出现在消息链路而不是函数调用栈。

### Q2：A2A 消息协议具体怎么设计？幂等怎么实现？

**结论**：类型 + 消息 ID + sender/receiver + payload + timestamp；四类消息；缺字段/未知字段/非法类型直接拒收。

**实现**：
- `A2AMessage.from_json()` 严格校验；
- `IdempotencyStore.begin(message_id)` 返回 `new / inflight / done`；
- `done` 直接返回缓存，`inflight` 等待原执行；
- 结果持久化到 SQLite，进程重启后仍能去重；
- 演示：同一 `message_id` 发两次，Worker 只执行 1 次。

**真实踩坑**：最开始用 dict 直传，进程内没问题，一跨进程各种隐错；改 JSON 序列化才稳定。

### Q3：心跳怎么检测失联？检测到之后怎么办？

**结论**：Agent 定期发 heartbeat；monitor 记录 `last_seen`，超时标记 dead；Planner 在分派前检查 alive，死了就换 worker 或降级。

**实现**：`HeartbeatMonitor.register/touch/check`；`MessageBus` 的 heartbeat 不进入 mailbox，只刷新 liveness；演示里 `worker_dead` 不启动心跳循环，0.8s 后出现在 `dead_agents()`。

### Q4：ReAct 死循环怎么检测？为什么用确定性代码？

**结论**：三层闸——最大步数、同一 `(tool, canonical_args)` 重复超过阈值、token 预算；全部代码实现，不依赖模型自觉。

**实现**：`BaseAgent.run_react` 维护 `repeat_counts`；超限注入 `[LOOP DETECTED]` 并跳过执行；硬循环/预算耗尽调用 `_force_final()`，禁用 tools，要求基于已有信息收敛。

**真实经过**：调死循环是看日志发现它一直搜同一个词，才加的重复模式检测——不是一开始就想到的。

### Q5：上下文超限怎么处理？

**结论**：三级记忆：最近原文、中间摘要、最老向量化进 FAISS；压缩不拆 `assistant(tool_calls) + tool` 组。

**实现**：`LayeredMemory.compact()` 按 token 切分，保留最近组；老消息摘要进 `semantic`，原文进 `long_term`；`get_messages()` 再做硬预算裁剪。演示里 26 条消息从 2187 token 压到 601，近期消息逐字保留，FAISS 召回有命中。

**诚实**：摘要是有损的，所以只用于中间层；最近指令和工具结果永远保留原文。

### Q6：Worker 并行，结果怎么合并？重复信息怎么办？

**结论**：消息层 `message_id` 幂等防“同一任务执行两次”；结果层按 task_id 去重、保留 confidence 更高的；来源按 URL canonicalize；Writer 只引用实际 read 的页面。

**实现**：`Planner._compose()` 的 `deduped`；`_canonical_sources()` 重编号 `S1..Sn`；`BaseAgent._collect_sources()` 只收 `read_page/browser_*`，不把搜索 snippet 当来源。

### Q7：为什么不用 LangGraph / 现成框架，要从零写？

**结论**：学习目的 vs 交付目的。从零写一遍才知道框架解决了什么问题；后来也提供了 LangGraph 后端做对照。

**实现**：自研 `WorkflowGraph`（节点/条件边/环/max_visits/SQLite checkpoint）；`langgraph_backend.py` 用 `StateGraph + add_conditional_edges + MemorySaver` 重写同一条软件链，演示 `langgraph` 场景。

**一句话**：框架解决“用什么”，我的项目解决“怎么组织、怎么让它可靠”。

### Q8：自研 A2A 和 Google A2A 标准什么关系？

**结论**：借鉴思路的轻量 JSON 协议，不是标准实现。场景只需要任务下发/结果/错误/心跳四类消息，标准协议对单机项目过重。

**态度**：主动说清是简化版，不碰瓷标准；价值在“标准化消息 + 幂等 + 心跳”这套机制解决了解耦问题。

### Q9：自进化会不会失控？

**结论**：只改策略，不改代码；有评测、有 A/B、有成本阈值、有回滚。

**实现**：`Playbook` 版本化（workers/plan_angles/max_steps/require_citation/lessons/changelog/parent）；`diagnose → propose → A/B → decide`；只有 `0.55*success + 0.45*quality` 提升 ≥0.02、成本增幅在阈值内、成功率不下降才 `promote`；否则 `reject` 保留当前版本。所有历史写入 `playbook.json`。

### Q10：怎么降低幻觉？

**结论**：三层：检索证据、引用校验、质量评测。

**实现**：
- 只把实际 read 的页面作为来源；
- 报告每个事实性结论要求 `[S#]`；
- `citation_check` 检查无效引用与无来源数字断言；
- 无效引用触发一次 Writer repair；
- 评测四维里 citation_traceability 占 0.30；
- 信息不足必须写“证据不足”。

**诚实**：不能根除幻觉，只能让“没有证据的断言”更容易被发现。

### Q11：工具怎么防止误调用/越权？

**结论**：LLM 只做判断，代码管确定性。

**实现**：
- `@tool` 从签名生成 JSON Schema；未知字段/类型错误直接拒；
- 权限矩阵按 Agent 配置；危险工具（code_exec/写文件/DB）必须显式授权，`*` 不放行；
- 限流、连续失败熔断、retry/fallback、JSONL 审计；
- 失败作为 observation 回填，让模型换策略；
- SQLite 只读 URI + authorizer；文件路径防穿越；code_exec AST 白名单 + 子进程。

### Q12：怎么评测？指标口径是什么？

**结论**：五件套：完成率、质量、工具有效率、效率、稳定性；单/多基线对比。

**实现**：
- 质量四维：coverage / relevance / citation / structure，加权 0.35/0.20/0.30/0.15；
- coverage 只统计证据正文，剔除标题、问题标签、参考列表，避免“问题本身带关键词”把分数抬高；
- 工具有效率 = 1 - (失败+拒绝+非法)/总调用；
- 效率：tokens/cost/wall/LLM calls/tool calls；
- 稳定性：loop/max_steps/retry/denied/invalid/budget/dead/citation error；
- 基线：`single` vs `mq` 用同一 fixture 套件。

**诚实话术**：这是小型 fixture 套件上的相对比较，不是生产 A/B；但口径和代码都在，能复现。

### Q13：Agent 稳定性治理具体做了什么？

| 风险 | 兜底 |
|---|---|
| 幻觉 | 引用校验、无来源数字标记、四维质量分 |
| 误调用 | schema、权限、危险工具显式授权 |
| 死循环 | 步数、重复模式、token 预算 |
| 任务失败 | retry/fallback、心跳重派、checkpoint resume |
| 成本 | 搜索缓存、token/cost 预算、按 Agent 分配 |
| 延迟 | 并行 worker、超时、快速失败 |
| 权限 | 工具矩阵、审计、只读 DB、路径防穿越 |
| 成功率 | 五件套评测、单/多基线、自进化 A/B |

### Q14：崩溃恢复怎么验证？

**结论**：每个图节点前保存 checkpoint，失败节点保存 `next_node=current`；`resume` 从该节点继续，不重跑已完成节点。

**实现/演示**：`recovery` 场景让 node_b 第一次抛异常；checkpoint 指向 b；外部修复后 `run(resume=True)`，历史为 `a → b → c`。SQLite 表 `runs/checkpoints` + JSONL trace。

### Q15：架构师-编码-审查-调优链怎么协作？

**结论**：Architect 写 `design.md`；Coder 实现 `solution.py` 并自测；Reviewer 实际 `code_exec` 跑边界测试，输出 JSON verdict；不过则回到 Coder，超限降级 Tuner；通过则 Tuner 写 `solution_optimized.py` 并复跑。

**实现**：`WorkflowGraph` 条件边 + `max_visits`；Reviewer 的 verdict 由真实测试输出决定，不是脚本写死；演示历史 `architect → coder → review → coder → review → tuner`。

### Q16：单 Agent 到底差在哪？你的基线公平吗？

**结论**：同一 fixture、同一模型（离线同一 Mock），单 Agent 只有 4 步、一个上下文；多 Agent 3 个 worker 并行、每个子问题独立上下文。

**演示结果**：single success 0.00 / quality 0.509；multi_mq success 1.00 / quality 0.925。单 Agent 的 citation 只有 0.30，因为上下文和步数受限，只读了一个来源。

**诚实**：这是机制对比，不是模型能力对比；真实模型下差距可能变小，但“上下文隔离 + 并行”收益仍在。

### Q17：成本和延迟怎么算？

**实现**：
- `LLMResponse` 带 prompt/completion tokens 和按价格估算的 cost；
- `MetricsCollector` 聚合 tokens/cost/wall/avg latency；
- `TokenBudget` 每任务上限，`CostBudget` 全局上限；
- 搜索缓存（LRU + TTL）避免重复检索；
- Planner 强模型、Worker 便宜模型（配置项）；
- 并行 worker 降低墙钟时间。

**诚实**：离线 mock 的成本是估算值；真实成本取决于模型价格和 token 用量。

### Q18：能不能接 DeepSeek？不同难度能不能走不同 API？

**结论**：可以。DeepSeek 是 OpenAI 兼容接口，项目把它做成「按难度分层 + 每层独立 Provider」。

**实现**：
- `LLMSettings.tiers`：easy/medium/hard 各自配置 `provider / base_url / api_key / model / tool_model`；
- `RoutingLLM` 按 `tier` 选择底层客户端；默认 easy/medium 走 `deepseek-flash`，hard/高级调研走 `deepseek-v4-pro`；
- `tier_active()` 做跨 Provider Key 隔离：未来换成智谱/OpenAI 时，缺少对应 Key 的 tier 自动回退默认 provider，不会误用别的 Key；
- `ModelRouter` 用确定性特征分类（长度、复杂词、简单词、问句数量、技术信号），不额外调用 LLM；
- 工具型 Agent 走 `tool_model`；当前账号的 DeepSeek 两个模型都支持工具调用；
- Planner/Writer 无工具调用，可以走更强的推理模型；
- `--check-env` 看 `.env` 路径/Key 状态，`--check-llm` 验证 default/easy/medium/hard 连通性。

**为什么这么做**：简单问题用便宜模型控制成本，复杂规划/综合用强模型；把“模型能力”和“工具兼容性”分开配置，避免一个 tier 的模型不支持 function calling 拖垮整条链路。

**本机验证**：现有 Key 实际是 DeepSeek Key，可用模型是 `deepseek-flash` / `deepseek-v4-pro`；`--check-llm` 四个层级全部通过；真实 Searcher 用 `deepseek-flash` + `github_search` / `arxiv_search` / `browser_open` 跑通，5 步约 14k tokens，输出 6 条带 URL 的结论。

### Q19：能不能查 GitHub、学术论文？

**结论**：可以，三条真实来源：
- `github_search`：GitHub Search API，返回仓库名、URL、star、语言、更新时间；未登录约 10 次/分钟，`GITHUB_TOKEN` 可提高限额；
- `arxiv_search`：arXiv Atom API，返回论文标题、作者、摘要、arXiv 链接；
- `search` 的 `include_domains`：Tavily 支持限定 `["github.com"]` / `["arxiv.org"]`，DuckDuckGo 会拼 `site:`。

**演示/验证**：`python -m src.main --check-sources` 会实际请求三类来源（不需要 LLM Key）。本机实测 Tavily、GitHub、arXiv 都返回 200。

---

### Q20：引用可溯源怎么体现？

**结论**：不是“报告里出现 URL”，而是“每个 `[S#]` 都能映射到一个真实来源，且来源是实际读过的”。

**链路**：
1. `BaseAgent._collect_sources` 只收集 `read_page/browser_*` 和结构化 `github_search/arxiv_search` 结果，不把普通搜索 snippet 当来源；
2. `Planner._canonical_sources` 按 URL 去重，编号 `S1..Sn`；
3. Writer prompt 只允许引用这些 `S#`，每个事实性结论后加 `[S#]`；
4. `citation_check` 检查无效引用 + “带数字但无引用”的断言；
5. 无效引用触发 Writer repair；仍失败记录 `citation_errors`；
6. Evaluator 的 `citation_traceability = 0.7 * valid_ref_ratio + 0.3 * source_links_ratio`，权重 0.30；
7. Web UI「引用溯源」面板列出每个 `[S#]` 的标题/URL/工具，并显示 `refs/invalid/links`。

**诚实**：引用只证明“有来源”，不证明来源正确；需要人工抽检和时效性复核。

### Q21：算法优化导致整体能力提升，怎么证明？需要数据集吗？

**结论**：需要数据集；本项目用 3 条 fixture 主题做受控 A/B，证明的是“闭环和方向”，不是生产泛化。

**优化对象**：不是模型权重，而是 Playbook 编排策略（workers、plan_angles、max_steps、require_citation、lessons）。

**实测（离线 3 主题）**：

| 版本 | workers | angles | require_citation | success | quality | coverage | citation |
|---|---|---|---|---|---|---|---|
| v0 | 1 | 2 | false | 0.00 | 0.575 | 0.75 | 0.14 |
| v1 | 3 | 3 | true | 1.00 | 0.946 | 0.92 | 1.00 |

决策 PROMOTED，score 0.259→0.976，cost x1.56。

**因果**：angles 2→3 补齐第三类子问题（coverage ↑）；强制引用让 citation 0.14→1.00；3 workers 并行降低墙钟；lessons 注入后续 prompt。

**生产怎么补**：
- 100+ 查询，人工标注 gold sources/subquestions；
- dev/test 切分，多 seed/多次运行，均值 + 置信区间；
- 检索 Hit@10/MRR/NDCG + 报告 LLM-Judge + 人工抽检；
- 在线 A/B + 成本/延迟 guardrail；不在 test 上调 prompt。

### Q22：面试怎么讲清工作流、输入输出、中间状态、传递信息？

**一句话**：输入 topic → Planner 产出 Plan JSON → A2A `task_dispatch` → Worker 返回 findings/sources → Writer 产出 `[S#]` 报告 → Evaluator 打分 → Evolution 改 Playbook。

**四张表**：

| 阶段 | 输入 | 输出 | 中间状态 | 传递信息 |
|---|---|---|---|---|
| Plan | topic | Plan JSON | 子问题/难度/model | `task_dispatch` payload |
| Worker | 子问题 | findings/sources | ReAct messages、tool observations、memory | `task_result` payload |
| Compose | findings/sources | report | canonical sources、citation errors | `[S#]` → URL |
| Evaluate | report/sources/metrics | EvalReport | quality/stability/efficiency | success/score |
| Evolve | eval reports | Playbook vN+1 | actions/changelog/lessons | A/B decision |

**做了什么 / 怎么做 / 怎么迭代 / 效果**：
- 做了什么：Planner/Worker/Writer + A2A + 三级记忆 + 工具治理 + 评测 + 自进化；
- 怎么做：确定性代码兜底（三层闸、schema、权限、checkpoint），事件/指标可观测；
- 怎么迭代：v0 → 诊断 → v1（angles/citation/workers）；
- 效果：success 0→1、quality 0.575→0.946、citation 0.14→1.00、cost x1.56。

**追问防守**：
- 数据集多大？→ fixture 3 主题 smoke test；生产 100+、dev/test、多 seed。
- 为什么不微调？→ 优化编排策略，模型不变；Playbook 可 A/B/回滚。
- 怎么避免过拟合？→ held-out 主题、多 seed、线上 A/B，不在 test 上调 prompt。

---

## 五、演示脚本（3 分钟版）

```bash
conda activate ma-researcher
python run_demo.py --scenario research    # 多 Agent 调研 + 引用 + 评测
python run_demo.py --scenario routing     # 按难度选择模型
python run_demo.py --scenario a2a         # 幂等/schema/心跳
python run_demo.py --scenario loop        # ReAct 三层闸
python run_demo.py --scenario memory      # 三级记忆 + FAISS
python run_demo.py --scenario software    # 架构师-编码-审查-调优
python run_demo.py --scenario recovery    # checkpoint 恢复
python run_demo.py --scenario evolution   # 自进化 A/B
```

演示时强调：

1. `research` 的输出里每个结论带 `[S#]`，评测里 citation=1.00；
2. `routing` 里 easy/medium/hard 分别命中不同模型；
3. `a2a` 里同一 `message_id` 只执行 1 次；
4. `loop` 里重复工具调用被代码拦截，不是靠 Prompt；
5. `memory` 里 2187 token 压到约 600，近期消息保留；
6. `software` 里 Reviewer 真的跑测试，第一次 fail、第二次 pass；
7. `recovery` 里失败节点的 checkpoint 与 resume；
8. `evolution` 里 v0→v1 的数字变化与成本阈值。

---

## 六、诚实边界（防穿帮）

- 个人项目没有企业级评测、完整兜底、私有化模型；项目是“机制可运行 + 数字可复现”，不是生产系统。
- 离线数字来自 3 条 fixture 主题，用于证明闭环，不代表真实模型效果。
- A2A 是简化版，不是 Google 标准；消息队列是单机 asyncio，不是分布式 MQ。
- `code_exec` 是工程护栏，不是强安全沙箱。
- 当前网络下 DuckDuckGo 直连会超时，真实搜索推荐 Tavily Key；GitHub/arXiv API 与 Playwright 浏览器自动化已实测通过。
- 当前机器的 OpenAI Key 返回 401 且 `api.openai.com` 连接超时；DeepSeek 端点可达，因此默认走 DeepSeek。换网络/Key 后可在 `config.yaml` 切回 OpenAI。
- 本账号可用的 DeepSeek 模型是 `deepseek-flash` 与 `deepseek-v4-pro`（两者都实测支持 function calling）；`tool_model` 用于换 Provider 时显式指定工具模型。
- Embedding 默认 `local`（零 Key）；免费可选 Jina（10M 一次性）或 SiliconFlow BGE-M3（需实名）；有智谱 Key 时可用 `embedding-3`（1024 维，¥0.5/M tokens）。
- LangGraph 后端用 MemorySaver 做对照；持久化恢复是自研 SQLite checkpointer。
- 自进化只改策略（Playbook），不改代码；A/B 套件小，生产需要更大评测集和在线反馈。
- 如果被追问企业级差距：可观测性、鉴权、多租户、跨机队列、灰度发布、真实用户反馈，这些是下一步。

---

## 七、被问倒时

1. 不编：说“这块我没有深入做过”；
2. 关联：补一个相关的你会的机制（例如被问分布式 MQ，就讲当前单机队列的边界和迁移到 Redis/Kafka 要改什么）；
3. 展示分析路径：先定义问题、再给取舍、最后说验证方式。

> 示例：“跨机消息队列我没在生产上做过。当前实现是单机 asyncio mailbox，换 Redis Streams 的话，幂等账本要跟着外置，心跳要靠 TTL/租约，消息顺序和重投要重新定义；这些是我下一步会补的。”
