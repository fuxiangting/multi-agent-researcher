# 函数索引（自动生成）

> 由 `python scripts/gen_function_reference.py` 从 `src/**/*.py` 的 AST + docstring 生成。
> 每条包含限定名、签名、行号与 docstring 首行；嵌套工具闭包也会列出。

## `src/__init__.py`

Self-Evolving Multi-Agent Research Harness.


## `src/agents/__init__.py`

Concrete agents.


## `src/agents/architect_agent.py`

Architect: turns a requirement into a design and an implementation plan.

### `class ArchitectAgent` — L14

Turns a requirement into a design and acceptance criteria.

- `ArchitectAgent.__init__(self, settings: Settings, llm: LLMClient, event_bus: EventBus, *, run_id: str='')` — L16: Initialize ArchitectAgent.
- `ArchitectAgent.system_prompt(self) -> str` — L29: Build the role-specific system prompt for this agent.
- `ArchitectAgent._register_tools(self) -> None` — L37: Register the tools this agent is allowed to use.


## `src/agents/coder_agent.py`

Coder: implements the architect's design and runs a smoke test.

### `class CoderAgent` — L16

Implements the design, writes solution.py and runs smoke tests.

- `CoderAgent.__init__(self, settings: Settings, llm: LLMClient, event_bus: EventBus, *, run_id: str='')` — L18: Initialize CoderAgent.
- `CoderAgent.system_prompt(self) -> str` — L31: Build the role-specific system prompt for this agent.
- `CoderAgent._register_tools(self) -> None` — L39: Register the tools this agent is allowed to use.


## `src/agents/reader_agent.py`

Reader agent: page reading and claim extraction.

### `class ReaderAgent` — L15

Reads pages and extracts grounded claims.

- `ReaderAgent.__init__(self, settings: Settings, llm: LLMClient, event_bus: EventBus, *, run_id: str='')` — L17: Initialize ReaderAgent.
- `ReaderAgent.system_prompt(self) -> str` — L30: Build the role-specific system prompt for this agent.
- `ReaderAgent._register_tools(self) -> None` — L38: Register the tools this agent is allowed to use.


## `src/agents/reviewer_agent.py`

Reviewer: inspect code/design and return a structured verdict.

### `class ReviewerAgent` — L20

Runs boundary tests and returns a structured review verdict.

- `ReviewerAgent.__init__(self, settings: Settings, llm: LLMClient, event_bus: EventBus, *, run_id: str='')` — L22: Initialize ReviewerAgent.
- `ReviewerAgent.system_prompt(self) -> str` — L35: Build the role-specific system prompt for this agent.
- `ReviewerAgent._register_tools(self) -> None` — L44: Register the tools this agent is allowed to use.
- `ReviewerAgent.parse_verdict(output: str) -> Dict[str, Any]` — L56: Parse verdict.


## `src/agents/searcher_agent.py`

Searcher worker: iterative Agentic Search (search -> read -> refine).

### `class SearcherAgent` — L20

Worker agent that performs iterative Agentic Search.

- `SearcherAgent.__init__(self, settings: Settings, llm: LLMClient, event_bus: EventBus, *, run_id: str='', name: str='searcher', heartbeat_enabled: bool=True)` — L22: Initialize SearcherAgent.
- `SearcherAgent.system_prompt(self) -> str` — L46: Build the role-specific system prompt for this agent.
- `SearcherAgent._register_tools(self) -> None` — L57: Register the tools this agent is allowed to use.
  - `SearcherAgent._register_tools.note_finding(claim: str, source_url: str, confidence: float=0.7) -> Dict[str, Any]` — L74: Record a grounded finding with its source URL.


## `src/agents/solo_agent.py`

Single-agent baseline: one context owns search, reading and writing.

### `class SoloResearchAgent` — L21

Single-agent baseline that owns search, reading and writing.

- `SoloResearchAgent.__init__(self, settings: Settings, llm: LLMClient, event_bus: EventBus, *, run_id: str='')` — L23: Initialize SoloResearchAgent.
- `SoloResearchAgent.system_prompt(self) -> str` — L36: Build the role-specific system prompt for this agent.
- `SoloResearchAgent._register_tools(self) -> None` — L44: Register the tools this agent is allowed to use.


## `src/agents/tuner_agent.py`

Tuner: apply review feedback and optimize the implementation.

### `class TunerAgent` — L16

Applies review feedback and writes an optimized implementation.

- `TunerAgent.__init__(self, settings: Settings, llm: LLMClient, event_bus: EventBus, *, run_id: str='')` — L18: Initialize TunerAgent.
- `TunerAgent.system_prompt(self) -> str` — L31: Build the role-specific system prompt for this agent.
- `TunerAgent._register_tools(self) -> None` — L39: Register the tools this agent is allowed to use.


## `src/agents/writer_agent.py`

Writer: composes the final report from grounded findings.

### `class WriterAgent` — L21

Composes a cited report from findings and sources.

- `WriterAgent.__init__(self, settings: Settings, llm: LLMClient, event_bus: EventBus, *, run_id: str='')` — L23: Initialize WriterAgent.
- `WriterAgent.system_prompt(self) -> str` — L36: Build the role-specific system prompt for this agent.
- `WriterAgent._register_tools(self) -> None` — L52: Register the tools this agent is allowed to use.
  - `WriterAgent._register_tools.save_report(filename: str, content: str) -> Dict[str, Any]` — L58: Persist report.
- `WriterAgent.compose(self, writer_input: Dict[str, Any], *, repair: bool=False) -> str` — L68: Compose the final report from findings and sources.


## `src/config.py`

Configuration loading and runtime settings.

- `_env(name: str, default: str='') -> str` — L30: Read an environment variable with a default.
- `_load_dotenv(path: Path) -> None` — L35: Load ``KEY=value`` lines from a project-root ``.env`` if present.
- `_expand(value: Any) -> Any` — L61: Expand a ${ENV_VAR} placeholder.
### `class TierSettings` — L69

Provider/model overrides for one difficulty tier.


### `class LLMSettings` — L90

Configuration for LLMSettings.

- `LLMSettings.tier_active(self, tier: str) -> bool` — L116: A tier is usable only when its provider has a real key.
- `LLMSettings.model_for_tier(self, tier: str, kind: str='question') -> str` — L130: Model for tier.
- `LLMSettings.provider_for_tier(self, tier: str) -> str` — L144: Provider for tier.

### `class EmbeddingSettings` — L151

Configuration for EmbeddingSettings.


### `class SearchSettings` — L164

Configuration for SearchSettings.


### `class MemorySettings` — L176

Configuration for MemorySettings.


### `class HarnessSettings` — L187

Configuration for HarnessSettings.


### `class Settings` — L208

Configuration for Settings.

- `Settings.resolved_mode(self) -> str` — L223: Resolved mode.
- `Settings.offline(self) -> bool` — L232: Offline.
- `Settings.ensure_dirs(self) -> None` — L236: Ensure dirs.
- `Settings.to_dict(self) -> Dict[str, Any]` — L246: Convert to dict.

- `_merge_dataclass(obj: Any, data: Dict[str, Any]) -> None` — L279: Copy known YAML keys onto a dataclass instance.
- `load_settings(path: Optional[str]=None, overrides: Optional[Dict[str, Any]]=None) -> Settings` — L286: Load ``config.yaml`` plus environment overrides.

## `src/core/__init__.py`

(no docstring)


## `src/core/agent.py`

Base agent: ReAct loop with three deterministic guards.

### `class AgentConfig` — L44

Configuration for a single agent.


### `class AgentRunResult` — L58

Result of one ReAct run, including sources and guard flags.

- `AgentRunResult.to_payload(self, task_id: str='') -> Dict[str, Any]` — L74: Convert to payload.

### `class BaseAgent` — L94

Agent base class: memory, tool registry, ReAct loop and deterministic guards.

