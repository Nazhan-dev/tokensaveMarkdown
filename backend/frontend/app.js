"use strict";

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

const state = {
  health: null,
  config: null,
  providers: [],
  aiUsage: null,
  supported: [],
  jobs: [],
  selectedId: null,
  rawMarkdown: "",
  tab: "rendered",
  filter: "all",
  uploadRoute: "auto",
  watchers: new Map(),
};

const icons = {
  eye: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M2.5 12s3.5-6 9.5-6 9.5 6 9.5 6-3.5 6-9.5 6-9.5-6-9.5-6z"/><circle cx="12" cy="12" r="2.6"/></svg>',
  trash: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h16M9 7V5h6v2M6.5 7l.8 12h9.4l.8-12"/><path d="M10 11v4M14 11v4"/></svg>',
  retry: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M20 11a8 8 0 1 0-2.3 6.3"/><path d="M20 4v7h-7"/></svg>',
};

document.addEventListener("DOMContentLoaded", () => {
  init().catch((error) => {
    console.error(error);
    toast(`App failed to start: ${error.message}`, "error");
  });
});

async function init() {
  applyTheme(storedTheme());
  bindEvents();
  await Promise.allSettled([loadHealth(), loadConfig(), loadConverters(), loadJobs(), loadProviders(), loadAiUsage()]);
  updateSystemUI();
  renderQueue();
  if (!state.health) {
    toast("Backend not reachable. Start the app with run.bat, then refresh.", "error");
  }
}

function bindEvents() {
  const dropzone = $("#dropzone");
  const fileInput = $("#file-input");

  dropzone.addEventListener("click", () => fileInput.click());
  dropzone.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      fileInput.click();
    }
  });
  fileInput.addEventListener("change", () => {
    const files = Array.from(fileInput.files || []);
    if (files.length) uploadFiles(files);
    fileInput.value = "";
  });

  for (const type of ["dragenter", "dragover"]) {
    dropzone.addEventListener(type, (event) => {
      event.preventDefault();
      dropzone.classList.add("is-dragover");
    });
  }
  for (const type of ["dragleave", "dragend"]) {
    dropzone.addEventListener(type, () => dropzone.classList.remove("is-dragover"));
  }
  dropzone.addEventListener("drop", (event) => {
    event.preventDefault();
    dropzone.classList.remove("is-dragover");
    const files = Array.from(event.dataTransfer?.files || []);
    if (files.length) uploadFiles(files);
  });

  $("#queue").addEventListener("click", onQueueClick);
  $("#queue").addEventListener("keydown", onQueueKeydown);
  $("#clear-finished").addEventListener("click", clearFinished);
  $("#cache-clear").addEventListener("click", clearCache);
  $("#copy-md").addEventListener("click", copyMarkdown);
  $$(".filter-btn").forEach((button) => {
    button.addEventListener("click", () => setFilter(button.dataset.filter));
  });
  $$(".tab").forEach((tab) => {
    tab.addEventListener("click", () => setTab(tab.dataset.tab));
  });

  $("#theme-toggle").addEventListener("click", toggleTheme);
  $("#settings-btn").addEventListener("click", openSettings);
  $("#keychain-test").addEventListener("click", testKeychain);
  $("#ai-settings-save").addEventListener("click", saveAiSettings);
  $("#provider-settings").addEventListener("click", onProviderAction);
  $$(".route-btn").forEach((button) => {
    button.addEventListener("click", () => setUploadRoute(button.dataset.uploadRoute));
  });

  const settingsForm = $("#settings-form");
  settingsForm.addEventListener("submit", (event) => {
    if (event.submitter?.value !== "close") event.preventDefault();
  });

  const dialog = $("#settings-dialog");
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });

  $$(".mode-btn").forEach((button) => {
    button.addEventListener("click", async () => {
      if (button.dataset.mode === state.config?.mode) return;
      await setModeRemote(button.dataset.mode);
    });
  });
}

async function loadHealth() {
  const response = await fetch("/api/health", { cache: "no-store" });
  if (!response.ok) throw new Error(`Health check failed (${response.status})`);
  state.health = await response.json();
}

async function loadConfig() {
  const response = await fetch("/api/config", { cache: "no-store" });
  if (!response.ok) return;
  state.config = await response.json();
}

async function loadConverters() {
  const response = await fetch("/api/converters", { cache: "no-store" });
  if (!response.ok) return;
  const data = await response.json();
  state.supported = data.extensions || [];
}

async function loadProviders() {
  try {
    const response = await fetch("/api/providers", { cache: "no-store" });
    if (!response.ok) return;
    const data = await response.json();
    state.providers = data.providers || [];
    renderProviderSettings();
  } catch {
    state.providers = [];
  }
}

async function loadAiUsage() {
  try {
    const response = await fetch("/api/ai/usage", { cache: "no-store" });
    if (!response.ok) return;
    state.aiUsage = await response.json();
    renderAiUsage();
  } catch {
    /* usage is shown next time Settings opens or a job finishes */
  }
}

