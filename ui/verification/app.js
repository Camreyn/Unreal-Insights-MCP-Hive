const state = {
  traces: [],
  selectedTraceId: null,
};

const el = {
  traceCount: document.getElementById("trace-count"),
  traceList: document.getElementById("trace-list"),
  compareLeft: document.getElementById("compare-left"),
  compareRight: document.getElementById("compare-right"),
  refreshButton: document.getElementById("refresh-button"),
  statusBanner: document.getElementById("status-banner"),
  overviewTitle: document.getElementById("overview-title"),
  overviewCards: document.getElementById("overview-cards"),
  spikeAnalysis: document.getElementById("spike-analysis"),
  slowFrames: document.getElementById("slow-frames"),
  hotspots: document.getElementById("hotspots"),
  traceSearchInput: document.getElementById("trace-search-input"),
  traceSearchButton: document.getElementById("trace-search-button"),
  traceSearchResults: document.getElementById("trace-search-results"),
  globalSearchInput: document.getElementById("global-search-input"),
  globalSearchButton: document.getElementById("global-search-button"),
  globalSearchResults: document.getElementById("global-search-results"),
  compareButton: document.getElementById("compare-button"),
  compareResults: document.getElementById("compare-results"),
};

async function fetchJson(url) {
  const response = await fetch(url);
  const data = await response.json();
  if (!response.ok || data.status === "error") {
    throw new Error(data.message || `Request failed: ${response.status}`);
  }
  return data;
}

function formatNumber(value, digits = 2) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return "—";
  }
  return Number(value).toLocaleString(undefined, { maximumFractionDigits: digits });
}