- `BaseAgent.__init__(self, config: AgentConfig, settings: Settings, llm: LLMClient, event_bus: EventBus, *, run_id: str='', embedder: Optional[Embedder]=None)` — L96: Initialize BaseAgent.
- `BaseAgent.system_prompt(self) -> str` — L144: Build the role-specific system prompt for this agent.
- `BaseAgent._register_tools(self) -> None` — L158: Subclass registers its tools with ``self.add_tool``.
- `BaseAgent.add_tool(self, func) -> None` — L161: Add tool.
- `BaseAgent.handle_message(self, message: A2AMessage) -> Optional[A2AMessage]` — L169: Handle an A2A message and return a correlated reply.
- `BaseAgent.run_react(self, task: str, *, max_steps: Optional[int]=None, token_limit: Optional[int]=None, model: Optional[str]=None, tier: Optional[str]=None) -> AgentRunResult` — L192: Run the ReAct loop with max-step, repeat-pattern and token-budget guards.
- `BaseAgent._chat(self, messages: List[Dict[str, Any]], *, purpose: str, with_tools: bool, model: Optional[str]=None, tier: Optional[str]=None) -> LLMResponse` — L388: Call the LLM and emit an llm_call trace event.
- `BaseAgent._force_final(self, messages: List[Dict[str, Any]], reason: str, *, model: Optional[str]=None, tier: Optional[str]=None) -> str` — L424: Force a no-tool final answer when a guard triggers.
- `BaseAgent._collect_sources(self, tool_name: str, output: str) -> None` — L452: Collect read/structured sources from a tool observation.
- `BaseAgent._canonical(args: Dict[str, Any]) -> str` — L477: Canonicalize tool arguments for repeat detection.
- `BaseAgent._estimate_confidence(text: str) -> float` — L485: Estimate confidence from the final answer text.
- `BaseAgent.memory_snapshot(self) -> Dict[str, Any]` — L498: Memory snapshot.
- `BaseAgent.tool_names(self) -> List[str]` — L502: Tool names.


## `src/core/bus.py`

Asynchronous A2A message bus.

### `class Endpoint` — L33

A registered agent mailbox and its background tasks.


### `class MessageBus` — L43

Async A2A mailbox/request-reply bus with idempotency and heartbeats.

- `MessageBus.__init__(self, event_bus: Any=None, *, idempotency_path: Optional[str]=None, heartbeat_timeout: float=1.2, heartbeat_interval: float=0.4, default_timeout: float=120.0)` — L45: Initialize MessageBus.
- `MessageBus.start(self) -> None` — L68: Start background tasks.
- `MessageBus.stop(self) -> None` — L74: Stop background tasks and release resources.
- `MessageBus.register(self, agent: Any, *, heartbeat: bool=True) -> Endpoint` — L86: Register register.
- `MessageBus.publish(self, message: A2AMessage) -> Dict[str, Any]` — L103: Serialize -> validate -> route.  Returns the parsed envelope.
- `MessageBus.request(self, msg_type: MessageType, sender: str, receiver: str, payload: Dict[str, Any], *, timeout: Optional[float]=None, correlation_id: Optional[str]=None, message_id: Optional[str]=None) -> A2AMessage` — L141: Send a request and await its correlated reply.
- `MessageBus.send_task(self, sender: str, receiver: str, payload: Dict[str, Any], *, message_id: Optional[str]=None, timeout: Optional[float]=None) -> A2AMessage` — L171: Dispatch a task and await the worker result.
- `MessageBus.dead_agents(self) -> List[str]` — L192: Dead agents.
- `MessageBus.alive(self, agent: str) -> bool` — L196: Alive.
- `MessageBus._consume(self, endpoint: Endpoint) -> None` — L201: Consume one agent mailbox until the bus stops.
- `MessageBus._handle(self, endpoint: Endpoint, message: A2AMessage) -> None` — L216: Apply idempotency, invoke the agent and publish its reply.
- `MessageBus._publish_reply(self, original: A2AMessage, msg_type: MessageType, payload: Dict[str, Any]) -> None` — L255: Publish a reply to an original message.
- `MessageBus._heartbeat_loop(self, name: str) -> None` — L260: Publish periodic heartbeats for one agent.
- `MessageBus._monitor_loop(self) -> None` — L272: Detect agents that stopped heartbeating.
- `MessageBus._emit(self, type_: str, **data: Any) -> None` — L286: Emit an event if an event bus is attached.
- `MessageBus.stats(self) -> Dict[str, Any]` — L292: Stats.


## `src/core/evolution.py`

Self-evolution with guardrails.

### `class Playbook` — L28

Versioned self-evolution policy.

- `Playbook.to_dict(self) -> Dict[str, Any]` — L43: Convert to dict.
- `Playbook.from_dict(cls, data: Dict[str, Any]) -> 'Playbook'` — L48: Build from dict.

### `class EvolutionAction` — L55

One diagnosed policy change.


- `apply_playbook(settings, playbook: Playbook)` — L63: Return a deep-copied settings with the playbook applied.
### `class PlaybookStore` — L77

Persists the current playbook and its history.

- `PlaybookStore.__init__(self, path: str)` — L79: Initialize PlaybookStore.
- `PlaybookStore.load(self) -> Optional[Playbook]` — L84: Load persisted data.
- `PlaybookStore.load_or_create(self) -> Playbook` — L96: Load or create.
- `PlaybookStore.save(self, playbook: Playbook, *, promoted: bool=False, reason: str='') -> None` — L100: Persist data.

### `class SelfEvolutionEngine` — L121

Diagnose -> propose -> A/B -> promote/reject.

- `SelfEvolutionEngine.__init__(self, store: Optional[PlaybookStore]=None)` — L123: Initialize SelfEvolutionEngine.
- `SelfEvolutionEngine.diagnose(self, reports: List[Dict[str, Any]]) -> List[EvolutionAction]` — L128: Turn evaluation metrics into policy actions.
- `SelfEvolutionEngine.propose(self, current: Playbook, actions: List[EvolutionAction]) -> Playbook` — L217: Create a candidate playbook from diagnosed actions.
- `SelfEvolutionEngine.decide(current_reports: List[Dict[str, Any]], candidate_reports: List[Dict[str, Any]], *, min_delta: float=0.02, max_cost_increase: float=0.35) -> Dict[str, Any]` — L238: Compare current/candidate reports with score and cost guardrails.
  - `SelfEvolutionEngine.decide.score(reports: List[Dict[str, Any]]) -> Tuple[float, float, float]` — L246: Score.
- `SelfEvolutionEngine.promote(self, candidate: Playbook, reason: str) -> None` — L274: Promote.
- `SelfEvolutionEngine.reject(self, current: Playbook, candidate: Playbook, reason: str) -> None` — L279: Reject.


## `src/core/memory.py`

Multi-level memory.

### `class Embedder` — L47

Abstract text embedding interface.

- `Embedder.embed(self, texts: List[str]) -> List[List[float]]` — L51: Embed.

### `class LocalHashEmbedding` — L56

Deterministic bag-of-features embedding used by the offline demo.

- `LocalHashEmbedding.__init__(self, dim: int=256)` — L66: Initialize LocalHashEmbedding.
- `LocalHashEmbedding._tokens(self, text: str) -> List[str]` — L70: Tokenize ASCII words, CJK characters and CJK bigrams.
- `LocalHashEmbedding._embed_one(self, text: str) -> List[float]` — L78: Hash one text into a normalized local vector.
- `LocalHashEmbedding.embed(self, texts: List[str]) -> List[List[float]]` — L91: Hash texts into fixed-dimensional normalized vectors.

### `class OpenAIEmbedding` — L96

OpenAI-compatible embedding client (SiliconFlow/Jina/OpenAI).