async function patchConfig(patch) {
  const response = await fetch("/api/config", {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(payload.detail || `Settings save failed (${response.status})`);
  }
  state.config = payload;
  if (state.health) state.health.mode = payload.mode;
  return payload;
}

async function loadJobs() {
  const response = await fetch("/api/jobs", { cache: "no-store" });
  if (!response.ok) return;
  const data = await response.json();
  state.jobs = data.jobs || [];
  for (const job of state.jobs) {
    if (job.status === "queued" || job.status === "running") watchJob(job.id);
  }
  if (!state.selectedId) {
    const finished = state.jobs.find((job) => job.status === "done");
    if (finished) selectJob(finished.id);
  }
  renderQueue();
}

function updateSystemUI() {
  const count = state.health?.supported?.length || state.supported.length;
  $("#format-badge").textContent = count ? `${count} formats` : "1.0 local";
  const mode = state.config?.mode || state.health?.mode || "local";
  setMode(mode === "assisted" ? "assisted" : "local");
  if (!state.health) return;

  $("#app-dir").textContent = state.health.app_dir || "unknown";
  $("#keychain-backend").textContent = state.health.keychain?.backend || "unknown";
  const keychainReady = Boolean(state.health.keychain?.available);
  $("#keychain-status").textContent = keychainReady ? "available" : "unavailable";
  $("#keychain-status").className = keychainReady ? "status-ok" : "status-bad";
  applyCacheStats(state.health.cache, state.health.history);
}

function applyCacheStats(cache, history) {
  if (cache) {
    $("#cache-entries").textContent = String(cache.entries ?? 0);
    $("#cache-size").textContent = fmtSize(cache.bytes ?? 0);
  }
  if (history) {
    $("#history-count").textContent = String(history.jobs ?? 0);
  }
}

/* Upload and conversion */

async function uploadFiles(files) {
  const batch = files.slice(0, 20);
  if (files.length > 20) toast("Only the first 20 files were added.", "error");
  toast(`Uploading ${batch.length} file${batch.length === 1 ? "" : "s"}…`, "info");

  const results = await Promise.allSettled(batch.map(uploadFile));
  const failures = results.filter((result) => result.status === "rejected");
  if (failures.length) {
    const first = failures[0].reason?.message || "unknown error";
    toast(`${failures.length} upload${failures.length === 1 ? "" : "s"} failed: ${first}`, "error");
  } else {
    toast(`${batch.length} file${batch.length === 1 ? "" : "s"} queued.`, "success");
  }
}

async function uploadFile(file) {
  const form = new FormData();
  form.append("file", file);
  if (state.uploadRoute === "ai") {
    form.append("ai_first", "true");
    form.append("confirmed_paid", "true");
  } else if (state.uploadRoute === "local") {
    form.append("keep_local", "true");
  }

  const response = await fetch("/api/jobs", { method: "POST", body: form });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.detail || `Upload failed (${response.status})`);
  }

  const job = await response.json();
  upsertJob(job);
  if (state.filter !== "all") setFilter("all");
  else renderQueue();
  watchJob(job.id);
  if (!state.selectedId) selectJob(job.id);
  return job;
}

function upsertJob(job) {
  const index = state.jobs.findIndex((item) => item.id === job.id);
  if (index >= 0) state.jobs[index] = job;
  else state.jobs.unshift(job);
  state.jobs.sort((a, b) => String(b.created_at || "").localeCompare(String(a.created_at || "")));
}

function watchJob(jobId) {
  if (state.watchers.has(jobId)) return;

  let closed = false;
  let source = null;
  let timer = null;

  const finish = () => {
    if (closed) return;
    closed = true;
    if (source) source.close();
    if (timer) clearInterval(timer);
    state.watchers.delete(jobId);
  };

  const apply = (job) => {
    if (closed) return;
    upsertJob(job);
    renderQueue();

    if (job.status !== "done" && job.status !== "error") return;

    const wasSelected = state.selectedId === job.id;
    finish();

    if (job.status === "done") {
      if (!state.selectedId) selectJob(job.id);
      else if (wasSelected) loadPreview(job);
    } else if (wasSelected) {
      renderErrorPreview(job);
    }
    refreshStorage();
    loadAiUsage();
  };

  const startPolling = () => {
    if (closed || timer) return;
    timer = setInterval(async () => {
      try {
        const job = await fetchJob(jobId);
        apply(job);
      } catch {
        /* keep polling while the server catches up */
      }
    }, 900);
  };

  state.watchers.set(jobId, { finish });

  if (window.EventSource) {
    source = new EventSource(`/api/jobs/${jobId}/events`);
    source.onmessage = (event) => {
      try {
        apply(JSON.parse(event.data));
      } catch {
        /* ignore malformed keepalive */
      }
    };
    source.addEventListener("end", finish);
    source.onerror = () => {
      if (closed) return;
      source.close();
      startPolling();
    };
  } else {
    startPolling();
  }
}

async function fetchJob(jobId) {
  const response = await fetch(`/api/jobs/${jobId}`, { cache: "no-store" });
  if (!response.ok) throw new Error("Job not found.");
  return response.json();
}

/* Queue rendering */

const FILTER_LABELS = { all: "All", working: "Working", ready: "Ready", failed: "Failed" };

function matchesFilter(job, filter) {
  if (filter === "ready") return job.status === "done";
  if (filter === "failed") return job.status === "error";
  if (filter === "working") return job.status === "queued" || job.status === "running";
  return true;
}

