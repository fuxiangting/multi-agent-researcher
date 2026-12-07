"""One-off maintenance script: add concise docstrings to every function/class.

The repository is small enough that a deterministic generator plus a manual
override table gives useful, consistent documentation without an LLM pass.
Run from the project root:

    python scripts/add_docstrings.py

The script is idempotent: nodes that already have a docstring are skipped.
It refuses to edit one-line bodies (none exist in this repo at the time of
writing) because inserting a docstring there would require rewriting syntax.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Dict, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
TARGETS = [ROOT / "src", ROOT / "tests"]

CLASS_DOCS: Dict[str, str] = {
    "BaseAgent": "Agent base class: memory, tool registry, ReAct loop and deterministic guards.",
    "AgentConfig": "Configuration for a single agent.",
    "AgentRunResult": "Result of one ReAct run, including sources and guard flags.",
    "PlannerAgent": "Plans sub-questions, dispatches workers, merges results and composes the report.",
    "SearcherAgent": "Worker agent that performs iterative Agentic Search.",
    "ReaderAgent": "Reads pages and extracts grounded claims.",
    "WriterAgent": "Composes a cited report from findings and sources.",
    "SoloResearchAgent": "Single-agent baseline that owns search, reading and writing.",
    "ArchitectAgent": "Turns a requirement into a design and acceptance criteria.",
    "CoderAgent": "Implements the design, writes solution.py and runs smoke tests.",
    "ReviewerAgent": "Runs boundary tests and returns a structured review verdict.",
    "TunerAgent": "Applies review feedback and writes an optimized implementation.",
    "SubQuestion": "One planned sub-question with its worker, difficulty and model route.",
    "Plan": "A topic decomposition produced by the planner.",
    "ResearchResult": "Complete output of one research run.",
    "MessageType": "The four A2A message types.",
    "A2AMessage": "Strict A2A JSON envelope with idempotency and correlation fields.",
    "ProtocolError": "Raised when an A2A envelope violates the wire schema.",
    "IdempotencyStore": "Exactly-once execution ledger keyed by message_id.",
    "HeartbeatMonitor": "Tracks worker liveness and reports dead agents.",
    "MessageBus": "Async A2A mailbox/request-reply bus with idempotency and heartbeats.",
    "Endpoint": "A registered agent mailbox and its background tasks.",
    "ToolError": "Base exception for tool-layer failures.",
    "PermissionDenied": "Raised when an agent is not allowed to call a tool.",
    "ValidationError": "Raised when tool arguments violate the JSON schema.",
    "RateLimitExceeded": "Raised when a tool exceeds its per-agent rate limit.",
    "CircuitOpen": "Raised when a tool circuit breaker is open.",
    "ToolSpec": "Tool metadata plus its OpenAI function schema.",
    "ToolResult": "Normalized result of one tool execution.",
    "AuditLog": "Append-only JSONL audit sink for tool calls.",
    "RateLimiter": "Sliding-window per-agent rate limiter.",
    "ToolRegistry": "Tool schema validation, permissions, rate limits, retries, circuit breaker and audit.",
    "Embedder": "Abstract text embedding interface.",
    "LocalHashEmbedding": "Deterministic local bag-of-features embedding for offline mode.",
    "OpenAIEmbedding": "OpenAI-compatible embedding client (SiliconFlow/Jina/OpenAI).",
    "MemoryRecord": "One stored memory item with an id and metadata.",
    "LongTermMemory": "FAISS-backed episodic vector store.",
    "LLMSummarizer": "LLM-backed context compressor with an extractive fallback.",
    "CompactionResult": "Statistics for one memory compaction pass.",
    "LayeredMemory": "Three-level memory: short-term, semantic summaries and FAISS long-term.",
    "ModelRoute": "Difficulty classification plus the selected model and reasons.",
    "ModelRouter": "Deterministic difficulty classifier and tier/model selector.",
    "ToolCall": "One normalized tool call from the LLM.",
    "LLMResponse": "Normalized LLM response, usage, provider and tier metadata.",
    "LLMClient": "Abstract async chat-completion client.",
    "OpenAILLM": "Async OpenAI-compatible chat-completion client.",
    "MockContext": "Context passed to deterministic mock LLM handlers.",
    "MockLLM": "Deterministic, scriptable LLM used by the offline demo and tests.",
    "RoutingLLM": "Dispatches chat calls to per-tier provider clients.",
    "Event": "One observability event.",
    "EventBus": "In-process pub/sub event bus with an optional JSONL trace sink.",
    "MetricsCollector": "Aggregates counters, tokens, cost and latency from events.",
    "TokenBudget": "Per-task token budget.",
    "CostBudget": "Per-run cost budget.",
    "Deadline": "Wall-clock deadline helper.",
    "Checkpointer": "SQLite + JSON persistence for runs and checkpoints.",
    "GraphNode": "One workflow node with retry/timeout/visit bounds.",
    "GraphEdge": "A directed edge with an optional state condition.",
    "WorkflowGraph": "Self-built workflow/loop graph with checkpoints and resume.",
    "GraphLoopError": "Raised when a graph node exceeds its visit limit.",
    "HarnessRuntime": "Run-scoped composition root: events, metrics, checkpoint, research/software.",
    "RuntimeMonitor": "Builds runtime health snapshots and periodic health events.",
    "QualityScore": "Four-dimensional report quality score.",
    "HeuristicJudge": "Deterministic four-dimensional report quality judge.",
    "LLMJudge": "LLM-as-Judge with deterministic heuristic fallback.",
    "EvaluationReport": "Five-part evaluation report.",
    "Evaluator": "Five-part evaluation: completion, quality, tool efficiency, stability, cost.",
    "EvolutionAction": "One diagnosed policy change.",
    "Playbook": "Versioned self-evolution policy.",
    "PlaybookStore": "Persists the current playbook and its history.",
    "SelfEvolutionEngine": "Diagnose -> propose -> A/B -> promote/reject.",
    "SearchResult": "One normalized web search result.",
    "SearchCache": "LRU + TTL cache for search responses.",
    "Workspace": "Sandboxed workspace path resolver.",
    "CodeValidationError": "Raised when generated Python fails the AST whitelist.",
    "ScenarioResult": "Result of one demo scenario.",
    "_DummyWorker": "Minimal A2A worker used by the A2A demo.",
    "_LoopAgent": "Minimal tool-using agent used by the guard demo.",
}

CLASS_METHOD_DOCS: Dict[Tuple[str, str], str] = {
    ("BaseAgent", "run_react"): "Run the ReAct loop with max-step, repeat-pattern and token-budget guards.",
    ("BaseAgent", "handle_message"): "Handle an A2A message and return a correlated reply.",
    ("BaseAgent", "_chat"): "Call the LLM and emit an llm_call trace event.",
    ("BaseAgent", "_force_final"): "Force a no-tool final answer when a guard triggers.",
    ("BaseAgent", "_collect_sources"): "Collect read/structured sources from a tool observation.",
    ("BaseAgent", "_estimate_confidence"): "Estimate confidence from the final answer text.",
    ("LayeredMemory", "compact"): "Compress middle history into a semantic summary and FAISS long-term vectors.",
    ("LayeredMemory", "get_messages"): "Build the LLM context under the hard token budget.",
    ("LayeredMemory", "recall"): "Embed the query and retrieve relevant long-term memory.",
    ("LongTermMemory", "add"): "Embed and store records in the FAISS index.",
    ("LongTermMemory", "search"): "Embed the query and return the top-k FAISS hits.",
    ("ToolRegistry", "execute"): "Validate, authorize, rate-limit and execute a tool call.",
    ("ToolRegistry", "_granted"): "Resolve the permission set for an agent (workers inherit searcher).",
    ("MessageBus", "publish"): "Serialize, validate and route an A2A message.",
    ("MessageBus", "request"): "Send a request and await its correlated reply.",
    ("MessageBus", "send_task"): "Dispatch a task and await the worker result.",
    ("MessageBus", "_consume"): "Consume one agent mailbox until the bus stops.",
    ("MessageBus", "_handle"): "Apply idempotency, invoke the agent and publish its reply.",
    ("PlannerAgent", "plan"): "Decompose a topic into routed sub-questions.",
    ("PlannerAgent", "research"): "Run the full research pipeline with the selected architecture.",
    ("PlannerAgent", "_research_mq"): "Dispatch tasks through the A2A message bus and collect results.",
    ("PlannerAgent", "_compose"): "Deduplicate results, canonicalize sources and compose the report.",
    ("WorkflowGraph", "run"): "Execute the graph with checkpointing, loops and optional resume.",
    ("GraphNode", "__init__"): "Create a graph node with retry/timeout/visit policies.",
    ("Checkpointer", "save_checkpoint"): "Persist a node checkpoint for crash recovery.",
    ("HarnessRuntime", "research"): "Run the research pipeline for this run.",
    ("HarnessRuntime", "software"): "Run the architect -> coder -> reviewer -> tuner graph.",
    ("HarnessRuntime", "software_langgraph"): "Run the software chain with the optional LangGraph backend.",
    ("Evaluator", "evaluate"): "Compute the five-part evaluation report.",
    ("HeuristicJudge", "judge"): "Score coverage, relevance, citation and structure deterministically.",
    ("SelfEvolutionEngine", "diagnose"): "Turn evaluation metrics into policy actions.",
    ("SelfEvolutionEngine", "propose"): "Create a candidate playbook from diagnosed actions.",
    ("SelfEvolutionEngine", "decide"): "Compare current/candidate reports with score and cost guardrails.",
    ("ModelRouter", "classify"): "Classify task difficulty and select a model tier.",
    ("RoutingLLM", "chat"): "Dispatch the call to the provider configured for the tier.",
    ("OpenAILLM", "chat"): "Send a chat completion to an OpenAI-compatible endpoint.",
    ("MockLLM", "chat"): "Return a deterministic mock response for offline tests.",
    ("OpenAIEmbedding", "embed"): "Call the embedding endpoint and return normalized vectors.",
    ("LocalHashEmbedding", "embed"): "Hash texts into fixed-dimensional normalized vectors.",
    ("SearchCache", "get"): "Return a cached response if present and unexpired.",
    ("SearchCache", "set"): "Store a response and evict the least-recently-used entry.",
    ("Workspace", "resolve"): "Resolve a relative path and reject workspace escapes.",
    ("Workspace", "write"): "Write a file after extension, size and Python safety checks.",
}

PRIVATE_DOCS: Dict[str, str] = {
    "_load_dotenv": "Load KEY=value lines from a project-root .env without overriding shell values.",
    "_expand": "Expand a ${ENV_VAR} placeholder.",
    "_merge_dataclass": "Copy known YAML keys onto a dataclass instance.",
    "_env": "Read an environment variable with a default.",
    "_json_type": "Map a Python annotation to a JSON-schema type.",
    "_type_ok": "Check a value against a JSON-schema primitive type.",
    "_normalize": "Normalize a tool result to a truncated string.",
    "_granted": "Resolve the permission set for an agent.",
    "_emit": "Emit an event if an event bus is attached.",
    "_audit": "Write one tool audit record.",
    "_consume": "Consume one agent mailbox until the bus stops.",
    "_handle": "Apply idempotency and invoke an agent.",
    "_publish_reply": "Publish a reply to an original message.",
    "_heartbeat_loop": "Publish periodic heartbeats for one agent.",
    "_monitor_loop": "Detect agents that stopped heartbeating.",
    "_make_workers": "Create the searcher worker pool for one run.",
    "_make_writer": "Create the writer agent for one run.",
    "_setup_mq": "Create the message bus, workers and writer for MQ mode.",
    "_teardown_mq": "Stop the message bus and background tasks.",
    "_parse_plan": "Parse and validate the planner JSON, or return None.",
    "_heuristic_plan": "Deterministic fallback decomposition when the LLM plan is invalid.",
    "_annotate_routes": "Attach difficulty, tier and model to every sub-question.",
    "_research_single": "Run the single-agent baseline.",
    "_research_direct": "Run workers via direct method calls (generation 2).",
    "_research_mq": "Run workers through the A2A message bus (generation 3).",
    "_pick_worker": "Choose the next alive worker, degrading if all are dead.",
    "_compose": "Merge worker results and ask the writer for a cited report.",
    "_canonical_sources": "Deduplicate sources by URL and assign S1..Sn ids.",
    "_verify_citations": "Return citation ids that do not exist in the source list.",
    "_collect_sources": "Collect read/structured sources from a tool observation.",
    "_estimate_confidence": "Estimate confidence from the final answer text.",
    "_canonical": "Canonicalize tool arguments for repeat detection.",
    "_chat": "Call the LLM and emit a trace event.",
    "_force_final": "Force a no-tool final answer when a guard triggers.",
    "_groups": "Group messages so tool_calls and tool results are never split.",
    "_summarize": "Summarize a batch of old messages.",
    "_semantic_tokens": "Count tokens in the semantic summary layer.",
    "_auto_truncate": "Hard-trim a single oversized message.",
    "_ensure_index": "Create or resize the FAISS index for a vector dimension.",
    "_tokens": "Tokenize ASCII words, CJK characters and CJK bigrams.",
    "_embed_one": "Hash one text into a normalized local vector.",
    "_extract": "Extract the title and clean text from HTML.",
    "_tavily": "Search via the Tavily HTTP API.",
    "_duckduckgo": "Search via the DuckDuckGo (ddgs) client.",
    "_github_search": "Call the GitHub repository search API.",
    "_arxiv_search": "Call the arXiv Atom API.",
    "_playwright_extract": "Open a page with Playwright and extract its text.",
    "_allowlist": "Return the HTTP host allowlist from the environment.",
    "_seed": "Create and seed the demo SQLite business database.",
    "_authorizer": "SQLite authorizer that denies every non-read action.",
    "_clean_sql": "Reject non-SELECT statements and multiple statements.",
    "_query": "Execute a read-only SQLite query with an authorizer.",
    "_normalize": "Lowercase and normalize fixture text.",
    "_topic_for": "Find the fixture topic matching a text.",
    "_score": "Score a fixture document against a query.",
    "_text": "Convert a value to a string safely.",
    "_all_text": "Join all message contents for prompt parsing.",
    "_task_text": "Return the original task text, skipping harness/recall messages.",
    "_tool_messages": "Return tool observation contents in order.",
    "_json": "Parse a tool observation payload as JSON, returning None on failure.",
    "_last_json": "Return the most recent parsed tool observation.",
    "_sentences": "Split text into the first N non-trivial sentences.",
    "_extract_topic": "Extract a topic name from a prompt.",
    "_urls": "Extract URLs from text.",
    "_strip_urls": "Replace URLs with a reference note.",
    "_slug": "Create a filesystem-safe slug.",
    "_prepare": "Clone settings and redirect output/checkpoint/trace paths.",
    "_avg": "Average an evaluation metric across reports.",
    "_suite_line": "Format a one-line evaluation summary.",
    "_run_suite": "Run a topic suite with one playbook.",
    "_retry_call": "Retry a transient network call with linear backoff.",
}

PREFIX_RULES = [
    ("get_", "Return {rest}."),
    ("set_", "Set {rest}."),
    ("add_", "Add {rest}."),
    ("remove_", "Remove {rest}."),
    ("delete_", "Remove {rest}."),
    ("is_", "Return whether {rest}."),
    ("has_", "Return whether {rest}."),
    ("make_", "Create {rest}."),
    ("build_", "Build {rest}."),
    ("run_", "Run {rest}."),
    ("parse_", "Parse {rest}."),
    ("format_", "Format {rest}."),
    ("save_", "Persist {rest}."),
    ("load_", "Load {rest}."),
    ("register", "Register {rest}."),
    ("to_", "Convert to {rest}."),
    ("from_", "Build from {rest}."),
    ("validate", "Validate inputs and raise on violations."),
]


def humanize(name: str) -> str:
    """Turn snake_case into a readable phrase."""
    return name.strip("_").replace("_", " ")


def class_doc(name: str) -> str:
    """Return a class docstring."""
    if name in CLASS_DOCS:
        return CLASS_DOCS[name]
    if name.endswith(("Error", "Exceeded", "Denied")):
        return "Raised when a domain rule is violated."
    if name.endswith(("Settings", "Config")):
        return f"Configuration for {humanize(name)}."
    if name.endswith(
        (
            "Result", "Report", "Score", "State", "Route", "Record", "Item",
            "Message", "Event", "Action", "Plan", "Spec", "Endpoint",
            "Node", "Edge", "Playbook", "Context", "Call", "Response",
        )
    ):
        return f"Data model for {humanize(name)}."
    return f"{humanize(name)}."


def function_doc(name: str, class_name: Optional[str]) -> str:
    """Return a function docstring, preferring manual overrides."""
    if class_name and (class_name, name) in CLASS_METHOD_DOCS:
        return CLASS_METHOD_DOCS[(class_name, name)]
    if name in PRIVATE_DOCS:
        return PRIVATE_DOCS[name]
    if name == "__init__":
        return f"Initialize {class_name or 'the object'}."
    if name == "__call__":
        return "Execute the callable."
    if name == "__repr__":
        return "Return a debugging representation."
    if name.startswith("__") and name.endswith("__"):
        return f"Implement the {name.strip('_')} protocol method."
    base = humanize(name)
    for prefix, template in PREFIX_RULES:
        if name.startswith(prefix):
            rest = humanize(name[len(prefix):]) or base
            return template.format(rest=rest)
    if name.startswith("_"):
        return f"Internal helper: {base}."
    return f"{base.capitalize()}."


def parent_map(tree: ast.AST) -> Dict[ast.AST, ast.AST]:
    """Build a child -> parent map."""
    parents: Dict[ast.AST, ast.AST] = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parents[child] = parent
    return parents


def enclosing_class(node: ast.AST, parents: Dict[ast.AST, ast.AST]) -> Optional[str]:
    """Return the nearest enclosing class name, if any."""
    current = parents.get(node)
    while current is not None:
        if isinstance(current, ast.ClassDef):
            return current.name
        current = parents.get(current)
    return None


def process(path: Path) -> Tuple[int, int]:
    """Insert missing docstrings in one file; return (functions, classes)."""
    source = path.read_text(encoding="utf-8")
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        print(f"SKIP {path}: {exc}")
        return 0, 0
    parents = parent_map(tree)
    lines = source.splitlines(keepends=True)
    inserts = []  # (line_index, indent, doc)
    func_count = class_count = 0

    def insertion_line(first: ast.AST) -> int:
        """Line index before the first body statement (or its decorators)."""
        decorators = getattr(first, "decorator_list", None)
        if decorators:
            return decorators[0].lineno - 1
        return first.lineno - 1

    def is_block_body(first: ast.AST) -> bool:
        """True when the first body statement starts on its own indented line."""
        if first.lineno - 1 >= len(lines):
            return False
        line = lines[first.lineno - 1]
        # A normal block line is nothing but indentation before col_offset.
        return line[: first.col_offset].strip() == ""

    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            if ast.get_docstring(node):
                continue
            if not node.body:
                continue
            first = node.body[0]
            if not is_block_body(first):
                print(f"SKIP same-line-body class {path}:{node.lineno} {node.name}")
                continue
            indent = " " * first.col_offset
            inserts.append((insertion_line(first), indent, class_doc(node.name)))
            class_count += 1
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if ast.get_docstring(node):
                continue
            if not node.body:
                continue
            first = node.body[0]
            if not is_block_body(first):
                print(f"SKIP same-line-body function {path}:{node.lineno} {node.name}")
                continue
            indent = " " * first.col_offset
            doc = function_doc(node.name, enclosing_class(node, parents))
            inserts.append((insertion_line(first), indent, doc))
            func_count += 1

    if not inserts:
        return 0, 0
    # Insert bottom-up so earlier line indices remain valid.
    for line_index, indent, doc in sorted(inserts, key=lambda x: x[0], reverse=True):
        safe = doc.replace('"""', "'''").strip()
        lines.insert(line_index, f'{indent}"""{safe}"""\n')
    path.write_text("".join(lines), encoding="utf-8")
    return func_count, class_count


def main() -> None:
    total_f = total_c = 0
    for root in TARGETS:
        for path in sorted(root.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            f, c = process(path)
            if f or c:
                print(f"{path.relative_to(ROOT)}: +{f} functions, +{c} classes")
            total_f += f
            total_c += c
    print(f"done: +{total_f} function docstrings, +{total_c} class docstrings")


if __name__ == "__main__":
    main()