- `OpenAIEmbedding.__init__(self, settings, api_key: str, base_url: str, model: str, dim: int=1536)` — L98: Initialize OpenAIEmbedding.
- `OpenAIEmbedding.embed(self, texts: List[str]) -> List[List[float]]` — L107: Call the embedding endpoint and return normalized vectors.

- `build_embedder(settings) -> Embedder` — L118: Build embedder.
### `class MemoryRecord` — L152

One stored memory item with an id and metadata.

- `MemoryRecord.to_dict(self) -> Dict[str, Any]` — L161: Convert to dict.
- `MemoryRecord.from_dict(cls, data: Dict[str, Any]) -> 'MemoryRecord'` — L173: Build from dict.

### `class LongTermMemory` — L178

FAISS-backed episodic store.

- `LongTermMemory.__init__(self, embedder: Embedder, path: Optional[str]=None)` — L181: Initialize LongTermMemory.
- `LongTermMemory.size(self) -> int` — L193: Size.
- `LongTermMemory._ensure_index(self, dim: int) -> None` — L197: Create or resize the FAISS index for a vector dimension.
- `LongTermMemory.add(self, records: List[MemoryRecord]) -> int` — L207: Embed and store records in the FAISS index.
- `LongTermMemory.search(self, query: str, k: int=3) -> List[Tuple[MemoryRecord, float]]` — L224: Embed the query and return the top-k FAISS hits.
- `LongTermMemory.save(self) -> None` — L251: Persist data.
- `LongTermMemory.load(self) -> None` — L263: Load persisted data.

- `extractive_summary(messages: List[Dict[str, Any]], max_chars: int=600) -> str` — L290: Extractive summary.
### `class LLMSummarizer` — L305

LLM-backed context compressor with an extractive fallback.

- `LLMSummarizer.__init__(self, llm, model: str='gpt-4o-mini')` — L307: Initialize LLMSummarizer.
- `LLMSummarizer.__call__(self, messages: List[Dict[str, Any]]) -> str` — L312: Execute the callable.

### `class CompactionResult` — L341

Statistics for one memory compaction pass.


### `class LayeredMemory` — L354

Three-level memory: short-term, semantic summaries and FAISS long-term.

- `LayeredMemory.__init__(self, settings: MemorySettings, embedder: Embedder, *, system_prompt: str='', summary_fn: Optional[Callable[[List[Dict[str, Any]]], Any]]=None, event_bus: Any=None, model: str='gpt-4o-mini', long_term_path: Optional[str]=None, agent: str='')` — L356: Initialize LayeredMemory.
- `LayeredMemory.append(self, role: str, content: str, **extra: Any) -> Dict[str, Any]` — L381: Append.
- `LayeredMemory.append_message(self, message: Dict[str, Any]) -> Dict[str, Any]` — L392: Append message.
- `LayeredMemory.tokens(self, messages: Optional[List[Dict[str, Any]]]=None) -> int` — L398: Tokens.
- `LayeredMemory._semantic_tokens(self) -> int` — L403: Count tokens in the semantic summary layer.
- `LayeredMemory._groups(messages: List[Dict[str, Any]]) -> List[List[Dict[str, Any]]]` — L409: Group messages so tool_calls and tool results are never split.
- `LayeredMemory.compact(self, reason: str='auto') -> CompactionResult` — L424: Compress middle history into a semantic summary and FAISS long-term vectors.
- `LayeredMemory._summarize(self, messages: List[Dict[str, Any]]) -> str` — L535: Summarize a batch of old messages.
- `LayeredMemory.recall(self, query: str, k: Optional[int]=None) -> List[Tuple[MemoryRecord, float]]` — L543: Embed the query and retrieve relevant long-term memory.
- `LayeredMemory.get_messages(self, *, recall_note: str='') -> List[Dict[str, Any]]` — L554: Build the LLM context under the hard token budget.
- `LayeredMemory.snapshot(self) -> Dict[str, Any]` — L586: Return a point-in-time metrics/health snapshot.
- `LayeredMemory.summary_preview(self, limit: int=3) -> List[str]` — L598: Summary preview.
- `LayeredMemory.clear(self) -> None` — L602: Clear stored state.
- `LayeredMemory._emit(self, type_: str, **data: Any) -> None` — L607: Emit an event if an event bus is attached.


## `src/core/planner.py`

Planner: task decomposition, orchestration and result aggregation.

### `class SubQuestion` — L42

One planned sub-question with its worker, difficulty and model route.

- `SubQuestion.to_dict(self) -> Dict[str, Any]` — L52: Convert to dict.

### `class Plan` — L66

A topic decomposition produced by the planner.

- `Plan.to_dict(self) -> Dict[str, Any]` — L74: Convert to dict.

### `class ResearchResult` — L85

Complete output of one research run.

- `ResearchResult.to_dict(self) -> Dict[str, Any]` — L99: Convert to dict.

### `class PlannerAgent` — L116

Plans sub-questions, dispatches workers, merges results and composes the report.

- `PlannerAgent.__init__(self, settings: Settings, llm: LLMClient, event_bus: EventBus, *, run_id: str='', metrics: Optional[MetricsCollector]=None)` — L118: Initialize PlannerAgent.
- `PlannerAgent._make_workers(self, count: int, run_id: str) -> List[Any]` — L146: Create the searcher worker pool for one run.
- `PlannerAgent._make_writer(self, run_id: str) -> Any` — L164: Create the writer agent for one run.
- `PlannerAgent._setup_mq(self, worker_count: int, run_id: str) -> None` — L170: Create the message bus, workers and writer for MQ mode.
- `PlannerAgent._teardown_mq(self) -> None` — L186: Stop the message bus and background tasks.
- `PlannerAgent.plan(self, topic: str, worker_count: int=3, max_angles: Optional[int]=None) -> Plan` — L193: Decompose a topic into routed sub-questions.
- `PlannerAgent._annotate_routes(self, plan: Plan) -> Plan` — L236: Attach difficulty, tier and model to every sub-question.
- `PlannerAgent._parse_plan(self, topic: str, content: str, worker_count: int) -> Optional[Plan]` — L245: Parse and validate the planner JSON, or return None.
- `PlannerAgent._heuristic_plan(topic: str, worker_count: int) -> Plan` — L279: Deterministic fallback decomposition when the LLM plan is invalid.
- `PlannerAgent.research(self, topic: str, *, architecture: str='mq', worker_count: int=3, plan_angles: int=3) -> ResearchResult` — L293: Run the full research pipeline with the selected architecture.
- `PlannerAgent._research_single(self, topic: str, plan: Plan) -> ResearchResult` — L334: Run the single-agent baseline.
- `PlannerAgent._research_direct(self, topic: str, plan: Plan, worker_count: int) -> ResearchResult` — L364: Run workers via direct method calls (generation 2).
  - `PlannerAgent._research_direct.run_one(sub: SubQuestion, worker) -> Dict[str, Any]` — L370: Run one.
- `PlannerAgent._research_mq(self, topic: str, plan: Plan, worker_count: int) -> ResearchResult` — L396: Dispatch tasks through the A2A message bus and collect results.
  - `PlannerAgent._research_mq.dispatch(sub: SubQuestion, attempt: int=0) -> Dict[str, Any]` — L402: Dispatch.
- `PlannerAgent._pick_worker(self) -> Any` — L467: Choose the next alive worker, degrading if all are dead.
- `PlannerAgent._compose(self, topic: str, plan: Plan, results: List[Dict[str, Any]], architecture: str) -> ResearchResult` — L485: Deduplicate results, canonicalize sources and compose the report.
- `PlannerAgent._canonical_sources(self, results: List[Dict[str, Any]]) -> List[Dict[str, Any]]` — L542: Deduplicate sources by URL and assign S1..Sn ids.
- `PlannerAgent._verify_citations(report: str, sources: List[Dict[str, Any]]) -> List[str]` — L562: Return citation ids that do not exist in the source list.


## `src/core/protocol.py`

A2A protocol: strict JSON envelopes, idempotency and heartbeat tracking.