function setFilter(filter) {
  state.filter = FILTER_LABELS[filter] ? filter : "all";
  $$(".filter-btn").forEach((button) => {
    const active = button.dataset.filter === state.filter;
    button.classList.toggle("is-active", active);
    button.setAttribute("aria-pressed", String(active));
  });
  renderQueue();
}

function renderQueue() {
  const queue = $("#queue");
  const empty = $("#queue-empty");
  const visible = state.jobs.filter((job) => matchesFilter(job, state.filter));

  $("#queue-count").textContent = String(visible.length);
  $$(".filter-btn").forEach((button) => {
    const filter = button.dataset.filter;
    const count = state.jobs.filter((job) => matchesFilter(job, filter)).length;
    button.textContent = `${FILTER_LABELS[filter] || "All"} ${count}`;
  });

  empty.hidden = visible.length > 0;
  if (!visible.length) {
    empty.textContent = state.jobs.length
      ? `No ${FILTER_LABELS[state.filter].toLowerCase()} files.`
      : "No files yet. Drop one above to start.";
    queue.innerHTML = "";
    return;
  }

  queue.innerHTML = visible.map(jobCard).join("");
}

function jobCard(job) {
  const status = statusMeta(job);
  const selected = job.id === state.selectedId ? " is-selected" : "";
  const ext = extensionOf(job.filename);
  const type = fileType(ext);

  const tokenLine =
    job.markdown_tokens != null
      ? `~${fmtTokens(job.source_tokens)} → ~${fmtTokens(job.markdown_tokens)} tokens`
      : "";
  const saved = job.savings_pct != null ? `${Math.round(job.savings_pct)}% smaller` : "";
  const details = [fmtSize(job.size), `<span class="status-text ${status.cls}">${status.label}</span>`];
  if (job.engine) details.push(escapeHtml(job.engine));
  if (job.model) details.push(escapeHtml(job.model));
  if (job.ai_first) details.push("AI first");
  if (job.keep_local) details.push("Keep local");
  if (job.input_tokens != null || job.output_tokens != null) {
    details.push(`AI ~${fmtTokens(job.input_tokens)} → ~${fmtTokens(job.output_tokens)}`);
  }
  if (tokenLine) details.push(tokenLine);
  if (saved) details.push(saved);

  let note = "";
  if (job.error) {
    note = `<div class="job-error">${escapeHtml(job.error)}</div>`;
  } else if (job.warnings?.length) {
    const label = `${job.warnings.length} warning${job.warnings.length === 1 ? "" : "s"}`;
    note = `
      <details class="job-warnings">
        <summary>${label}</summary>
        <ul>${job.warnings.map((warning) => `<li>${escapeHtml(warning)}</li>`).join("")}</ul>
      </details>
    `;
  }

  const previewButton = job.status === "done"
    ? `<button type="button" class="icon-btn js-preview" title="Preview" aria-label="Preview ${escapeHtml(job.filename)}">${icons.eye}</button>`
    : "";
  const retryButton = job.status === "error"
    ? `<button type="button" class="icon-btn js-retry" title="Retry" aria-label="Retry ${escapeHtml(job.filename)}">${icons.retry}</button>`
    : "";

  return `
    <article class="job${selected}" data-id="${escapeHtml(job.id)}" tabindex="0" role="button" aria-label="${escapeHtml(job.filename)}, ${status.label}">
      <div class="file-icon type-${type}">${escapeHtml(ext)}</div>
      <div class="job-main">
        <div class="job-title-row">
          <span class="job-name">${escapeHtml(job.filename)}</span>
          ${job.cached ? '<span class="route-badge is-cache" title="Reused from the content cache">CACHED</span>' : ""}
          <span class="route-badge${job.route === "ai" ? " is-ai" : ""}" title="${job.route === "ai" ? `AI conversion${job.provider ? ` via ${escapeHtml(job.provider)}` : ""}${job.model ? ` (${escapeHtml(job.model)})` : ""}` : "Local conversion"}">${escapeHtml(String(job.route || "local").toUpperCase())}</span>
        </div>
        <div class="job-sub">${details.join(" · ")}</div>
        ${note}
      </div>
      <div class="job-end">
        ${previewButton}
        ${retryButton}
        <button type="button" class="icon-btn js-remove" title="Remove" aria-label="Remove ${escapeHtml(job.filename)}">${icons.trash}</button>
      </div>
    </article>
  `;
}

function onQueueClick(event) {
  const card = event.target.closest(".job");
  if (!card) return;
  const id = card.dataset.id;

  if (event.target.closest(".js-remove")) {
    event.stopPropagation();
    removeJob(id);
    return;
  }
  if (event.target.closest(".js-preview")) {
    event.stopPropagation();
    selectJob(id);
    return;
  }
  if (event.target.closest(".js-retry")) {
    event.stopPropagation();
    retryJob(id);
    return;
  }
  if (event.target.closest("details")) {
    return;
  }
  selectJob(id);
}

function onQueueKeydown(event) {
  const card = event.target.closest(".job");
  if (!card || event.target !== card) return;
  if (event.key === "Enter" || event.key === " ") {
    event.preventDefault();
    selectJob(card.dataset.id);
  }
}

