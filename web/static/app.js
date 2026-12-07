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
        $("#researchControls").classList.toggle("hidden", !isResearch);
        $("#softwareControls").classList.toggle("hidden", isResearch);
        $("#runBtn").textContent = isResearch ? "🚀 开始调研" : "🚀 运行协作链";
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
    const payload = { kind, mode: $("#mode").value };
    if (kind === "research") {
      payload.topic = $("#topic").value.trim();
      payload.architecture = state.architecture;
      payload.workers = Number($("#workers").value);
      payload.plan_angles = Number($("#angles").value);
      if (!payload.topic) return flashNotice("请先输入调研主题");
    } else {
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
    $("#runBtn").textContent = running ? "⏳ 运行中…" : (state.tab === "research" ? "🚀 开始调研" : "🚀 运行协作链");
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
    $("#evalPanel").classList.add("hidden");
    $("#reportPanel").classList.add("hidden");
    $("#softwarePanel").classList.add("hidden");
    $("#evalBars").innerHTML = "";
    $("#evalDetail").textContent = "";
    $("#reportBody").innerHTML = "";
    $("#swMeta").innerHTML = "";
    $("#swHistory").innerHTML = "";
    $("#swArtifacts").innerHTML = "";
    $("#swGraph").textContent = "";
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
      if (data.kind === "software" || data.verdict !== undefined) {
        renderSoftwareResult(data);
      } else {
        renderResearchResult(data);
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
    $("#reportPanel").classList.remove("hidden");
    $("#reportBody").innerHTML = mdToHtml(state.reportText || "（无报告）");
    updateMetrics();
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