### `class ProtocolError` — L28

Raised when an A2A message violates the wire schema.


### `class MessageType` — L32

The four A2A message types.


### `class A2AMessage` — L46

Strict A2A JSON envelope with idempotency and correlation fields.

- `A2AMessage.validate(self) -> None` — L60: Validate inputs and raise on violations.
- `A2AMessage.to_dict(self) -> Dict[str, Any]` — L79: Convert to dict.
- `A2AMessage.to_json(self) -> str` — L94: Convert to json.
- `A2AMessage.from_dict(cls, data: Dict[str, Any]) -> 'A2AMessage'` — L100: Build from dict.
- `A2AMessage.from_json(cls, raw: str) -> 'A2AMessage'` — L130: Build from json.
- `A2AMessage.reply(self, msg_type: MessageType, payload: Dict[str, Any], *, sender: Optional[str]=None) -> 'A2AMessage'` — L139: Reply.

- `new_message(msg_type: MessageType, sender: str, receiver: str, payload: Dict[str, Any], *, correlation_id: Optional[str]=None, reply_to: Optional[str]=None) -> A2AMessage` — L158: New message.
### `class IdempotencyStore` — L185

Exactly-once execution ledger keyed by ``message_id``.

- `IdempotencyStore.__init__(self, path: Optional[str]=None)` — L194: Initialize IdempotencyStore.
- `IdempotencyStore.begin(self, message_id: str) -> Tuple[str, Any]` — L211: Begin.
- `IdempotencyStore.complete(self, message_id: str, result: Any) -> None` — L232: Complete.
- `IdempotencyStore.fail(self, message_id: str, error: str) -> None` — L247: Fail.
- `IdempotencyStore.wait(self, message_id: str, timeout: float=120.0) -> Any` — L261: Wait.
- `IdempotencyStore.stats(self) -> Dict[str, int]` — L269: Stats.

### `class HeartbeatMonitor` — L283

Tracks worker liveness and reports agents that stop heartbeating.

- `HeartbeatMonitor.__init__(self, timeout: float=1.2)` — L286: Initialize HeartbeatMonitor.
- `HeartbeatMonitor.register(self, agent: str) -> None` — L293: Register register.
- `HeartbeatMonitor.touch(self, agent: str) -> None` — L299: Touch.
- `HeartbeatMonitor.alive(self, agent: str) -> bool` — L304: Alive.
- `HeartbeatMonitor.check(self, now: Optional[float]=None) -> List[str]` — L308: Check.
- `HeartbeatMonitor.dead_agents(self) -> List[str]` — L318: Dead agents.
- `HeartbeatMonitor.stats(self) -> Dict[str, Any]` — L322: Stats.


## `src/core/tools.py`

Tool registration, schema validation, permission control and auditing.

### `class ToolError` — L42

Base exception for tool-layer failures.


### `class PermissionDenied` — L47

Raised when an agent is not allowed to call a tool.


### `class ValidationError` — L52

Raised when tool arguments violate the JSON schema.


### `class RateLimitExceeded` — L57

Raised when a tool exceeds its per-agent rate limit.


### `class CircuitOpen` — L62

Raised when a tool circuit breaker is open.


- `_json_type(annotation: Any) -> Tuple[str, Optional[list]]` — L67: Map a Python annotation to a JSON-schema type.
- `build_schema(func: Callable) -> Dict[str, Any]` — L99: Build schema.
- `_type_ok(value: Any, json_type: str) -> bool` — L128: Check a value against a JSON-schema primitive type.
- `validate_arguments(schema: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]` — L147: Validate inputs and raise on violations.
### `class ToolSpec` — L176

Tool metadata plus its OpenAI function schema.

- `ToolSpec.openai_schema(self) -> Dict[str, Any]` — L191: Openai schema.

- `tool(*, name: Optional[str]=None, description: Optional[str]=None, category: str='read', dangerous: bool=False, permissions: Optional[List[str]]=None, rate_limit: Optional[Tuple[int, float]]=None, retries: int=0, fallback: Optional[str]=None, parameters: Optional[Dict[str, Any]]=None) -> Callable[[Callable], Callable]` — L203: Tool.
  - `tool.decorator(func: Callable) -> Callable` — L216: Decorator.
### `class ToolResult` — L237

Normalized result of one tool execution.

- `ToolResult.observation(self) -> str` — L248: Observation.

### `class AuditLog` — L256

Append-only JSONL audit sink for tool calls.

- `AuditLog.__init__(self, path: str)` — L258: Initialize AuditLog.
- `AuditLog.write(self, record: Dict[str, Any]) -> None` — L264: Write the provided content and return a status.

### `class RateLimiter` — L271

Sliding-window per-agent rate limiter.

- `RateLimiter.__init__(self, calls: int, seconds: float)` — L273: Initialize RateLimiter.
- `RateLimiter.acquire(self, key: str) -> None` — L280: Acquire.

### `class ToolRegistry` — L294

Tool schema validation, permissions, rate limits, retries, circuit breaker and audit.

- `ToolRegistry.__init__(self, permissions: Dict[str, List[str]], audit_path: Optional[str]=None, event_bus: Any=None)` — L296: Initialize ToolRegistry.
- `ToolRegistry.register(self, spec: ToolSpec) -> None` — L313: Register register.
- `ToolRegistry.register_decorated(self, func: Callable) -> None` — L321: Register decorated.
- `ToolRegistry.get(self, name: str) -> Optional[ToolSpec]` — L328: Return an item.
- `ToolRegistry.names(self) -> List[str]` — L332: Names.
- `ToolRegistry.schemas(self, agent: str) -> List[Dict[str, Any]]` — L336: Schemas.
- `ToolRegistry._granted(self, agent: str) -> set` — L340: Resolve the permission set for an agent (workers inherit searcher).
- `ToolRegistry.allowed(self, agent: str, tool_name: str) -> bool` — L348: Allowed.
- `ToolRegistry.permission_matrix(self) -> Dict[str, List[str]]` — L364: Permission matrix.
- `ToolRegistry.execute(self, agent: str, tool_name: str, args: Dict[str, Any], *, call_id: str='', run_id: str='') -> ToolResult` — L371: Validate, authorize, rate-limit and execute a tool call.
- `ToolRegistry._normalize(raw: Any, max_chars: int) -> str` — L476: Lowercase and normalize fixture text.
- `ToolRegistry._emit(self, type_: str, **data: Any) -> None` — L491: Emit an event if an event bus is attached.
- `ToolRegistry._audit(self, agent: str, run_id: str, call_id: str, tool_name: str, args: Dict[str, Any], result: ToolResult) -> None` — L497: Write one tool audit record.


## `src/demo/__init__.py`

(no docstring)


## `src/demo/fixtures.py`

Deterministic fixture corpus for the offline demo.

- `_normalize(text: str) -> str` — L163: Lowercase and normalize fixture text.
- `_tokens(text: str) -> List[str]` — L168: Tokenize ASCII words, CJK characters and CJK bigrams.
- `_topic_for(topic: str) -> Optional[Dict[str, Any]]` — L177: Find the fixture topic matching a text.
- `topic_for_text(text: str) -> Optional[Dict[str, Any]]` — L188: Topic for text.
- `_score(query: str, doc: Dict[str, Any]) -> float` — L193: Score a fixture document against a query.
- `mock_search(query: str, max_results: int=4) -> List[Dict[str, Any]]` — L215: Mock search.
- `lookup_url(url: str) -> Optional[Dict[str, Any]]` — L234: Lookup url.
- `plan_for_topic(topic: str) -> List[str]` — L242: Plan for topic.
- `expected_for_topic(topic: str) -> Dict[str, Any]` — L254: Expected for topic.
- `demo_topics() -> List[str]` — L265: Demo topics.

## `src/demo/mocks.py`

Deterministic mock LLM behaviours for the offline demo.