/* Preview */

async function selectJob(jobId) {
  const job = state.jobs.find((item) => item.id === jobId);
  if (!job) return;

  state.selectedId = jobId;
  renderQueue();

  if (job.status === "done") {
    await loadPreview(job);
  } else if (job.status === "error") {
    renderErrorPreview(job);
  } else {
    renderPendingPreview(job);
  }
}

async function loadPreview(job) {
  try {
    const response = await fetch(job.result_url || `/api/jobs/${job.id}/result.md`, { cache: "no-store" });
    if (!response.ok) throw new Error("Could not load the Markdown result.");
    const markdown = await response.text();
    if (state.selectedId !== job.id) return;

    state.rawMarkdown = markdown;
    $("#preview-empty").hidden = true;
    $("#preview").hidden = false;
    $("#preview-actions").hidden = false;
    $("#preview-meta").innerHTML = previewMeta(job);
    $("#markdown-body").innerHTML = renderMarkdown(markdown);
    $("#raw-body").textContent = markdown;

    const stem = stripExtension(job.filename);
    $("#download-md").href = job.download_url || `/api/jobs/${job.id}/download`;
    $("#download-md").setAttribute("download", `${stem}.md`);
    $("#download-llm").href = job.export_llm_url || `/api/jobs/${job.id}/export/llm.md`;
    $("#download-llm").setAttribute("download", `${stem}.llm.md`);
    $("#download-chunks").href = job.export_chunks_url || `/api/jobs/${job.id}/export/chunks.zip`;
    $("#download-chunks").setAttribute("download", `${stem}.chunks.zip`);

    hardenLinks();
    setTab(state.tab);
    updateChunkInfo(job);
  } catch (error) {
    renderErrorPreview({ ...job, error: error.message });
  }
}

function renderPendingPreview(job) {
  state.rawMarkdown = "";
  $("#preview-empty").hidden = true;
  $("#preview").hidden = false;
  $("#preview-actions").hidden = true;
  $("#preview-meta").innerHTML = previewMeta(job);
  $("#markdown-body").innerHTML = `<p class="preview-placeholder">Converting ${escapeHtml(job.filename)}…</p>`;
  $("#raw-body").textContent = "";
  setTab("rendered");
}

function renderErrorPreview(job) {
  state.rawMarkdown = "";
  $("#preview-empty").hidden = true;
  $("#preview").hidden = false;
  $("#preview-actions").hidden = true;
  $("#preview-meta").innerHTML = previewMeta(job);
  $("#markdown-body").innerHTML = `
    <div class="preview-error">
      <strong>Conversion failed.</strong>
      <p>${escapeHtml(job.error || "Unknown error.")}</p>
    </div>
  `;
  $("#raw-body").textContent = "";
  setTab("rendered");
}

function clearPreview() {
  state.selectedId = null;
  state.rawMarkdown = "";
  $("#preview").hidden = true;
  $("#preview-empty").hidden = false;
  $("#preview-empty-text").textContent = "Select a finished file to preview its Markdown.";
  $("#preview-actions").hidden = true;
  $("#preview-meta").innerHTML = "";
  $("#markdown-body").innerHTML = "";
  $("#raw-body").textContent = "";
}

function previewMeta(job) {
  const routeLabel = String(job.route || "local").toUpperCase();
  const chips = [
    `<span class="chip ${job.route === "ai" ? "chip-warn" : "chip-accent"}">${escapeHtml(routeLabel)} route</span>`,
  ];
  if (job.engine) chips.push(`<span class="chip">${escapeHtml(job.engine)}</span>`);
  if (job.provider || job.model) {
    chips.push(`<span class="chip">${escapeHtml([job.provider, job.model].filter(Boolean).join(" / "))}</span>`);
  }
  if (job.ai_first) chips.push('<span class="chip">AI first</span>');
  if (job.keep_local) chips.push('<span class="chip">Keep local</span>');
  if (job.input_tokens != null || job.output_tokens != null) {
    chips.push(`<span class="chip">AI ~${fmtTokens(job.input_tokens)} → ~${fmtTokens(job.output_tokens)} tokens</span>`);
  }
  if (job.cached) chips.push(`<span class="chip chip-good">cache hit</span>`);
  if (job.markdown_tokens != null) {
    chips.push(
      `<span class="chip">~${fmtTokens(job.source_tokens)} → ~${fmtTokens(job.markdown_tokens)} tokens</span>`
    );
  }
  if (job.savings_pct != null) {
    chips.push(`<span class="chip chip-good">${Math.round(job.savings_pct)}% smaller</span>`);
  }
  chips.push('<span class="chip" id="chunk-chip" hidden></span>');
  if (job.warnings?.length) {
    chips.push(
      `<span class="chip chip-warn">${job.warnings.length} warning${job.warnings.length === 1 ? "" : "s"}</span>`
    );
  }

  const warnings = job.warnings?.length
    ? `<div class="warning-list">${job.warnings.map((warning) => `<div class="warning-item">${escapeHtml(warning)}</div>`).join("")}</div>`
    : "";

  return `<div class="chips">${chips.join("")}</div>${warnings}`;
}

