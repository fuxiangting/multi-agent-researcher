/* Dashboard controller: starts a run, consumes SSE, renders timeline/metrics/report. */
(() => {
  "use strict";

  const $ = (sel) => document.querySelector(sel);
  const state = {
    config: null,
    topics: [],
    tab: "research",
    architecture: "mq",
    running: false,
    runId: null,
    source: null,
    result: null,
    reportText: "",
    startedAt: 0,
    lastTs: 0,
    eventCount: 0,
    metrics: { tokens: 0, cost: 0, tools: 0, toolFailures: 0, a2a: 0, llm: 0 },
  };

  /* ------------------------------------------------------------------ setup */
  document.addEventListener("DOMContentLoaded", () => {
    bindTabs();
    bindControls();
    loadConfig();
  });

  async function loadConfig() {
    try {
      const res = await fetch("/api/config");
      const data = await res.json();
      state.config = data.config;
      state.topics = data.topics || [];
      renderTopStatus(data.config);
      renderTopicChips(state.topics);
      if (data.capabilities && data.capabilities.real === false) {
        const real = $("#mode option[value='real']");
        if (real) {
          real.disabled = true;
          real.textContent = "真实 API（未配置 Key）";
        }
      }
    } catch (err) {
      $("#topStatus").innerHTML = `<span class="badge real">无法连接后端: ${escapeHtml(err.message)}</span>`;
    }
  }

  function renderTopStatus(c) {
    if (!c) return;
    const modeLabel = c.mode === "offline" ? "离线演示" : "真实 API";
    const tierTitle = Object.entries(c.tiers || {})
      .map(([k, v]) => `${k}: ${v.provider}/${v.model}${v.tool_model ? " tool=" + v.tool_model : ""}`)
      .join("\n");
    $("#topStatus").innerHTML = `
      <span class="badge ${c.mode}">${modeLabel}</span>
      <span class="badge subtle" title="Provider">${escapeHtml(c.provider)}</span>
      <span class="badge subtle" title="${escapeHtml(tierTitle)}">${escapeHtml(c.hard_model)}</span>
      <span class="badge subtle">embedding: ${escapeHtml(c.embedding.provider)}/${escapeHtml(c.embedding.model)}</span>
    `;
  }

  function renderTopicChips(topics) {
    const box = $("#topicChips");
    box.innerHTML = "";
    topics.forEach((t) => {
      const b = document.createElement("button");
      b.className = "chip";
      b.textContent = t;
      b.onclick = () => { $("#topic").value = t; };
      box.appendChild(b);
    });
  }

  function bindTabs() {
    document.querySelectorAll(".tab").forEach((tab) => {
      tab.addEventListener("click", () => {
        if (state.running) return;
        document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
        tab.classList.add("active");
        state.tab = tab.dataset.tab;
        const isResearch = state.tab === "research";
        const isSoftware = state.tab === "software";
        const isEvolution = state.tab === "evolution";
        $("#researchControls").classList.toggle("hidden", !isResearch);
        $("#softwareControls").classList.toggle("hidden", !isSoftware);
        $("#evolutionControls").classList.toggle("hidden", !isEvolution);
        $("#modeField").classList.toggle("hidden", isEvolution);
        $("#runBtn").textContent = isResearch
          ? "🚀 开始调研"
          : isSoftware
            ? "🚀 运行协作链"
            : "🧬 运行自进化 A/B";
        resetUI();
      });
    });
  }

  function bindControls() {
    document.querySelectorAll("#architecture button").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#architecture button").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.architecture = btn.dataset.value;
      });
    });
    $("#workers").addEventListener("input", (e) => { $("#workersVal").textContent = e.target.value; });
    $("#angles").addEventListener("input", (e) => { $("#anglesVal").textContent = e.target.value; });
    $("#mode").addEventListener("change", () => {
      $("#notice").textContent = $("#mode").value === "offline"
        ? "离线模式无需 API Key；使用确定性 Mock LLM + fixture 语料。"
        : "真实模式使用 config.yaml 的 Provider；若 402/超时，时间线会显示错误。";
    });
    $("#runBtn").addEventListener("click", startRun);
    $("#downloadBtn").addEventListener("click", downloadReport);
    $("#copyBtn").addEventListener("click", copyJson);
  }

  /* ------------------------------------------------------------------- run */
  async function startRun() {
    if (state.running) return;
    const kind = state.tab;
    const payload = { kind, mode: kind === "evolution" ? "offline" : $("#mode").value };
    if (kind === "research") {
      payload.topic = $("#topic").value.trim();
      payload.architecture = state.architecture;
      payload.workers = Number($("#workers").value);
      payload.plan_angles = Number($("#angles").value);
      if (!payload.topic) return flashNotice("请先输入调研主题");
    } else if (kind === "software") {
      payload.requirement = $("#requirement").value.trim();
      if (!payload.requirement) return flashNotice("请先输入需求");
    }

    resetUI();
    setRunning(true);
    try {
      const res = await fetch("/api/runs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) throw new Error(await res.text());
      const data = await res.json();
      state.runId = data.run_id;
      subscribe(data.run_id);
    } catch (err) {
      addEvent({ type: "run_error", ts: Date.now() / 1000, data: { error: err.message } });
      setRunning(false, "failed");
    }
  }

  function subscribe(runId) {
    if (state.source) state.source.close();
    const es = new EventSource(`/api/runs/${runId}/events`);
    state.source = es;
    es.onmessage = (msg) => {
      let ev;
      try { ev = JSON.parse(msg.data); } catch { return; }
      handleEvent(ev);
      if (ev.type === "run_result" || ev.type === "run_error") {
        es.close();
        state.source = null;
      }
    };
    es.onerror = () => {
      // EventSource retries automatically; the final replay closes it.
    };
  }

  function setRunning(running, status) {
    state.running = running;
    $("#runBtn").disabled = running;
    const labels = {
      research: "🚀 开始调研",
      software: "🚀 运行协作链",
      evolution: "🧬 运行自进化 A/B",
    };
    $("#runBtn").textContent = running ? "⏳ 运行中…" : (labels[state.tab] || "🚀 开始运行");
    const el = $("#runState");
    el.className = "run-state " + (running ? "running" : status || "idle");
    el.textContent = running ? "运行中" : (status === "done" ? "已完成" : status === "failed" ? "失败" : "空闲");
  }

  function resetUI() {
    if (state.source) { state.source.close(); state.source = null; }
    state.result = null;
    state.reportText = "";
    state.eventCount = 0;
    state.startedAt = Date.now();
    state.lastTs = state.startedAt;
    state.metrics = { tokens: 0, cost: 0, tools: 0, toolFailures: 0, a2a: 0, llm: 0 };
    resetMetrics();
    $("#timeline").innerHTML = "";
    $("#eventCount").textContent = "0 条事件";
    $("#metrics").classList.remove("hidden");
    $("#evalPanel").classList.add("hidden");
    $("#reportPanel").classList.add("hidden");
    $("#sourcesPanel").classList.add("hidden");
    $("#chainStrip").classList.add("hidden");
    $("#softwarePanel").classList.add("hidden");
    $("#analysisPanel").classList.add("hidden");
    $("#evolutionPanel").classList.add("hidden");
    $("#evalBars").innerHTML = "";
    $("#evalDetail").textContent = "";
    $("#reportBody").innerHTML = "";
    $("#sourceList").innerHTML = "";
    $("#sourcesMeta").textContent = "";
    $("#chainStrip").innerHTML = "";
    $("#swMeta").innerHTML = "";
    $("#swHistory").innerHTML = "";
    $("#swArtifacts").innerHTML = "";
    $("#swGraph").textContent = "";
    $("#analysisBody").innerHTML = "";
    $("#analysisMeta").textContent = "";
    $("#evoCompare").innerHTML = "";
    $("#evoActions").innerHTML = "";
    $("#evoNotes").innerHTML = "";
    $("#evoDecision").innerHTML = "";
  }

  function resetMetrics() {
    $("#mTokens").textContent = "0";
    $("#mCost").textContent = "$0.0000";
    $("#mTools").textContent = "0";
    $("#mA2A").textContent = "0";
    $("#mSources").textContent = "0";
    $("#mWall").textContent = "0.0s";
  }

  function flashNotice(text) {
    const el = $("#notice");
    const old = el.textContent;
    el.textContent = text;
    el.style.color = "var(--warn)";
    setTimeout(() => { el.textContent = old; el.style.color = ""; }, 2200);
  }

  /* --------------------------------------------------------------- events */
  function handleEvent(ev) {
    const data = ev.data || {};
    if (ev.type === "heartbeat") return;
    state.lastTs = (ev.ts || Date.now() / 1000) * 1000;

    if (ev.type === "web_config") {
      renderTopStatus(data);
    }
    if (ev.type === "llm_call") {
      state.metrics.tokens += Number(data.total_tokens || 0);
      state.metrics.cost += Number(data.cost_usd || 0);
      state.metrics.llm += 1;
    } else if (ev.type === "tool_call") {
      state.metrics.tools += 1;
      if (!data.ok) state.metrics.toolFailures += 1;
    } else if (ev.type === "a2a_sent" || ev.type === "a2a_received") {
      state.metrics.a2a += 1;
    }

    if (ev.type === "run_result") {
      state.result = data;
      const resultKind = ev.kind || data.kind;
      if (resultKind === "evolution") {
        renderEvolutionResult(data);
      } else if (resultKind === "software" || data.verdict !== undefined) {
        renderSoftwareResult(data);
        fetchAnalysis(ev.run_id || state.runId);
      } else {
        renderResearchResult(data);
        fetchAnalysis(ev.run_id || state.runId);
      }
      setRunning(false, "done");
    } else if (ev.type === "run_error") {
      setRunning(false, "failed");
    }

    addEvent(ev);
    updateMetrics();
  }

  function addEvent(ev) {
    const info = describe(ev);
    const cls = typeof info.cls === "function" ? info.cls(ev.data || {}) : info.cls || "dim";
    const card = document.createElement("div");
    card.className = `event ${cls}`;
    const ts = ev.ts ? new Date(ev.ts * 1000).toLocaleTimeString() : "";
    card.innerHTML = `
      <div class="icon">${info.icon}</div>
      <div class="body">
        <div class="title">${escapeHtml(info.title)}</div>
        <div class="detail">${escapeHtml(info.detail(ev.data || {}))}</div>
      </div>
      <div class="time">${ts}</div>
    `;
    const timeline = $("#timeline");
    timeline.appendChild(card);
    timeline.scrollTop = timeline.scrollHeight;
    state.eventCount += 1;
    $("#eventCount").textContent = `${state.eventCount} 条事件`;
  }

  function summaryText(s) {
    s = s || {};
    return `success=${Number(s.success_rate || 0).toFixed(2)} · quality=${Number(s.quality || 0).toFixed(3)} · ` +
      `coverage=${Number(s.coverage || 0).toFixed(2)} · citation=${Number(s.citation || 0).toFixed(2)}`;
  }

  function describe(ev) {
    const d = ev.data || {};
    const map = {
      run_started: { icon: "🚀", title: "开始运行", cls: "blue", detail: (x) => `${x.topic || ""} · ${x.architecture || ""}` },
      plan_created: {
        icon: "🧭", title: "规划完成", cls: "purple",
        detail: (x) => `${x.source || "llm"} · ${(x.subquestions || []).length} 个子问题\n` +
          (x.subquestions || []).map((q) => `${q.id || ""} [${q.difficulty || "?"}] ${q.model || ""} ${q.question || q.description || ""}`).join("\n")
      },
      model_routed: { icon: "🎚️", title: "模型路由", cls: "purple", detail: (x) => `${x.tier || x.difficulty || ""} → ${x.model || ""}${x.explicit ? " (planner)" : ""}` },
      a2a_sent: { icon: "📨", title: "A2A 发送", cls: "blue", detail: (x) => `${x.sender} → ${x.receiver} · ${x.msg_type}` },
      a2a_received: { icon: "📥", title: "A2A 接收", cls: "blue", detail: (x) => `${x.sender} → ${x.receiver} · ${x.msg_type}` },
      a2a_duplicate: { icon: "♻️", title: "幂等命中", cls: "warn", detail: (x) => `${x.message_id || ""} 已执行，返回缓存结果` },
      agent_dead: { icon: "💀", title: "Agent 失联", cls: "danger", detail: (x) => `${x.agent || ""} · ${x.reason || ""}` },
      tool_call: {
        icon: "🔧", title: "工具调用", cls: (x) => (x.ok ? "green" : "danger"),
        detail: (x) => `${x.tool || ""} ${x.ok ? "✓" : "✗"} · ${Number(x.latency || 0).toFixed(3)}s${x.error ? "\n" + x.error : ""}`
      },
      tool_denied: { icon: "⛔", title: "权限拒绝", cls: "danger", detail: (x) => `${x.agent || ""} → ${x.tool || ""}` },
      tool_invalid: { icon: "⚠️", title: "参数非法", cls: "warn", detail: (x) => `${x.tool || ""} · ${x.error || ""}` },
      llm_call: { icon: "🤖", title: "LLM 调用", cls: "blue", detail: (x) => `${x.model || ""} · ${x.tier || ""} · ${x.total_tokens || 0} tokens · ${Number(x.latency || 0).toFixed(2)}s` },
      memory_compacted: {
        icon: "🧠", title: "记忆压缩", cls: "purple",
        detail: (x) => `移除 ${x.removed_messages || 0} 条 · ${x.tokens_before || 0}→${x.tokens_after || 0} tokens · 长期记忆 +${x.long_term_added || 0}`
      },
      context_truncated: { icon: "✂️", title: "上下文裁剪", cls: "warn", detail: (x) => `${x.reason || ""}` },
      loop_detected: { icon: "🔁", title: "循环检测", cls: "warn", detail: (x) => `${x.tool || ""} 重复 ${x.count || 0} 次` },
      max_steps_reached: { icon: "🛑", title: "达到最大步数", cls: "warn", detail: (x) => `max_steps=${x.max_steps || ""}` },
      budget_exceeded: { icon: "💸", title: "预算耗尽", cls: "danger", detail: (x) => `${x.kind || ""} used=${x.used || ""}` },
      retry: { icon: "🔄", title: "重试", cls: "warn", detail: (x) => `${x.tool || x.task_id || ""} attempt=${x.attempt || ""}` },
      node_started: { icon: "🧩", title: "节点开始", cls: "blue", detail: (x) => `${x.node || ""} · visit ${x.visit || 1}` },
      node_finished: { icon: "✅", title: "节点完成", cls: "green", detail: (x) => `${x.node || ""}` },
      checkpoint_saved: { icon: "💾", title: "Checkpoint", cls: "dim", detail: (x) => `${x.node || ""} → ${x.next_node || ""} · ${x.status || ""}` },
      graph_started: { icon: "🕸️", title: "图开始", cls: "purple", detail: (x) => `${x.graph || ""} · entry=${x.entry || ""}` },
      graph_finished: { icon: "🏁", title: "图完成", cls: "green", detail: (x) => `${x.graph || ""} · ${x.nodes_visited || 0} nodes` },
      agent_finished: { icon: "🤖", title: "Agent 完成", cls: "green", detail: (x) => `${x.agent || ""} · ${x.steps || 0} steps · ${x.tokens || 0} tokens · ${x.tool_calls || 0} tools` },
      evaluation_finished: { icon: "📊", title: "评测完成", cls: "green", detail: (x) => `success=${x.success} · score=${x.score} · coverage=${x.coverage} · citation=${x.citation}` },
      evolution_baseline_started: { icon: "🧪", title: "基线 suite 开始", cls: "blue", detail: (x) => `${(x.topics || []).length} 个主题 · v${(x.playbook || {}).version}` },
      evolution_baseline_done: { icon: "📏", title: "基线评测完成", cls: "purple", detail: (x) => summaryText(x.summary) },
      evolution_diagnosed: { icon: "🩺", title: "诊断完成", cls: "warn", detail: (x) => `${(x.actions || []).length} 个动作 · ` + (x.actions || []).map((a) => a.key).join(", ") },
      evolution_candidate_started: { icon: "🧬", title: "候选版本开始", cls: "blue", detail: (x) => `v${(x.playbook || {}).version} · ${((x.playbook || {}).changelog || []).join("; ")}` },
      evolution_candidate_done: { icon: "📏", title: "候选评测完成", cls: "green", detail: (x) => summaryText(x.summary) },
      evolution_decided: { icon: "⚖️", title: "A/B 决策", cls: (x) => (x.promoted ? "green" : "danger"), detail: (x) => `${x.promoted ? "PROMOTED" : "REJECTED"} · ${x.reason || ""}` },
      run_finished: { icon: "🏁", title: "运行完成", cls: "green", detail: (x) => `elapsed=${Number(x.elapsed || 0).toFixed(2)}s · sources=${x.sources || 0}` },
      web_config: { icon: "⚙️", title: "运行配置", cls: "dim", detail: (x) => `${x.provider || ""} · ${x.model || ""} · embedding ${(x.embedding || {}).provider || ""}/${(x.embedding || {}).model || ""}` },
      run_result: { icon: "🎉", title: "结果已生成", cls: "green", detail: (x) => `${x.topic || x.requirement || ""}` },
      run_error: { icon: "❌", title: "运行失败", cls: "danger", detail: (x) => `${x.error || ""}` },
    };
    const info = map[ev.type];
    if (info) return info;
    return {
      icon: "•", title: ev.type,
      cls: "dim",
      detail: (x) => JSON.stringify(x).slice(0, 240),
    };
  }

  function updateMetrics() {
    const m = state.metrics;
    $("#mTokens").textContent = m.tokens.toLocaleString();
    $("#mCost").textContent = `$${m.cost.toFixed(4)}`;
    $("#mTools").textContent = `${m.tools}${m.toolFailures ? ` (${m.toolFailures}✗)` : ""}`;
    $("#mA2A").textContent = m.a2a;
    const wall = state.result && state.result.metrics
      ? state.result.metrics.wall_time
      : Math.max(0, (state.lastTs - state.startedAt) / 1000);
    $("#mWall").textContent = `${Number(wall || 0).toFixed(1)}s`;
  }

  /* --------------------------------------------------------------- results */
  function renderResearchResult(data) {
    state.reportText = data.report || "";
    state.metrics.sources = (data.sources || []).length;
    $("#mSources").textContent = state.metrics.sources;
    if (data.metrics) {
      state.metrics.tokens = Number(data.metrics.counters?.tokens || state.metrics.tokens);
      state.metrics.cost = Number(data.metrics.cost_usd || state.metrics.cost);
    }
    const evalData = data.evaluation;
    if (evalData) renderEval(evalData);
    renderSources(data);
    $("#reportPanel").classList.remove("hidden");
    $("#reportBody").innerHTML = mdToHtml(state.reportText || "（无报告）");
    updateMetrics();
  }

  function renderSources(data) {
    const sources = data.sources || [];
    const quality = (data.evaluation || {}).quality || {};
    const details = quality.details || {};
    const refs = details.references || [];
    const invalid = details.invalid_references || [];
    const links = details.source_links_in_text || 0;
    $("#sourcesPanel").classList.remove("hidden");
    $("#sourcesMeta").textContent =
      `${sources.length} 个来源 · refs ${refs.length} · invalid ${invalid.length} · links ${links}`;
    const items = sources.map((s) => `<div class="source-item">
      <span class="source-id">[${escapeHtml(s.id || "")}]</span>
      <div>
        <div class="source-title">${escapeHtml(s.title || "")}</div>
        <a class="source-url" href="${escapeHtml(s.url || "#")}" target="_blank" rel="noreferrer">${escapeHtml(s.url || "")}</a>
        <div class="source-tool">${escapeHtml(s.agent || s.tool || "")}</div>
      </div>
    </div>`).join("");
    const warnings = [];
    if (invalid.length) warnings.push(`无效引用: ${invalid.join(", ")}`);
    if ((data.citation_errors || []).length) warnings.push(`citation_errors: ${(data.citation_errors || []).join(", ")}`);
    $("#sourceList").innerHTML =
      (items || '<div class="plan-line">本次运行没有可溯源来源</div>') +
      (warnings.length ? `<div class="source-warning">${escapeHtml(warnings.join(" · "))}</div>` : "");
  }

  function renderEval(e) {
    const q = e.quality || {};
    const score = Number(q.score || 0);
    $("#evalPanel").classList.remove("hidden");
    $("#evalScore").textContent = score.toFixed(3);
    const ok = !!e.success;
    $("#evalSuccess").innerHTML = `<span class="verdict ${ok ? "pass" : "fail"}">${ok ? "SUCCESS" : "FAIL"}</span>`;
    const rows = [
      ["coverage", Number(q.coverage || 0)],
      ["relevance", Number(q.relevance || 0)],
      ["citation", Number(q.citation_traceability || 0)],
      ["structure", Number(q.structure_completeness || 0)],
    ];
    $("#evalBars").innerHTML = rows.map(([name, v]) => `
      <div class="bar-row">
        <span>${name}</span>
        <div class="bar"><i style="width:${Math.round(v * 100)}%"></i></div>
        <b>${v.toFixed(2)}</b>
      </div>`).join("");
    const s = e.stability || {};
    const eff = e.efficiency || {};
    $("#evalDetail").textContent =
      `tool_efficiency=${Number(e.tool_efficiency || 0).toFixed(2)} · tokens=${eff.tokens || 0} · cost=$${Number(eff.cost_usd || 0).toFixed(4)}\n` +
      `loop=${s.loop_detections || 0} · max_steps=${s.max_steps_reached || 0} · retry=${s.retries || 0} · citation_errors=${s.citation_unsupported || 0}`;
  }

  function renderSoftwareResult(data) {
    $("#sourcesPanel").classList.add("hidden");
    $("#reportPanel").classList.add("hidden");
    $("#softwarePanel").classList.remove("hidden");
    const verdict = data.verdict || {};
    const pass = !!verdict.pass;
    $("#swVerdict").innerHTML = `<span class="verdict ${pass ? "pass" : "fail"}">${pass ? "PASS" : "FAIL"}</span>`;
    $("#swMeta").innerHTML = `
      <span class="badge">iterations: ${data.iterations || 0}</span>
      <span class="badge">score: ${Number(verdict.score || 0).toFixed(2)}</span>
      <span class="badge">orchestrator: ${escapeHtml(data.orchestrator || "self")}</span>`;
    const history = (data.history || []).map((h) => `<span class="step">${escapeHtml(h.node || "")}</span>`);
    $("#swHistory").innerHTML = history.join('<span class="step">→</span>');
    $("#swArtifacts").innerHTML = (data.artifacts || [])
      .map((a) => `<span class="file">${escapeHtml(a)}</span>`).join("");
    $("#swGraph").textContent = data.graph || "";
  }

  /* ------------------------------------------------------------- analysis */
  async function fetchAnalysis(runId) {
    if (!runId) return;
    try {
      const res = await fetch(`/api/runs/${runId}/analysis`);
      if (!res.ok) return;
      renderAnalysis(await res.json());
    } catch { /* analysis is best-effort */ }
  }

  function distRow(label, value, max, title) {
    const pct = Math.max(2, Math.round((Number(value || 0) / Math.max(1, max)) * 100));
    return `<div class="dist-row" title="${escapeHtml(title || "")}">
      <span>${escapeHtml(label)}</span>
      <div class="bar"><i style="width:${pct}%"></i></div>
      <b>${value}</b>
    </div>`;
  }

  function renderAnalysis(a) {
    $("#analysisPanel").classList.remove("hidden");
    const tools = a.tools || [];
    const toolCalls = tools.reduce((sum, t) => sum + Number(t.calls || 0), 0);
    const modelCalls = (a.models || []).reduce((sum, m) => sum + Number(m.calls || 0), 0);
    const guardCount = Object.values(a.guards || {}).reduce((sum, v) => sum + Number(v || 0), 0);
    const mem = a.memory || {};
    $("#analysisMeta").textContent =
      `events ${a.total_events || 0} · A2A ${(a.a2a || {}).total || 0} · tools ${toolCalls}`;
    $("#chainStrip").classList.remove("hidden");
    $("#chainStrip").innerHTML = `
      <span class="kv">plan <b>${(a.plan || []).length}</b></span>
      <span class="kv">A2A <b>${(a.a2a || {}).total || 0}</b></span>
      <span class="kv">tools <b>${toolCalls}</b></span>
      <span class="kv">LLM <b>${modelCalls}</b></span>
      <span class="kv">memory <b>${mem.compactions || 0}</b></span>
      <span class="kv">guards <b>${guardCount}</b></span>`;
    const cards = [];

    if ((a.plan || []).length) {
      cards.push(`<div class="analysis-card"><h3>PLAN</h3>${
        a.plan.map((q) => `<div class="plan-line"><b>${escapeHtml(q.id)}</b> [${escapeHtml(q.difficulty || "?")}] ${escapeHtml(q.model || "")} · ${escapeHtml(q.question || "")}</div>`).join("")
      }</div>`);
    }

    const a2a = a.a2a || {};
    const typeKv = Object.entries(a2a.by_type || {})
      .map(([k, v]) => `<span class="kv">${escapeHtml(k)} <b>${v}</b></span>`).join("");
    const routes = (a2a.routes || []).slice(0, 5);
    const maxRoute = Math.max(1, ...routes.map((r) => Number(r.count || 0)));
    cards.push(`<div class="analysis-card"><h3>A2A</h3>
      <div class="analysis-kv">${typeKv || '<span class="kv">无</span>'}</div>
      ${routes.map((r) => distRow(r.route, r.count, maxRoute)).join("")}
    </div>`);

    const maxTool = Math.max(1, ...tools.map((t) => Number(t.calls || 0)));
    cards.push(`<div class="analysis-card"><h3>TOOLS</h3>${
      tools.length
        ? tools.map((t) => distRow(t.tool, t.calls, maxTool, `ok=${t.ok} failed=${t.failed} avg=${t.avg_latency}s`)).join("")
        : '<div class="plan-line">无工具调用</div>'
    }</div>`);

    const models = a.models || [];
    const maxModel = Math.max(1, ...models.map((m) => Number(m.calls || 0)));
    cards.push(`<div class="analysis-card"><h3>MODELS</h3>${
      models.length
        ? models.map((m) => distRow(m.model, m.calls, maxModel, `tokens=${m.tokens} cost=$${Number(m.cost_usd || 0).toFixed(4)}`)).join("")
        : '<div class="plan-line">无 LLM 调用</div>'
    }</div>`);

    if ((a.tiers || []).length) {
      cards.push(`<div class="analysis-card"><h3>TIERS</h3><div class="analysis-kv">${
        a.tiers.map((t) => `<span class="kv">${escapeHtml(t.tier)} <b>${t.calls}</b> · ${t.tokens} tok</span>`).join("")
      }</div></div>`);
    }

    cards.push(`<div class="analysis-card"><h3>MEMORY</h3><div class="analysis-kv">
      <span class="kv">compactions <b>${mem.compactions || 0}</b></span>
      <span class="kv">removed <b>${mem.removed_messages || 0}</b></span>
      <span class="kv">tokens saved <b>${mem.tokens_saved || 0}</b></span>
      <span class="kv">long-term +<b>${mem.long_term_added || 0}</b></span>
    </div></div>`);

    const guards = a.guards || {};
    const guardKv = Object.entries(guards)
      .filter(([, v]) => v)
      .map(([k, v]) => `<span class="kv">${escapeHtml(k)} <b>${v}</b></span>`).join("");
    cards.push(`<div class="analysis-card"><h3>GUARDS</h3><div class="analysis-kv">${
      guardKv || '<span class="kv">无异常</span>'
    }</div></div>`);

    const agents = a.agents || [];
    const maxAgent = Math.max(1, ...agents.map((x) => Number(x.tokens || 0)));
    cards.push(`<div class="analysis-card"><h3>AGENTS</h3>${
      agents.length
        ? agents.map((x) => distRow(x.agent, x.tokens, maxAgent, `runs=${x.runs} steps=${x.steps} tools=${x.tools}`)).join("")
        : '<div class="plan-line">无 Agent 统计</div>'
    }</div>`);

    $("#analysisBody").innerHTML = cards.join("");
  }

  /* ------------------------------------------------------------ evolution */
  function evoCard(role, item) {
    const s = item.summary || {};
    const p = item.playbook || {};
    const label = role === "candidate" ? `v${p.version} candidate` : `v${p.version} baseline`;
    return `<div class="evo-card ${role === "candidate" ? "candidate" : ""}">
      <div class="evo-head"><b>${escapeHtml(label)}</b><span>${escapeHtml(role)}</span></div>
      <div class="evo-score">${Number(s.quality || 0).toFixed(3)}</div>
      <div class="evo-metrics">
        <span class="kv">success <b>${Number(s.success_rate || 0).toFixed(2)}</b></span>
        <span class="kv">coverage <b>${Number(s.coverage || 0).toFixed(2)}</b></span>
        <span class="kv">citation <b>${Number(s.citation || 0).toFixed(2)}</b></span>
        <span class="kv">tokens <b>${s.tokens || 0}</b></span>
        <span class="kv">wall <b>${Number(s.wall_time || 0).toFixed(2)}s</b></span>
      </div>
    </div>`;
  }

  function evoBars(baseline, candidate) {
    const rows = [
      ["success", "success_rate"],
      ["quality", "quality"],
      ["coverage", "coverage"],
      ["citation", "citation"],
    ];
    return `<div class="evo-card"><h3>BASELINE vs CANDIDATE</h3><div class="evo-bars">${
      rows.map(([label, key]) => {
        const bv = Number((baseline.summary || {})[key] || 0);
        const cv = Number((candidate.summary || {})[key] || 0);
        return `<div class="evo-bar-row">
          <span>${label}</span>
          <div class="evo-bar"><i style="width:${Math.round(bv * 100)}%"></i></div>
          <div class="evo-bar candidate"><i style="width:${Math.round(cv * 100)}%"></i></div>
        </div>`;
      }).join("")
    }<div class="plan-line">左：baseline · 右：candidate</div></div></div>`;
  }

  function renderEvolutionResult(data) {
    $("#metrics").classList.add("hidden");
    $("#evalPanel").classList.add("hidden");
    $("#reportPanel").classList.add("hidden");
    $("#sourcesPanel").classList.add("hidden");
    $("#chainStrip").classList.add("hidden");
    $("#softwarePanel").classList.add("hidden");
    $("#analysisPanel").classList.add("hidden");
    $("#evolutionPanel").classList.remove("hidden");

    const decision = data.decision || {};
    $("#evoDecision").innerHTML = `<span class="verdict ${decision.promoted ? "pass" : "fail"}">${
      decision.promoted ? "PROMOTED" : "REJECTED"
    }</span>`;

    const baseline = data.baseline || {};
    const candidate = data.candidate || {};
    $("#evoCompare").innerHTML =
      evoCard("baseline", baseline) + evoCard("candidate", candidate) + evoBars(baseline, candidate);

    const actions = data.actions || [];
    $("#evoActions").innerHTML = `<table><thead><tr>
      <th>动作</th><th>旧 → 新</th><th>原因</th>
    </tr></thead><tbody>${actions.map((a) => `
      <tr>
        <td>${escapeHtml(a.key)}</td>
        <td><b>${escapeHtml(String((baseline.playbook || {})[a.key] ?? ""))} → ${escapeHtml(String(a.value))}</b></td>
        <td>${escapeHtml(a.reason || "")}</td>
      </tr>`).join("")}</tbody></table>`;

    const changelog = (data.changelog || []).map((c) => `<div>• ${escapeHtml(c)}</div>`).join("");
    const lessons = (data.lessons || []).map((l) => `<span class="lesson">${escapeHtml(l)}</span>`).join("");
    $("#evoNotes").innerHTML = `
      <div class="analysis-card"><h3>CHANGELOG</h3>${changelog || '<div class="plan-line">无</div>'}</div>
      <div class="analysis-card"><h3>LESSONS</h3>${lessons || '<div class="plan-line">无</div>'}</div>
      <div class="analysis-card"><h3>DECISION</h3>
        <div class="analysis-kv">
          <span class="kv">reason <b>${escapeHtml(decision.reason || "")}</b></span>
          <span class="kv">cost ratio <b>${Number(decision.cost_ratio || 0).toFixed(2)}</b></span>
          <span class="kv">active <b>v${data.active_version || 0}</b></span>
        </div>
        <div class="path">${escapeHtml(data.persisted || "")}</div>
      </div>`;
  }

  function mdToHtml(md) {
    const lines = String(md || "").split("\n");
    let html = "";
    let inList = false;
    const closeList = () => { if (inList) { html += "</ul>"; inList = false; } };
    for (const raw of lines) {
      let line = escapeHtml(raw);
      line = line
        .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
        .replace(/`([^`]+)`/g, "<code>$1</code>")
        .replace(/\[([^\]]+)\]\((https?:\/\/[^)]+)\)/g, '<a href="$2" target="_blank" rel="noreferrer">$1</a>');
      if (/^###\s+/.test(line)) { closeList(); html += `<h3>${line.replace(/^###\s+/, "")}</h3>`; }
      else if (/^##\s+/.test(line)) { closeList(); html += `<h2>${line.replace(/^##\s+/, "")}</h2>`; }
      else if (/^#\s+/.test(line)) { closeList(); html += `<h1>${line.replace(/^#\s+/, "")}</h1>`; }
      else if (/^\s*[-*]\s+/.test(line)) {
        if (!inList) { html += "<ul>"; inList = true; }
        html += `<li>${line.replace(/^\s*[-*]\s+/, "")}</li>`;
      } else if (!line.trim()) {
        closeList();
      } else {
        closeList();
        html += `<p>${line}</p>`;
      }
    }
    closeList();
    return html;
  }

  function downloadReport() {
    if (!state.reportText) return;
    const base = (state.result?.topic || state.result?.requirement || "report").slice(0, 40);
    const blob = new Blob([state.reportText], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${base.replace(/[^\w一-鿿-]+/g, "_")}.md`;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function copyJson() {
    if (!state.result) return;
    try {
      await navigator.clipboard.writeText(JSON.stringify(state.result, null, 2));
      const btn = $("#copyBtn");
      const old = btn.textContent;
      btn.textContent = "已复制";
      setTimeout(() => { btn.textContent = old; }, 1500);
    } catch { /* clipboard may be unavailable */ }
  }

  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }
})();