- `_text(value: Any) -> str` — L22: Convert a value to a string safely.
- `_all_text(ctx: MockContext) -> str` — L27: Join all message contents for prompt parsing.
- `_task_text(ctx: MockContext) -> str` — L32: Return the original task text, skipping harness/recall messages.
- `_tool_messages(ctx: MockContext) -> List[str]` — L43: Return tool observation contents in order.
- `_json(payload: str) -> Optional[Any]` — L48: Parse a tool observation payload as JSON, returning None on failure.
- `_last_json(ctx: MockContext) -> Optional[Any]` — L61: Return the most recent parsed tool observation.
- `_sentences(text: str, limit: int=3) -> List[str]` — L70: Split text into the first N non-trivial sentences.
- `_extract_topic(text: str) -> str` — L77: Extract a topic name from a prompt.
- `_urls(text: str) -> List[str]` — L86: Extract URLs from text.
- `_strip_urls(text: str) -> str` — L91: Replace URLs with a reference note.
- `planner_handler(ctx: MockContext) -> LLMResponse` — L100: Planner handler.
- `_search_query(question: str) -> str` — L118: Internal helper: search query.
- `_finding_from_obs(question: str, observations: List[str]) -> str` — L125: Internal helper: finding from obs.
- `searcher_handler(ctx: MockContext) -> LLMResponse` — L159: Searcher handler.
- `solo_handler(ctx: MockContext) -> LLMResponse` — L178: Solo handler.
- `_solo_report(topic: str, observations: List[str]) -> str` — L195: Internal helper: solo report.
- `writer_handler(ctx: MockContext) -> LLMResponse` — L236: Writer handler.
  - `writer_handler.cite_for(conclusion: str, index: int) -> str` — L257: Cite for.
  - `writer_handler.clean(text: str) -> str` — L267: Clean.
- `summarizer_handler(ctx: MockContext) -> LLMResponse` — L324: Summarizer handler.
- `judge_handler(ctx: MockContext) -> LLMResponse` — L330: Judge handler.
- `architect_handler(ctx: MockContext) -> LLMResponse` — L344: Architect handler.
- `_needs_fix(ctx: MockContext) -> bool` — L354: Internal helper: needs fix.
- `coder_handler(ctx: MockContext) -> LLMResponse` — L360: Coder handler.
- `reviewer_handler(ctx: MockContext) -> LLMResponse` — L375: Reviewer handler.
- `tuner_handler(ctx: MockContext) -> LLMResponse` — L399: Tuner handler.
- `install_mock_handlers(llm: MockLLM) -> MockLLM` — L421: Install mock handlers.

## `src/demo/scenarios.py`

Runnable demo scenarios.

### `class ScenarioResult` — L37

Result of one demo scenario.

- `ScenarioResult.render(self) -> str` — L43: Render the object for display.

- `_slug(text: str, limit: int=24) -> str` — L49: Create a filesystem-safe slug.
- `_prepare(base: Settings, name: str) -> Settings` — L55: Clone settings and redirect output/checkpoint/trace paths.
- `run_research_demo(base: Settings, topic: str='RAG 技术最新进展') -> ScenarioResult` — L71: Run research demo.
- `run_routing_demo(base: Settings) -> ScenarioResult` — L112: Run routing demo.
### `class _DummyWorker` — L152

Minimal A2A worker used by the A2A demo.

- `_DummyWorker.__init__(self, name: str, heartbeat: bool=True)` — L154: Initialize _DummyWorker.
- `_DummyWorker.handle_message(self, message: A2AMessage) -> A2AMessage` — L160: Handle message.

- `run_a2a_demo(base: Settings) -> ScenarioResult` — L167: Run a2a demo.
- `run_memory_demo(base: Settings) -> ScenarioResult` — L210: Run memory demo.
### `class _LoopAgent` — L255

Minimal tool-using agent used by the guard demo.

- `_LoopAgent._register_tools(self) -> None` — L257: Register the tools this agent is allowed to use.
  - `_LoopAgent._register_tools.ping(value: str) -> str` — L260: Ping.

- `run_loop_demo(base: Settings) -> ScenarioResult` — L267: Run loop demo.
  - `run_loop_demo.loop_handler(ctx: MockContext) -> LLMResponse` — L275: Loop handler.
  - `run_loop_demo.budget_handler(ctx: MockContext) -> LLMResponse` — L298: Budget handler.
- `run_software_demo(base: Settings) -> ScenarioResult` — L335: Run software demo.
- `run_langgraph_demo(base: Settings) -> ScenarioResult` — L362: Run langgraph demo.
- `run_recovery_demo(base: Settings) -> ScenarioResult` — L393: Run recovery demo.
  - `run_recovery_demo.node_a(state: Dict[str, Any]) -> Dict[str, Any]` — L400: Node a.
  - `run_recovery_demo.node_b(state: Dict[str, Any]) -> Dict[str, Any]` — L404: Node b.
  - `run_recovery_demo.node_c(state: Dict[str, Any]) -> Dict[str, Any]` — L410: Node c.
- `_avg(reports: List[EvaluationReport], attr: str) -> float` — L450: Average an evaluation metric across reports.
- `run_baseline_demo(base: Settings) -> ScenarioResult` — L465: Run baseline demo.
- `_run_suite(base: Settings, playbook: Playbook, topics: List[str], tag: str) -> Tuple[List[Any], List[EvaluationReport]]` — L509: Run a topic suite with one playbook.
- `_suite_line(name: str, reports: List[EvaluationReport]) -> str` — L532: Format a one-line evaluation summary.
- `run_evolution_demo(base: Settings) -> ScenarioResult` — L542: Run evolution demo.

## `src/evaluation/__init__.py`

(no docstring)


## `src/evaluation/evaluator.py`

Five-part evaluation: completion, quality, tool efficiency, stability, cost.

### `class EvaluationReport` — L13

Five-part evaluation report.

- `EvaluationReport.to_dict(self) -> Dict[str, Any]` — L26: Convert to dict.
- `EvaluationReport.score(self) -> float` — L31: Score.
- `EvaluationReport.format_markdown(self) -> str` — L35: Format markdown.

### `class Evaluator` — L56

Five-part evaluation: completion, quality, tool efficiency, stability, cost.

- `Evaluator.__init__(self, judge: Optional[Any]=None, require_citation: bool=True, threshold: float=0.72)` — L58: Initialize Evaluator.
- `Evaluator.evaluate(self, *, topic: str, report: str, sources: List[Dict[str, Any]], metrics: Dict[str, Any], expected: Optional[Dict[str, Any]]=None, architecture: str='', run_id: str='') -> EvaluationReport` — L64: Compute the five-part evaluation report.
- `Evaluator.success_rate(reports: List[EvaluationReport]) -> float` — L139: Success rate.
- `Evaluator.average_score(reports: List[EvaluationReport]) -> float` — L146: Average score.
- `Evaluator.compare(name_a: str, reports_a: List[EvaluationReport], name_b: str, reports_b: List[EvaluationReport]) -> Dict[str, Any]` — L153: Compare.


## `src/evaluation/judge.py`

Report quality scoring: deterministic heuristic + optional LLM judge.

### `class QualityScore` — L14

Four-dimensional report quality score.

- `QualityScore.to_dict(self) -> Dict[str, Any]` — L23: Convert to dict.

### `class HeuristicJudge` — L35

Deterministic four-dimensional report quality judge.

- `HeuristicJudge.__init__(self, require_citation: bool=True)` — L37: Initialize HeuristicJudge.
- `HeuristicJudge._evidence_body(text: str) -> str` — L42: Strip navigation (headings, question labels, reference list).
- `HeuristicJudge.judge(self, topic: str, report: str, sources: List[Dict[str, Any]], expected: Optional[Dict[str, Any]]=None) -> QualityScore` — L53: Score coverage, relevance, citation and structure deterministically.