async function updateChunkInfo(job) {
  const chip = $("#chunk-chip");
  if (!chip) return;
  chip.hidden = true;

  try {
    const response = await fetch(job.chunks_url || `/api/jobs/${job.id}/export/chunks`, { cache: "no-store" });
    if (!response.ok) return;
    const info = await response.json();
    if (state.selectedId !== job.id || !info.parts) return;
    chip.textContent = `${info.parts} chunk${info.parts === 1 ? "" : "s"} · ~${fmtTokens(info.total_tokens)} tokens`;
    chip.title = `Chunks fit about ${info.max_tokens} tokens each.`;
    chip.hidden = false;
  } catch {
    /* chunk stats are optional */
  }
}

function renderMarkdown(markdown) {
  if (!window.marked || !window.DOMPurify) {
    return `<pre>${escapeHtml(markdown)}</pre>`;
  }
  window.marked.setOptions({ gfm: true, breaks: false });
  const html = window.marked.parse(markdown);
  return window.DOMPurify.sanitize(html, { USE_PROFILES: { html: true } });
}

function hardenLinks() {
  for (const link of $$("#markdown-body a")) {
    link.rel = "noopener noreferrer";
    link.target = "_blank";
  }
}

function setTab(tab) {
  state.tab = tab === "raw" ? "raw" : "rendered";
  $$(".tab").forEach((button) => {
    const active = button.dataset.tab === state.tab;
    button.classList.toggle("is-active", active);
    button.setAttribute("aria-selected", String(active));
  });
  $("#markdown-body").hidden = state.tab !== "rendered";
  $("#raw-body").hidden = state.tab !== "raw";
}

async function copyMarkdown() {
  if (!state.rawMarkdown) return;
  try {
    await navigator.clipboard.writeText(state.rawMarkdown);
    toast("Markdown copied.", "success");
  } catch {
    toast("Clipboard access was blocked by the browser.", "error");
  }
}

/* Job actions */

async function retryJob(jobId) {
  const response = await fetch(`/api/jobs/${jobId}/retry`, { method: "POST" });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    toast(payload.detail || "Could not retry this job.", "error");
    return;
  }

  const job = await response.json();
  upsertJob(job);
  setFilter("all");
  watchJob(job.id);
  selectJob(job.id);
  toast(`Retrying ${job.filename}…`, "info");
}

async function removeJob(jobId) {
  const job = state.jobs.find((item) => item.id === jobId);
  if (!job) return;
  if (job.status === "queued" || job.status === "running") {
    toast("Wait for the conversion to finish before removing this file.", "error");
    return;
  }

  const response = await fetch(`/api/jobs/${jobId}`, { method: "DELETE" });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    toast(payload.detail || "Could not remove the job.", "error");
    return;
  }

  state.jobs = state.jobs.filter((item) => item.id !== jobId);
  if (state.selectedId === jobId) clearPreview();
  renderQueue();
  refreshStorage();
}

async function clearFinished() {
  const finished = state.jobs.filter((job) => job.status === "done" || job.status === "error");
  if (!finished.length) return;

  const response = await fetch("/api/jobs/clear-finished", { method: "POST" });
  if (!response.ok) {
    toast("Could not clear finished jobs.", "error");
    return;
  }
  const payload = await response.json().catch(() => ({}));

  const finishedIds = new Set(finished.map((job) => job.id));
  state.jobs = state.jobs.filter((job) => !finishedIds.has(job.id));
  if (finishedIds.has(state.selectedId)) clearPreview();
  renderQueue();
  refreshStorage();
  toast(`Cleared ${payload.removed ?? finished.length} finished job${finished.length === 1 ? "" : "s"}. Cached results were kept.`, "success");
}

async function clearCache() {
  const button = $("#cache-clear");
  button.disabled = true;
  try {
    const response = await fetch("/api/cache", { method: "DELETE" });
    if (!response.ok) throw new Error(`Cache clear failed (${response.status})`);
    const result = await response.json();
    applyCacheStats(result, state.health?.history);
    toast(`Cleared ${result.removed ?? 0} cached conversion${result.removed === 1 ? "" : "s"}.`, "success");
  } catch (error) {
    toast(error.message, "error");
  } finally {
    button.disabled = false;
  }
}

async function refreshStorage() {
  try {
    const response = await fetch("/api/health", { cache: "no-store" });
    if (!response.ok) return;
    state.health = await response.json();
    applyCacheStats(state.health.cache, state.health.history);
  } catch {
    /* the next job or settings open will try again */
  }
}

/* Settings */

async function openSettings() {
  await Promise.allSettled([loadConfig(), loadProviders(), loadAiUsage()]);
  populateSettings();
  const dialog = $("#settings-dialog");
  if (typeof dialog.showModal === "function") {
    if (!dialog.open) dialog.showModal();
  } else {
    dialog.setAttribute("open", "");
  }
}