function formatSeconds(value) {
  if (value === null || value === undefined) {
    return "—";
  }
  return `${formatNumber(value, 6)}s`;
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function setStatus(message) {
  el.statusBanner.textContent = message;
}

function renderTraceList() {
  el.traceCount.textContent = state.traces.length;
  el.traceList.innerHTML = state.traces.map((trace) => `
    <article class="trace-card ${trace.trace_id === state.selectedTraceId ? "active" : ""}" data-trace-id="${escapeHtml(trace.trace_id)}">
      <div class="chip-row">
        <span class="status-pill">${escapeHtml(trace.status)}</span>
        <span class="chip">${escapeHtml(trace.extractor_version || "unknown extractor")}</span>
      </div>
      <h3>${escapeHtml(trace.trace_name)}</h3>
      <div class="trace-meta">
        <span>Frames</span><strong>${formatNumber(trace.game_frame_count, 0)}</strong>
        <span>Events</span><strong>${formatNumber(trace.timing_event_count, 0)}</strong>
        <span>Warnings</span><strong>${formatNumber(trace.warning_count, 0)}</strong>
        <span>Coverage</span><strong>${formatNumber(trace.timing_event_frame_coverage, 0)}</strong>
      </div>
    </article>
  `).join("");

  el.traceList.querySelectorAll(".trace-card").forEach((card) => {
    card.addEventListener("click", () => {
      const traceId = card.dataset.traceId;
      loadTrace(traceId);
    });
  });
}

function populateCompareSelects() {
  const options = state.traces.map((trace) => `<option value="${escapeHtml(trace.trace_id)}">${escapeHtml(trace.trace_name)}</option>`).join("");
  el.compareLeft.innerHTML = options;
  el.compareRight.innerHTML = options;
  if (state.traces.length > 0) {
    el.compareLeft.value = state.traces[0].trace_id;
    el.compareRight.value = state.traces[Math.min(1, state.traces.length - 1)].trace_id;
  }
}

function metricCard(label, value) {
  return `
    <div class="metric-card">
      <span>${escapeHtml(label)}</span>
      <strong>${escapeHtml(value)}</strong>
    </div>
  `;
}

function renderOverview(traceId, payload) {
  const metadata = payload.summary.metadata || {};
  const spike = payload.spike || {};
  el.overviewTitle.textContent = `Trace ${traceId}`;
  el.overviewCards.innerHTML = [
    metricCard("Duration", formatSeconds(metadata.trace_duration_seconds)),
    metricCard("CPU Threads", formatNumber(metadata.cpu_thread_count, 0)),
    metricCard("Game Frames", formatNumber(metadata.game_frame_count, 0)),
    metricCard("Timers", formatNumber(metadata.timer_count_exported, 0)),
    metricCard("Indexed Events", formatNumber(metadata.timing_event_count, 0)),
    metricCard("Slowest/Average", spike.frame_vs_average_ratio ? `${formatNumber(spike.frame_vs_average_ratio, 1)}x` : "—"),
  ].join("");
}

function renderTable(columns, rows) {
  if (!rows || rows.length === 0) {
    return `<div class="empty-state">No rows available.</div>`;
  }
  const head = columns.map((col) => `<th>${escapeHtml(col.label)}</th>`).join("");
  const body = rows.map((row) => `
    <tr>
      ${columns.map((col) => `<td class="${col.mono ? "mono" : ""}">${escapeHtml(col.render ? col.render(row[col.key], row) : row[col.key])}</td>`).join("")}
    </tr>
  `).join("");
  return `<table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
}

function renderSpike(payload) {
  const spike = payload.spike || {};
  const slowest = spike.slowest_frame;
  if (!slowest) {
    el.spikeAnalysis.innerHTML = `<div class="empty-state">No spike analysis available.</div>`;
    return;
  }

  const dominantTimers = (spike.event_summary?.dominant_timers || []).slice(0, 5).map((timer) =>
    `<li><strong>${escapeHtml(timer.name)}</strong> total ${formatSeconds(timer.total_duration)} across ${formatNumber(timer.event_count, 0)} events</li>`
  ).join("");
  const dominantThreads = (spike.event_summary?.dominant_threads || []).slice(0, 5).map((thread) =>
    `<li><strong>${escapeHtml(thread.name)}</strong> total ${formatSeconds(thread.total_duration)} across ${formatNumber(thread.event_count, 0)} events</li>`
  ).join("");
  const topEvents = (spike.top_frame_events || []).slice(0, 8).map((event) =>
    `<li><span class="mono">${escapeHtml(event.thread_name || event.thread_id)}</span> :: ${escapeHtml(event.timer_name || event.timer_id)} for ${formatSeconds(event.duration)}</li>`
  ).join("");

  el.spikeAnalysis.innerHTML = `
    <div class="chip-row">
      <span class="chip">Frame ${escapeHtml(slowest.frame_index)}</span>
      <span class="chip">Duration ${formatSeconds(slowest.duration)}</span>
      <span class="chip">Severity ${spike.frame_vs_average_ratio ? `${formatNumber(spike.frame_vs_average_ratio, 1)}x average` : "—"}</span>
    </div>
    <p>${escapeHtml(spike.explanation || "")}</p>
    <div class="event-summary-grid">
      <div class="list-card">
        <h4>Dominant Timers</h4>
        <ul>${dominantTimers || "<li>No timer summary available.</li>"}</ul>
      </div>
      <div class="list-card">
        <h4>Dominant Threads</h4>
        <ul>${dominantThreads || "<li>No thread summary available.</li>"}</ul>
      </div>
    </div>
    <div class="list-card">
      <h4>Top Indexed Events In Slowest Frame</h4>
      <ul>${topEvents || "<li>No indexed timing events available.</li>"}</ul>
    </div>
  `;
}

function renderOverviewTables(payload) {
  el.slowFrames.innerHTML = renderTable(
    [
      { key: "frame_index", label: "Frame" },
      { key: "duration", label: "Duration", render: formatSeconds },
      { key: "start_time", label: "Start", render: formatSeconds },
      { key: "end_time", label: "End", render: formatSeconds },
    ],
    payload.slowest_frames || [],
  );

  el.hotspots.innerHTML = renderTable(
    [
      { key: "name", label: "Timer" },
      { key: "total_inclusive_time", label: "Total", render: formatSeconds },
      { key: "max_inclusive_time", label: "Max", render: formatSeconds },
      { key: "instance_count", label: "Count", render: (v) => formatNumber(v, 0) },
    ],
    payload.hotspots || [],
  );
}

function renderTraceSearch(payload) {
  const results = payload.results || {};
  const sections = [
    { title: "Timer Matches", rows: results.timers || [], key: "name", detail: (row) => `${formatSeconds(row.total_inclusive_time)} total` },
    { title: "Timing Event Matches", rows: results.timing_events || [], key: "timer_name", detail: (row) => `${escapeHtml(row.thread_name || row.thread_id)} | ${formatSeconds(row.duration)}` },
    { title: "Log Matches", rows: results.logs || [], key: "message", detail: (row) => `${escapeHtml(row.category || "log")} | ${formatSeconds(row.time_seconds)}` },
    { title: "Thread Matches", rows: results.threads || [], key: "name", detail: (row) => escapeHtml(row.group_name || "thread") },
  ];
  el.traceSearchResults.innerHTML = sections.map((section) => `
    <div class="list-card">
      <h4>${escapeHtml(section.title)}</h4>
      <ul>
        ${(section.rows.length ? section.rows.slice(0, 8).map((row) => `<li><strong>${escapeHtml(row[section.key] || "unnamed")}</strong> ${section.detail(row)}</li>`).join("") : "<li>No matches.</li>")}
      </ul>
    </div>
  `).join("");
}

function renderGlobalSearch(payload) {
  const matches = payload.matches || [];
  if (!matches.length) {
    el.globalSearchResults.innerHTML = `<div class="empty-state">No cross-trace matches found.</div>`;
    return;
  }
  el.globalSearchResults.innerHTML = matches.map((match) => `
    <div class="list-card">
      <h4>${escapeHtml(match.trace_name)}</h4>
      <ul>
        <li>Metadata match: ${match.metadata_match ? "yes" : "no"}</li>
        <li>Timer matches: ${formatNumber(match.timer_matches?.length || 0, 0)}</li>
        <li>Timing event matches: ${formatNumber(match.timing_event_matches?.length || 0, 0)}</li>
        <li>Log matches: ${formatNumber(match.log_matches?.length || 0, 0)}</li>
      </ul>
    </div>
  `).join("");
}

function renderCompare(payload) {
  const comparisonCards = (payload.comparison || []).map((item) => `
    <div class="metric-card">
      <span>${escapeHtml(item.key)}</span>
      <strong>${escapeHtml(formatNumber(item.left))} to ${escapeHtml(formatNumber(item.right))}</strong>
      <div>${escapeHtml(item.delta === null || item.delta === undefined ? "—" : `Δ ${formatNumber(item.delta)}`)}</div>
    </div>
  `).join("");

  const leftSummary = payload.slowest_game_frame_event_summary?.left || { dominant_timers: [], dominant_threads: [] };
  const rightSummary = payload.slowest_game_frame_event_summary?.right || { dominant_timers: [], dominant_threads: [] };

  function renderDominantList(title, summary) {
    return `
      <div class="list-card">
        <h4>${escapeHtml(title)}</h4>
        <ul>
          ${(summary.dominant_timers || []).slice(0, 5).map((row) =>
            `<li><strong>${escapeHtml(row.name)}</strong> ${formatSeconds(row.total_duration)} across ${formatNumber(row.event_count, 0)} events</li>`
          ).join("") || "<li>No dominant timer summary available.</li>"}
        </ul>
      </div>
    `;
  }

  el.compareResults.innerHTML = `
    <div class="metric-grid">${comparisonCards}</div>
    <div class="compare-grid">
      ${renderDominantList(`Slowest frame dominant timers: ${payload.left_trace_id}`, leftSummary)}
      ${renderDominantList(`Slowest frame dominant timers: ${payload.right_trace_id}`, rightSummary)}
    </div>
    <div class="list-card">
      <h4>Shared Hotspots</h4>
      <ul>
        ${(payload.top_hotspots?.shared_by_name || []).slice(0, 8).map((row) =>
          `<li><strong>${escapeHtml(row.name)}</strong> left ${formatSeconds(row.left_total_inclusive_time)}, right ${formatSeconds(row.right_total_inclusive_time)}</li>`
        ).join("") || "<li>No shared hotspot overlap found in the top set.</li>"}
      </ul>
    </div>
  `;
}

async function loadRegistry() {
  setStatus("Loading trace registry...");
  const payload = await fetchJson("/api/traces");
  state.traces = payload.traces || [];
  if (!state.selectedTraceId && state.traces.length) {
    state.selectedTraceId = state.traces[0].trace_id;
  }
  renderTraceList();
  populateCompareSelects();
  setStatus(`Loaded ${state.traces.length} trace${state.traces.length === 1 ? "" : "s"}.`);
  if (state.selectedTraceId) {
    await loadTrace(state.selectedTraceId);
  }
}

async function loadTrace(traceId) {
  state.selectedTraceId = traceId;
  renderTraceList();
  setStatus(`Loading trace ${traceId}...`);
  const payload = await fetchJson(`/api/traces/${encodeURIComponent(traceId)}/overview`);
  renderOverview(traceId, payload);
  renderSpike(payload);
  renderOverviewTables(payload);
  setStatus(`Loaded trace ${traceId}.`);
}

async function runTraceSearch() {
  if (!state.selectedTraceId) {
    return;
  }
  const query = el.traceSearchInput.value.trim();
  if (!query) {
    el.traceSearchResults.innerHTML = `<div class="empty-state">Enter a search term for the selected trace.</div>`;
    return;
  }
  setStatus(`Searching trace ${state.selectedTraceId} for "${query}"...`);
  const payload = await fetchJson(`/api/traces/${encodeURIComponent(state.selectedTraceId)}/search?q=${encodeURIComponent(query)}`);
  renderTraceSearch(payload);
  setStatus(`Search complete for "${query}".`);
}

async function runGlobalSearch() {
  const query = el.globalSearchInput.value.trim();
  if (!query) {
    el.globalSearchResults.innerHTML = `<div class="empty-state">Enter a search term to scan all traces.</div>`;
    return;
  }
  setStatus(`Searching all traces for "${query}"...`);
  const payload = await fetchJson(`/api/search-all?q=${encodeURIComponent(query)}`);
  renderGlobalSearch(payload);
  setStatus(`Global search complete for "${query}".`);
}

async function runCompare() {
  const left = el.compareLeft.value;
  const right = el.compareRight.value;
  if (!left || !right) {
    return;
  }
  setStatus(`Comparing ${left} and ${right}...`);
  const payload = await fetchJson(`/api/compare?left=${encodeURIComponent(left)}&right=${encodeURIComponent(right)}`);
  renderCompare(payload);
  setStatus(`Comparison loaded for ${left} vs ${right}.`);
}

el.refreshButton.addEventListener("click", () => {
  loadRegistry().catch((error) => setStatus(error.message));
});
el.traceSearchButton.addEventListener("click", () => {
  runTraceSearch().catch((error) => setStatus(error.message));
});
el.globalSearchButton.addEventListener("click", () => {
  runGlobalSearch().catch((error) => setStatus(error.message));
});
el.compareButton.addEventListener("click", () => {
  runCompare().catch((error) => setStatus(error.message));
});
el.traceSearchInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    runTraceSearch().catch((error) => setStatus(error.message));
  }
});
el.globalSearchInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    runGlobalSearch().catch((error) => setStatus(error.message));
  }
});

loadRegistry().catch((error) => {
  setStatus(`Failed to load verification UI: ${error.message}`);
});