### `class LLMJudge` — L109

LLM-as-Judge with the heuristic as a deterministic fallback.

- `LLMJudge.__init__(self, llm, fallback: Optional[HeuristicJudge]=None, model: str='')` — L112: Initialize LLMJudge.
- `LLMJudge.judge(self, topic: str, report: str, sources: List[Dict[str, Any]], expected: Optional[Dict[str, Any]]=None) -> QualityScore` — L118: Judge.


## `src/main.py`

CLI entry point.

- `_utf8() -> None` — L31: Reconfigure stdout/stderr to UTF-8 on Windows.
- `build_parser() -> argparse.ArgumentParser` — L40: Build parser.
- `run(args: argparse.Namespace) -> int` — L89: Run the main workflow.
- `check_env() -> int` — L173: Show where keys should live and which ones are populated (values masked).
- `check_sources(settings) -> int` — L208: Live connectivity check for search sources; does not touch the LLM.
  - `check_sources.retry_call(fn, *args, attempts: int=3, **kwargs)` — L227: Retry a transient network call with linear backoff.
  - `check_sources.run_search(label: str, query: str, domains=None)` — L239: Run one labeled search check with retries and print results.
- `check_llm(settings) -> int` — L289: Minimal per-tier LLM connectivity check (a few tokens per tier).
- `main() -> int` — L357: CLI entry point.

## `src/runtime/__init__.py`

(no docstring)


## `src/runtime/budget.py`

Deterministic budgets: tokens, cost, wall time.

### `class BudgetExceeded` — L9

Raised when a domain rule is violated.


### `class TokenBudget` — L15

Per-task token budget.

- `TokenBudget.charge(self, tokens: int) -> bool` — L20: Charge.
- `TokenBudget.remaining(self) -> int` — L26: Remaining.
- `TokenBudget.exhausted(self) -> bool` — L31: Exhausted.

### `class CostBudget` — L37

Per-run cost budget.

- `CostBudget.charge(self, usd: float) -> bool` — L42: Charge.
- `CostBudget.exhausted(self) -> bool` — L48: Exhausted.

### `class Deadline` — L54

Wall-clock deadline helper.

- `Deadline.expired(self) -> bool` — L60: Expired.
- `Deadline.remaining(self) -> float` — L65: Remaining.


## `src/runtime/checkpoint.py`

Persistent run state: SQLite + human-readable JSON snapshots.

### `class Checkpointer` — L12

SQLite + JSON persistence for runs and checkpoints.

- `Checkpointer.__init__(self, path: str)` — L14: Initialize Checkpointer.
- `Checkpointer.save_run(self, run_id: str, *, kind: str='', status: str='running', state: Optional[Dict[str, Any]]=None, result: Optional[Dict[str, Any]]=None) -> None` — L32: Persist run.
- `Checkpointer.get_run(self, run_id: str) -> Optional[Dict[str, Any]]` — L59: Return run.
- `Checkpointer.list_runs(self, limit: int=20) -> List[Dict[str, Any]]` — L78: List runs.
- `Checkpointer.save_checkpoint(self, run_id: str, *, node: str, next_node: Optional[str], status: str, state: Dict[str, Any]) -> int` — L89: Persist a node checkpoint for crash recovery.
- `Checkpointer.latest(self, run_id: str) -> Optional[Dict[str, Any]]` — L114: Latest.
- `Checkpointer.history(self, run_id: str) -> List[Dict[str, Any]]` — L131: History.
- `Checkpointer._snapshot(self, run_id: str, payload: Dict[str, Any], suffix: str='') -> None` — L142: Internal helper: snapshot.


## `src/runtime/events.py`

Event bus, JSONL tracing and run metrics.

### `class Event` — L20

One observability event.

- `Event.to_dict(self) -> Dict[str, Any]` — L28: Convert to dict.

### `class EventBus` — L39

Async pub/sub with an optional JSONL trace sink.

- `EventBus.__init__(self, run_id: str='', trace_path: Optional[str]=None)` — L42: Initialize EventBus.
- `EventBus.subscribe(self, callback: Callable[[Event], Any]) -> None` — L51: Subscribe.
- `EventBus.emit(self, type_: str, *, agent: str='', **data: Any) -> Event` — L55: Publish an event to subscribers and the optional trace sink.
- `EventBus.history(self, type_: Optional[str]=None) -> List[Event]` — L71: History.

### `class MetricsCollector` — L76

Counters derived from events plus explicit instrumentation helpers.

- `MetricsCollector.__init__(self) -> None` — L79: Initialize MetricsCollector.
- `MetricsCollector.observe(self, event: Event) -> None` — L90: Aggregate one event into counters, tokens, cost and latency.
- `MetricsCollector.finish(self) -> None` — L138: Mark the run as finished.
- `MetricsCollector.cost_usd(self) -> float` — L143: Cost usd.
- `MetricsCollector.wall_time(self) -> float` — L148: Wall time.
- `MetricsCollector.snapshot(self) -> Dict[str, Any]` — L152: Return a point-in-time metrics/health snapshot.


## `src/runtime/graph.py`

A small self-built workflow / loop-graph engine.

### `class GraphLoopError` — L32

Raised when a graph node exceeds its visit limit.


### `class GraphNode` — L38

One workflow node with retry/timeout/visit bounds.


### `class GraphEdge` — L49

A directed edge with an optional state condition.


### `class WorkflowGraph` — L57

Self-built workflow/loop graph with checkpoints and resume.

- `WorkflowGraph.__init__(self, name: str, *, entry: Optional[str]=None, checkpointer: Optional[Checkpointer]=None, event_bus: Optional[EventBus]=None, run_id: str='')` — L59: Initialize WorkflowGraph.
- `WorkflowGraph.add_node(self, name: str, fn: NodeFn, *, retries: int=1, timeout: float=120.0, max_visits: int=8, description: str='') -> 'WorkflowGraph'` — L77: Add node.
- `WorkflowGraph.add_edge(self, source: str, target: Optional[str], *, condition: Optional[Condition]=None, label: str='') -> 'WorkflowGraph'` — L94: Add edge.
- `WorkflowGraph._next(self, node: str, state: Dict[str, Any]) -> Optional[str]` — L106: Internal helper: next.
- `WorkflowGraph.run(self, initial_state: Optional[Dict[str, Any]]=None, *, resume: bool=False) -> Dict[str, Any]` — L113: Execute the graph with checkpointing, loops and optional resume.
- `WorkflowGraph._execute(self, node: GraphNode, state: Dict[str, Any]) -> Optional[Dict[str, Any]]` — L183: Internal helper: execute.
- `WorkflowGraph.mermaid(self) -> str` — L204: Mermaid.
- `WorkflowGraph._emit(self, type_: str, **data: Any) -> None` — L219: Emit an event if an event bus is attached.


## `src/runtime/harness.py`

HarnessRuntime: the composition root for a single run.

### `class HarnessRuntime` — L33

Run-scoped composition root: events, metrics, checkpoint, research/software.

- `HarnessRuntime.__init__(self, settings: Settings, *, run_id: Optional[str]=None, llm: Optional[LLMClient]=None, resume: bool=False)` — L35: Initialize HarnessRuntime.
- `HarnessRuntime.research(self, topic: str, *, architecture: str='mq', workers: int=3, plan_angles: int=3, save: bool=True) -> ResearchResult` — L61: Run the research pipeline for this run.
- `HarnessRuntime.evaluate(self, result: ResearchResult, *, expected: Optional[Dict[str, Any]]=None, use_llm_judge: bool=False) -> EvaluationReport` — L98: Evaluate.
- `HarnessRuntime.research_and_evaluate(self, topic: str, *, architecture: str='mq', workers: int=3, plan_angles: int=3, expected: Optional[Dict[str, Any]]=None) -> Tuple[ResearchResult, EvaluationReport]` — L135: Research and evaluate.
- `HarnessRuntime.software(self, requirement: str, *, resume: bool=False) -> Dict[str, Any]` — L150: Run the architect -> coder -> reviewer -> tuner graph.
  - `HarnessRuntime.software.architect_node(state: Dict[str, Any]) -> Dict[str, Any]` — L170: Architect node.
  - `HarnessRuntime.software.coder_node(state: Dict[str, Any]) -> Dict[str, Any]` — L179: Coder node.
  - `HarnessRuntime.software.review_node(state: Dict[str, Any]) -> Dict[str, Any]` — L198: Review node.
  - `HarnessRuntime.software.tuner_node(state: Dict[str, Any]) -> Dict[str, Any]` — L214: Tuner node.