function populateSettings() {
  $("#app-dir").textContent = state.health?.app_dir || "unknown";
  $("#keychain-backend").textContent = state.health?.keychain?.backend || "unknown";
  const ready = Boolean(state.health?.keychain?.available);
  const status = $("#keychain-status");
  status.textContent = ready ? "available" : "unavailable";
  status.className = ready ? "status-ok" : "status-bad";
  const budget = state.health?.limits?.chunk_tokens;
  $("#chunk-budget").textContent = budget
    ? `~${Number(budget).toLocaleString("en-US")} tokens`
    : "~2,000 tokens";

  const ai = state.config?.ai || {};
  $("#ai-default-provider").value = ai.default_provider || "google";
  $$(".ai-fallback").forEach((checkbox) => {
    checkbox.checked = (ai.fallback || []).includes(checkbox.value);
  });
  $("#ai-daily-cap").value = ai.daily_request_cap ?? 40;
  $("#ai-max-pages").value = ai.max_pages_per_job ?? 8;
  $("#ai-confirm-paid").checked = ai.confirm_before_paid !== false;
  $("#ai-warn-free").checked = state.config?.privacy?.warn_on_free_tier !== false;
  $("#ai-redact").value = (state.config?.privacy?.redact || []).join("\n");
  renderAiUsage();
  renderProviderSettings();

  applyCacheStats(state.health?.cache, state.health?.history);
  refreshStorage();
}

function renderAiUsage() {
  const node = $("#ai-usage");
  if (!node) return;
  const usage = state.aiUsage || state.health?.ai?.usage;
  if (!usage) {
    node.textContent = "—";
    return;
  }
  const cap = usage.daily_request_cap;
  node.textContent = cap == null || cap === ""
    ? `${usage.requests_today ?? 0} request(s)`
    : `${usage.requests_today ?? 0} / ${cap}`;
}

function providerState(status) {
  if (!status.enabled) return { label: "Disabled", cls: "" };
  if (status.configured) return { label: "Ready", cls: "tag-accent" };
  return { label: status.requires_key && !status.has_key ? "Needs key" : "Needs setup", cls: "tag-warn" };
}

function renderProviderSettings() {
  const container = $("#provider-settings");
  if (!container) return;
  if (!state.providers.length) {
    container.innerHTML = `<p class="hint">Provider settings are unavailable right now. Start the backend, then reopen Settings.</p>`;
    return;
  }

  container.innerHTML = state.providers.map((provider) => {
    const stateInfo = providerState(provider);
    const modelOptions = (provider.models || [])
      .map((model) => `<option value="${escapeHtml(model.id)}">${escapeHtml(model.label || model.id)}</option>`)
      .join("");
    const baseField = provider.id === "google"
      ? ""
      : `
        <label class="field">
          <span>Base URL</span>
          <input type="url" class="provider-base" value="${escapeHtml(provider.base_url || "")}" placeholder="${provider.id === "ollama" ? "http://127.0.0.1:11434" : "https://api.example.com/v1"}" spellcheck="false">
        </label>`;
    const keyPlaceholder = provider.has_key
      ? "Saved in OS keychain — enter a new key to replace it"
      : provider.requires_key
        ? "Paste your API key"
        : "Optional API key";

    return `
      <div class="provider-card" data-provider="${escapeHtml(provider.id)}">
        <div class="provider-head">
          <div>
            <strong>${escapeHtml(provider.label)}</strong>
            <p>${escapeHtml(provider.description || "")}</p>
          </div>
          <span class="tag ${stateInfo.cls}">${escapeHtml(stateInfo.label)}</span>
        </div>

        <label class="check-row">
          <input type="checkbox" class="provider-enabled" ${provider.enabled ? "checked" : ""}>
          Enabled
        </label>
        ${baseField}
        <label class="field">
          <span>Model</span>
          <input type="text" class="provider-model" value="${escapeHtml(provider.model || "")}" list="models-${escapeHtml(provider.id)}" placeholder="Model id" spellcheck="false">
          <datalist id="models-${escapeHtml(provider.id)}">${modelOptions}</datalist>
        </label>
        ${provider.key_supported ? `
        <label class="field">
          <span>${provider.id === "ollama" ? "API key (optional)" : "API key"}</span>
          <input type="password" class="provider-key" value="" autocomplete="new-password" placeholder="${escapeHtml(keyPlaceholder)}">
        </label>` : ""}

        <div class="provider-actions">
          ${provider.key_supported ? `<button type="button" class="btn btn-ghost" data-action="save-key">Save key</button>` : ""}
          ${provider.key_supported ? `<button type="button" class="btn btn-ghost" data-action="remove-key">Remove key</button>` : ""}
          <button type="button" class="btn btn-ghost" data-action="test">Test connection</button>
          <button type="button" class="btn btn-ghost" data-action="models">Load models</button>
          <button type="button" class="btn btn-primary" data-action="save-provider">Save provider</button>
        </div>
        <p class="hint provider-detail" aria-live="polite"></p>
      </div>
    `;
  }).join("");
}

function providerDetail(card, message) {
  const detail = $(".provider-detail", card);
  if (detail) detail.textContent = message || "";
}

function freshProviderCard(providerId) {
  return $(`.provider-card[data-provider="${CSS.escape(providerId)}"]`);
}