- `HarnessRuntime.software_langgraph(self, requirement: str) -> Dict[str, Any]` — L293: Same software chain, orchestrated by LangGraph instead of WorkflowGraph.
- `HarnessRuntime.health(self) -> Dict[str, Any]` — L320: Return a runtime health snapshot.
- `HarnessRuntime.apply_playbook(self, playbook: Playbook) -> None` — L324: Apply playbook.
- `HarnessRuntime._save_research(self, result: ResearchResult) -> None` — L328: Internal helper: save research.
- `HarnessRuntime._save_json(self, name: str, data: Dict[str, Any]) -> None` — L335: Internal helper: save json.


## `src/runtime/langgraph_backend.py`

Optional LangGraph backend for the architect -> coder -> reviewer -> tuner chain.

### `class SoftwareState` — L26

Data model for SoftwareState.


- `build_software_graph(settings: Settings, llm: LLMClient, event_bus: EventBus, run_id: str)` — L40: Build software graph.
  - `build_software_graph.append(state: SoftwareState, node: str) -> list` — L61: Append.
  - `build_software_graph.architect_node(state: SoftwareState) -> Dict[str, Any]` — L65: Architect node.
  - `build_software_graph.coder_node(state: SoftwareState) -> Dict[str, Any]` — L74: Coder node.
  - `build_software_graph.review_node(state: SoftwareState) -> Dict[str, Any]` — L92: Review node.
  - `build_software_graph.tuner_node(state: SoftwareState) -> Dict[str, Any]` — L108: Tuner node.
  - `build_software_graph.route_review(state: SoftwareState) -> str` — L117: Route review.
- `run_software_langgraph(settings: Settings, llm: LLMClient, event_bus: EventBus, run_id: str, requirement: str) -> Dict[str, Any]` — L138: Run software langgraph.

## `src/runtime/llm.py`

LLM abstraction.

### `class ToolCall` — L24

One normalized tool call from the LLM.

- `ToolCall.to_openai(self) -> Dict[str, Any]` — L30: Convert to openai.
- `ToolCall.to_dict(self) -> Dict[str, Any]` — L38: Convert to dict.

### `class LLMResponse` — L44

Normalized LLM response, usage, provider and tier metadata.

- `LLMResponse.total_tokens(self) -> int` — L58: Return prompt plus completion tokens.
- `LLMResponse.wants_tool(self) -> bool` — L63: Return whether the response contains tool calls.

### `class LLMClient` — L68

Abstract async chat-completion client.

- `LLMClient.chat(self, messages: List[Dict[str, Any]], tools: Optional[List[Dict[str, Any]]]=None, *, agent: str='', purpose: str='', model: Optional[str]=None, temperature: Optional[float]=None, max_tokens: Optional[int]=None, tier: Optional[str]=None) -> LLMResponse` — L71: Send a chat completion request and return a normalized response.

### `class OpenAILLM` — L87

Async OpenAI-compatible chat-completions client.

- `OpenAILLM.__init__(self, settings: LLMSettings)` — L90: Initialize OpenAILLM.
- `OpenAILLM.chat(self, messages: List[Dict[str, Any]], tools: Optional[List[Dict[str, Any]]]=None, *, agent: str='', purpose: str='', model: Optional[str]=None, temperature: Optional[float]=None, max_tokens: Optional[int]=None, tier: Optional[str]=None) -> LLMResponse` — L102: Send a chat completion to an OpenAI-compatible endpoint.

### `class MockContext` — L176

Context passed to deterministic mock LLM handlers.

- `MockContext.last_user(self) -> str` — L186: Return the last user message content.

### `class MockLLM` — L197

Deterministic, scriptable LLM used by the offline demo and tests.

- `MockLLM.__init__(self, settings: LLMSettings)` — L200: Initialize MockLLM.
- `MockLLM.register(self, agent: str, handler: MockHandler) -> None` — L207: Register register.
- `MockLLM.set_default(self, handler: MockHandler) -> None` — L211: Set default.
- `MockLLM.chat(self, messages: List[Dict[str, Any]], tools: Optional[List[Dict[str, Any]]]=None, *, agent: str='', purpose: str='', model: Optional[str]=None, temperature: Optional[float]=None, max_tokens: Optional[int]=None, tier: Optional[str]=None) -> LLMResponse` — L215: Return a deterministic mock response for offline tests.

### `class RoutingLLM` — L262

Dispatch each call to the provider configured for its difficulty tier.

- `RoutingLLM.__init__(self, default: LLMClient, clients: Dict[str, LLMClient], settings: LLMSettings)` — L270: Initialize RoutingLLM.
- `RoutingLLM.chat(self, messages: List[Dict[str, Any]], tools: Optional[List[Dict[str, Any]]]=None, *, agent: str='', purpose: str='', model: Optional[str]=None, temperature: Optional[float]=None, max_tokens: Optional[int]=None, tier: Optional[str]=None) -> LLMResponse` — L276: Dispatch the call to the provider configured for the tier.

- `_tier_settings(base: LLMSettings, cfg) -> LLMSettings` — L309: Internal helper: tier settings.
- `build_llm(settings: Settings) -> LLMClient` — L324: Build llm.
- `mock_final(content: str) -> LLMResponse` — L361: Mock final.
- `mock_tool(name: str, **arguments: Any) -> LLMResponse` — L366: Mock tool.

## `src/runtime/model_router.py`

Difficulty-aware model routing.

### `class ModelRoute` — L26

Difficulty classification plus the selected model and reasons.

- `ModelRoute.to_dict(self) -> dict` — L33: Convert to dict.

### `class ModelRouter` — L43

Deterministic difficulty classifier and tier/model selector.

- `ModelRouter.__init__(self, settings: Settings)` — L45: Initialize ModelRouter.
- `ModelRouter.classify(self, text: str, kind: str='question') -> ModelRoute` — L50: Classify task difficulty and select a model tier.
- `ModelRouter.model_for(self, text: str, kind: str='question') -> str` — L118: Return the model selected for a task.


## `src/runtime/monitor.py`

Runtime health: heartbeats, budgets, latency and failure counters.

### `class RuntimeMonitor` — L12

Builds runtime health snapshots and periodic health events.

- `RuntimeMonitor.__init__(self, event_bus: EventBus, metrics: MetricsCollector, bus: Any=None)` — L14: Initialize RuntimeMonitor.
- `RuntimeMonitor.snapshot(self) -> Dict[str, Any]` — L20: Return a point-in-time metrics/health snapshot.
- `RuntimeMonitor.watch(self, stop: asyncio.Event, interval: float=1.0) -> None` — L27: Watch.


## `src/tools/__init__.py`

Concrete tools used by the agents.


## `src/tools/arxiv_search.py`

arXiv paper search via the public Atom API (no key required).

- `parse_arxiv_feed(xml_text: str) -> List[Dict[str, Any]]` — L20: Parse arxiv feed.
- `_arxiv_search(query: str, max_results: int, sort_by: str, timeout: float) -> Dict[str, Any]` — L61: Call the arXiv Atom API.
- `make_arxiv_search_tool(settings: Settings, cache: Optional[SearchCache]=None) -> Callable` — L89: Create arxiv search tool.
  - `make_arxiv_search_tool.arxiv_search(query: str, max_results: int=5, sort_by: Literal['relevance', 'submittedDate']='relevance') -> Dict[str, Any]` — L100: Search arXiv papers and return normalized results.

## `src/tools/browser.py`

Browser automation via Playwright (real mode) or fixture pages (offline).

- `_playwright_extract(url: str, max_chars: int) -> Dict[str, Any]` — L22: Open a page with Playwright and extract its text.
- `make_browser_tools(settings: Settings) -> list[Callable]` — L48: Create browser tools.
  - `make_browser_tools.browser_open(url: str, max_chars: int=3000) -> Dict[str, Any]` — L56: Open a page in a headless browser and return its text.
  - `make_browser_tools.browser_extract(url: str, selector: str='body', max_chars: int=3000) -> Dict[str, Any]` — L82: Extract text from a page selector with Playwright.

## `src/tools/code_exec.py`

Python code execution with deterministic validation + process isolation.

### `class CodeValidationError` — L97

Raised when generated Python fails the AST whitelist.


- `validate_code(code: str, local_modules: Optional[set]=None) -> None` — L102: Validate inputs and raise on violations.
- `_run_code(code: str, timeout: float, max_chars: int, cwd: str) -> Dict[str, Any]` — L129: Internal helper: run code.
- `make_code_exec_tool(timeout: float=6.0, cwd: str='.') -> Callable` — L173: Create code exec tool.
  - `make_code_exec_tool.code_exec(code: str) -> Dict[str, Any]` — L182: Execute restricted Python in an isolated subprocess.

## `src/tools/file_io.py`

Workspace file tools with path traversal protection.

### `class Workspace` — L17

Sandboxed workspace path resolver.

- `Workspace.__init__(self, base: str)` — L19: Initialize Workspace.
- `Workspace.resolve(self, relative: str) -> Path` — L24: Resolve a relative path and reject workspace escapes.
- `Workspace.read(self, relative: str, max_chars: int=20000) -> str` — L31: Read and return the requested content.
- `Workspace.write(self, relative: str, content: str) -> str` — L38: Write a file after extension, size and Python safety checks.

- `make_file_tools(settings: Settings) -> List[Callable]` — L57: Create file tools.
  - `make_file_tools.write_file(path: str, content: str) -> Dict[str, Any]` — L62: Write a file inside the workspace sandbox.
  - `make_file_tools.read_file(path: str, max_chars: int=20000) -> Dict[str, Any]` — L71: Read a file from the workspace sandbox.
  - `make_file_tools.list_workspace() -> Dict[str, Any]` — L79: List files in the workspace.

## `src/tools/github_search.py`

GitHub repository search via the public Search API.

- `parse_github_repositories(data: Dict[str, Any]) -> List[Dict[str, Any]]` — L23: Parse github repositories.
- `_github_search(query: str, max_results: int, sort: str, timeout: float) -> Dict[str, Any]` — L43: Call the GitHub repository search API.
- `make_github_search_tool(settings: Settings, cache: Optional[SearchCache]=None) -> Callable` — L82: Create github search tool.
  - `make_github_search_tool.github_search(query: str, max_results: int=5, sort: Literal['stars', 'forks', 'updated']='stars') -> Dict[str, Any]` — L93: Search GitHub repositories and return normalized results.

## `src/tools/http_api.py`

External HTTP API tool with a host allowlist.

- `_allowlist() -> List[str]` — L18: Return the HTTP host allowlist from the environment.
- `make_http_tool() -> Callable` — L24: Create http tool.
  - `make_http_tool.http_request(url: str, method: str='GET', body: str='', timeout: float=20.0) -> Dict[str, Any]` — L33: Call an allowlisted external HTTP API.

## `src/tools/search.py`

Web search with a response cache, retries and provider fallback.

### `class SearchCache` — L19

LRU + TTL cache for search responses.

- `SearchCache.__init__(self, max_size: int=256, ttl: float=900.0)` — L21: Initialize SearchCache.
- `SearchCache.get(self, key: str) -> Optional[Any]` — L30: Return a cached response if present and unexpired.
- `SearchCache.set(self, key: str, value: Any) -> None` — L46: Store a response and evict the least-recently-used entry.
- `SearchCache.stats(self) -> Dict[str, Any]` — L54: Stats.

- `_tavily(query: str, max_results: int, api_key: str, timeout: float, include_domains: Optional[List[str]]=None) -> List[Dict[str, Any]]` — L65: Search via the Tavily HTTP API.
- `_duckduckgo(query: str, max_results: int, include_domains: Optional[List[str]]=None) -> List[Dict[str, Any]]` — L93: Search via the DuckDuckGo (ddgs) client.
  - `_duckduckgo.run() -> List[Dict[str, Any]]` — L99: Run the main workflow.
- `make_search_tool(settings: Settings, cache: Optional[SearchCache]=None) -> Callable` — L128: Create search tool.
  - `make_search_tool.search(query: str, max_results: int=4, include_domains: Optional[List[str]]=None) -> Dict[str, Any]` — L142: Search the configured provider and return normalized results.

## `src/tools/sqlite_db.py`

Read-only business database tool.

- `_seed(path: Path) -> None` — L26: Create and seed the demo SQLite business database.
- `_authorizer(action, arg1, arg2, dbname, source)` — L68: SQLite authorizer that denies every non-read action.
- `_clean_sql(sql: str) -> str` — L82: Reject non-SELECT statements and multiple statements.
- `_query(db_path: str, sql: str, limit: int) -> Dict[str, Any]` — L92: Execute a read-only SQLite query with an authorizer.
- `cursor_description(conn: sqlite3.Connection, sql: str)` — L115: Cursor description.
- `make_sqlite_tools(settings: Settings) -> List[Callable]` — L122: Create sqlite tools.
  - `make_sqlite_tools.inspect_schema() -> Dict[str, Any]` — L129: Return the demo database schema and sample columns.
  - `make_sqlite_tools.query_sqlite(sql: str, limit: int=20) -> Dict[str, Any]` — L155: Run a read-only SQLite query with the authorizer.

## `src/tools/verify.py`

Deterministic grounding checks used by the writer/reviewer and evaluator.

- `citation_check(report: str, sources: List[Dict[str, Any]]) -> Dict[str, Any]` — L15: Citation check.
- `make_verify_tools() -> List[Callable]` — L36: Create verify tools.
  - `make_verify_tools.verify_citation(report: str, sources_json: str) -> Dict[str, Any]` — L39: Check that report citations map to known sources.
  - `make_verify_tools.extract_claims(text: str) -> Dict[str, Any]` — L48: Extract numeric/claim sentences for verification.

## `src/tools/web_reader.py`

Read a web page and extract clean text.

- `is_public_url(url: str) -> bool` — L24: Return whether public url.
- `_extract(html: str) -> tuple[str, str]` — L42: Extract the title and clean text from HTML.
- `make_reader_tool(settings: Settings) -> Callable` — L55: Create reader tool.
  - `make_reader_tool.read_page(url: str, max_chars: int=3000) -> Dict[str, Any]` — L64: Fetch a page and return its clean text.

## `src/utils/__init__.py`

(no docstring)


## `src/utils/logger.py`

Small, dependency-light logger used across the harness.

- `get_logger(name: str='harness', level: str='INFO') -> logging.Logger` — L12: Return logger.
- `quiet() -> None` — L29: Quiet.

## `src/utils/tokens.py`

Token counting helpers (tiktoken with a deterministic fallback).

- `_encoder(model: str)` — L17: Internal helper: encoder.
- `count_tokens(text: str, model: str='gpt-4o-mini') -> int` — L30: Count tokens.
- `count_message_tokens(messages: Iterable[dict], model: str='gpt-4o-mini') -> int` — L42: Count message tokens.

---

*模块级函数/类入口：110 个函数、86 个类；嵌套函数已展开。*