async function onProviderAction(event) {
  const button = event.target.closest("[data-action]");
  if (!button) return;
  const card = button.closest(".provider-card");
  if (!card) return;
  const providerId = card.dataset.provider;
  const action = button.dataset.action;
  const original = button.textContent;

  try {
    button.disabled = true;
    button.textContent = "Working…";

    if (action === "save-key") {
      const input = $(".provider-key", card);
      const apiKey = input.value.trim();
      if (!apiKey) {
        providerDetail(card, "Enter a key first. Saved keys are never shown again.");
        return;
      }
      const response = await fetch(`/api/providers/${providerId}/key`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ api_key: apiKey }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.detail || "Could not save the key.");
      input.value = "";
      await loadProviders();
      providerDetail(freshProviderCard(providerId) || card, "Key saved in the OS keychain.");
      toast(`${providerId} key saved.`, "success");
      return;
    }

    if (action === "remove-key") {
      const response = await fetch(`/api/providers/${providerId}/key`, { method: "DELETE" });
      if (!response.ok) throw new Error("Could not remove the saved key.");
      await loadProviders();
      providerDetail(freshProviderCard(providerId) || card, "Saved key removed.");
      toast(`${providerId} key removed.`, "info");
      return;
    }

    if (action === "test") {
      const response = await fetch(`/api/providers/${providerId}/test`, { method: "POST" });
      const payload = await response.json().catch(() => ({}));
      providerDetail(card, payload.detail || (payload.ok ? "Connection ok." : "Connection failed."));
      toast(payload.detail || "Provider test finished.", payload.ok ? "success" : "error");
      return;
    }

    if (action === "models") {
      const response = await fetch(`/api/providers/${providerId}/models`, { cache: "no-store" });
      const payload = await response.json().catch(() => ({}));
      const models = payload.models || [];
      const list = $(`#models-${CSS.escape(providerId)}`);
      if (list) {
        list.innerHTML = models.map((model) => `<option value="${escapeHtml(model.id)}">${escapeHtml(model.label || model.id)}</option>`).join("");
      }
      const modelInput = $(".provider-model", card);
      if (!modelInput.value && models.length) modelInput.value = models[0].id;
      providerDetail(card, payload.error || `Loaded ${models.length} model(s).`);
      return;
    }

    if (action === "save-provider") {
      const patch = {
        enabled: $(".provider-enabled", card).checked,
        model: $(".provider-model", card).value.trim(),
      };
      const baseInput = $(".provider-base", card);
      if (baseInput) patch.base_url = baseInput.value.trim();
      await patchConfig({ providers: { [providerId]: patch } });
      await loadProviders();
      providerDetail(freshProviderCard(providerId) || card, "Provider settings saved.");
      toast("Provider settings saved.", "success");
      return;
    }
  } catch (error) {
    providerDetail(card, error.message);
    toast(error.message, "error");
  } finally {
    button.disabled = false;
    button.textContent = original;
  }
}

async function saveAiSettings() {
  const button = $("#ai-settings-save");
  const defaultProvider = $("#ai-default-provider").value;
  const fallback = $$(".ai-fallback")
    .filter((checkbox) => checkbox.checked && checkbox.value !== defaultProvider)
    .map((checkbox) => checkbox.value);
  const redact = $("#ai-redact").value.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);

  button.disabled = true;
  try {
    await patchConfig({
      ai: {
        default_provider: defaultProvider,
        fallback,
        daily_request_cap: Number($("#ai-daily-cap").value || 40),
        max_pages_per_job: Number($("#ai-max-pages").value || 8),
        confirm_before_paid: $("#ai-confirm-paid").checked,
      },
      privacy: {
        warn_on_free_tier: $("#ai-warn-free").checked,
        redact,
      },
    });
    toast("AI settings saved.", "success");
    loadAiUsage();
  } catch (error) {
    toast(error.message, "error");
  } finally {
    button.disabled = false;
  }
}

async function testKeychain() {
  const button = $("#keychain-test");
  const status = $("#keychain-status");
  button.disabled = true;
  status.textContent = "testing…";
  status.className = "";

  try {
    const response = await fetch("/api/system/keychain-test", { method: "POST" });
    const result = await response.json();
    if (result.ok) {
      status.textContent = `passed · ${result.backend}`;
      status.className = "status-ok";
      toast("Keychain round-trip passed.", "success");
    } else {
      status.textContent = `failed · ${result.error || "unknown error"}`;
      status.className = "status-bad";
      toast(`Keychain test failed: ${result.error || "unknown error"}`, "error");
    }
  } catch (error) {
    status.textContent = "failed · backend unreachable";
    status.className = "status-bad";
    toast(`Keychain test failed: ${error.message}`, "error");
  } finally {
    button.disabled = false;
  }
}

/* Mode and theme */

function setMode(mode) {
  const assisted = mode === "assisted";
  $$(".mode-btn").forEach((button) => {
    const active = button.dataset.mode === mode;
    button.classList.toggle("is-active", active);
    button.setAttribute("aria-pressed", String(active));
    button.removeAttribute("aria-disabled");
  });

  const pill = $("#privacy-pill");
  pill.classList.toggle("is-assisted", assisted);
  $("#privacy-text").textContent = assisted
    ? "AI-Assisted · local first, AI only when needed"
    : "Local only · nothing leaves this device";

  const localStatus = $("#mode-local-status");
  const assistedStatus = $("#mode-assisted-status");
  if (localStatus && assistedStatus) {
    localStatus.textContent = assisted ? "Off" : "Active";
    localStatus.classList.toggle("tag-accent", !assisted);
    assistedStatus.textContent = assisted ? "Active" : "Off";
    assistedStatus.classList.toggle("tag-accent", assisted);
  }

  $$(".route-btn").forEach((button) => {
    if (button.dataset.uploadRoute === "ai") button.disabled = !assisted;
  });
  if (!assisted && state.uploadRoute === "ai") setUploadRoute("auto");
  else updateRouteNote();
}

async function setModeRemote(mode) {
  try {
    await patchConfig({ mode });
    setMode(mode);
    if (mode === "assisted") {
      const ready = state.providers.some((provider) => provider.enabled && provider.configured);
      toast(
        ready
          ? "AI-Assisted mode on. Local conversion still runs first."
          : "AI-Assisted mode on. Add and enable a provider in Settings to use fallback.",
        "info",
      );
    } else {
      toast("Local mode on. No files will be sent to providers.", "success");
    }
    loadProviders();
    loadAiUsage();
  } catch (error) {
    toast(error.message, "error");
    setMode(state.config?.mode || "local");
  }
}

function setUploadRoute(route) {
  if (route === "ai" && state.config?.mode !== "assisted") {
    toast("Switch to AI-Assisted mode before marking uploads AI-first.", "error");
    return;
  }
  state.uploadRoute = ["auto", "ai", "local"].includes(route) ? route : "auto";
  $$(".route-btn").forEach((button) => {
    const active = button.dataset.uploadRoute === state.uploadRoute;
    button.classList.toggle("is-active", active);
    button.setAttribute("aria-pressed", String(active));
  });
  updateRouteNote();
}

function updateRouteNote() {
  const note = $("#route-options-note");
  if (!note) return;
  if (state.uploadRoute === "ai") {
    note.textContent = "AI first for the next uploads; local conversion is the fallback if AI fails.";
  } else if (state.uploadRoute === "local") {
    note.textContent = "Keep local: these uploads will never be sent to a provider.";
  } else if (state.config?.mode === "assisted") {
    note.textContent = "Local first; AI only if local conversion cannot finish.";
  } else {
    note.textContent = "Local mode: nothing leaves this device.";
  }
}

function storedTheme() {
  try {
    return localStorage.getItem("tsm-theme");
  } catch {
    return null;
  }
}

function applyTheme(theme) {
  const resolved = theme || (window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");
  document.documentElement.dataset.theme = resolved;
  try {
    localStorage.setItem("tsm-theme", resolved);
  } catch {
    /* private mode without storage is fine */
  }
}

function toggleTheme() {
  const current = document.documentElement.dataset.theme === "light" ? "dark" : "light";
  applyTheme(current);
}

/* Formatting helpers */

function statusMeta(job) {
  switch (job.status) {
    case "queued":
      return { label: "Queued", cls: "queued" };
    case "running":
      return { label: "Converting", cls: "running" };
    case "done":
      return { label: "Ready", cls: "done" };
    case "error":
      return { label: "Failed", cls: "error" };
    default:
      return { label: job.status || "Unknown", cls: "" };
  }
}

function extensionOf(filename) {
  const name = String(filename || "");
  const dot = name.lastIndexOf(".");
  if (dot < 0 || dot === name.length - 1) return "FILE";
  return name.slice(dot + 1).slice(0, 4).toUpperCase();
}

function fileType(extension) {
  const ext = extension.toLowerCase();
  if (ext === "pdf") return "pdf";
  if (["doc", "docx", "odt", "rtf"].includes(ext)) return "doc";
  if (["ppt", "pptx"].includes(ext)) return "slides";
  if (["xls", "xlsx", "csv", "tsv"].includes(ext)) return "sheet";
  if (["png", "jpg", "jpeg", "webp", "gif", "tif", "tiff", "bmp"].includes(ext)) return "image";
  if (
    ["py", "js", "mjs", "ts", "tsx", "jsx", "java", "c", "cpp", "cs", "go", "rs", "rb", "php", "sh", "ps1", "sql", "css", "html", "xml", "json", "yaml", "yml", "toml", "ini"].includes(ext)
  ) {
    return "code";
  }
  return "text";
}

function fmtSize(bytes) {
  if (bytes == null) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function fmtTokens(value) {
  if (value == null) return "—";
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(1)}M`;
  if (value >= 10_000) return `${Math.round(value / 1000)}k`;
  if (value >= 1000) return `${(value / 1000).toFixed(1)}k`;
  return String(value);
}

function stripExtension(filename) {
  const name = String(filename || "converted");
  const dot = name.lastIndexOf(".");
  return dot > 0 ? name.slice(0, dot) : name;
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (character) => {
    switch (character) {
      case "&": return "&amp;";
      case "<": return "&lt;";
      case ">": return "&gt;";
      case '"': return "&quot;";
      case "'": return "&#39;";
      default: return character;
    }
  });
}

/* Toast */

let toastTimer = null;

function toast(message, kind = "info") {
  const node = $("#toast");
  node.textContent = message;
  node.className = `toast toast-${kind}`;
  node.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    node.hidden = true;
  }, 4200);
}
