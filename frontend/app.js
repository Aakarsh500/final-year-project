"use strict";

const state = {
  currentCase: null,
  currentResult: null,
  activeSample: null,
  health: null,
  progressEvents: [],
  running: false
};

const $ = (id) => document.getElementById(id);
const escapeHtml = (value) => String(value ?? "")
  .replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;")
  .replaceAll('"', "&quot;").replaceAll("'", "&#039;");
const pct = (value) => `${Math.round(Number(value || 0) * 100)}%`;
const titleCase = (value) => String(value || "").replaceAll("-", " ").replaceAll("_", " ")
  .replace(/\b\w/g, (char) => char.toUpperCase());
const listFrom = (value) => String(value || "").split(/[;\n|]/).map((item) => item.trim()).filter(Boolean);
const valueOrNull = (id) => $(id).value === "" ? null : Number($(id).value);
const boolOrNull = (id) => $(id).value === "" ? null : $(id).value === "true";
const cssToken = (value) => String(value || "").replace(/[^a-z0-9-]/gi, "");

function apiErrorMessage(payload, fallback) {
  if (typeof payload?.detail === "string") return payload.detail;
  if (Array.isArray(payload?.detail)) return payload.detail.map((item) => item.msg || "Invalid input").join("; ");
  return fallback;
}

async function api(path, options = {}) {
  const response = await fetch(path, options);
  if (!response.ok) {
    const fallback = `Request failed (${response.status})`;
    try { throw new Error(apiErrorMessage(await response.json(), fallback)); }
    catch (error) { if (error instanceof SyntaxError) throw new Error(fallback); throw error; }
  }
  return response.json();
}

function toast(message, duration = 4200) {
  const element = $("toast");
  element.textContent = message;
  element.classList.remove("hidden");
  window.clearTimeout(element._timer);
  element._timer = window.setTimeout(() => element.classList.add("hidden"), duration);
}

async function initialize() {
  bindEvents();
  const [health, samples] = await Promise.allSettled([api("/api/health"), api("/api/v1/samples")]);
  renderHealth(health.status === "fulfilled" ? health.value : null);
  if (samples.status === "fulfilled") {
    renderSamples(samples.value);
    if (samples.value.length) await loadSample(samples.value[0].slug);
  } else {
    $("sampleSelect").innerHTML = '<option value="">Samples unavailable</option>';
  }
  await refreshRuns();
}

function bindEvents() {
  $("sampleSelect").addEventListener("change", (event) => event.target.value && loadSample(event.target.value));
  $("resetButton").addEventListener("click", () => state.activeSample && loadSample(state.activeSample));
  $("analyzeButton").addEventListener("click", () => analyzeCase(collectGuidedCase()));
  $("loadJsonButton").addEventListener("click", loadJsonIntoForm);
  $("analyzeJsonButton").addEventListener("click", () => {
    try { analyzeCase(JSON.parse($("jsonEditor").value)); }
    catch (error) { toast(`Invalid JSON: ${error.message}`); }
  });
  $("refreshRuns").addEventListener("click", refreshRuns);
  document.querySelectorAll('input[name="analysisMode"]').forEach((input) => {
    input.addEventListener("change", updateModeUI);
  });
}

function renderHealth(health) {
  state.health = health;
  const badge = $("healthBadge");
  const aiInput = $("modeAi");
  if (!health) {
    badge.className = "health-badge degraded";
    badge.innerHTML = "<i></i> Offline";
    aiInput.disabled = true;
    $("apiKeyStatus").textContent = "Server status unavailable; AI mode is disabled.";
  } else {
    badge.className = `health-badge ${cssToken(health.status)}`;
    badge.innerHTML = `<i></i> ${escapeHtml(titleCase(health.status))}`;
    aiInput.disabled = !health.ai_configured;
    $("apiKeyStatus").textContent = health.ai_configured
      ? `Server key configured · ${health.ai_model} · ${health.ai_reasoning_effort} reasoning`
      : "No server-side OpenAI key is configured.";
  }
  if (!health?.ai_configured && aiInput.checked) $("modeDeterministic").checked = true;
  $("providerBadge").textContent = health?.ai_configured
    ? `Modes · Local + ${health.ai_model} ${health.ai_reasoning_effort}`
    : "Mode · Local only";
  $("aiModeTag").textContent = health?.ai_configured ? "Luna · low" : "Setup needed";
  updateModeUI();
}

function selectedMode() {
  return document.querySelector('input[name="analysisMode"]:checked')?.value || "deterministic";
}

function updateModeUI() {
  const mode = selectedMode();
  const aiSelected = mode === "ai-agents";
  $("deterministicModeOption").classList.toggle("selected", !aiSelected);
  $("aiModeOption").classList.toggle("selected", aiSelected);
  $("aiModeOption").classList.toggle("unavailable", !state.health?.ai_configured);
  $("aiDisclosure").classList.toggle("hidden", !aiSelected);
  $("analyzeButtonLabel").textContent = aiSelected ? "Run transparent AI team" : "Run deterministic analysis";
  const fallback = $("fallbackNotice");
  if (aiSelected && state.health?.ai_configured) {
    fallback.textContent = "Safety fallback is active: every Luna conclusion is checked against local boundaries; a failed or unsafe call keeps the deterministic baseline.";
    fallback.classList.remove("hidden");
  } else {
    fallback.classList.add("hidden");
  }
}

function validateMode(mode) {
  if (mode !== "ai-agents") return true;
  if (!state.health?.ai_configured) {
    toast("AI agent mode needs a fresh server-side OpenAI API key in .env.");
    return false;
  }
  if (!$("deidentifiedConfirm").checked) {
    toast("Confirm that the case is deidentified before sending it to the AI agent team.");
    $("deidentifiedConfirm").focus();
    return false;
  }
  return true;
}

function renderSamples(samples) {
  $("sampleSelect").innerHTML = samples.map((sample) =>
    `<option value="${escapeHtml(sample.slug)}">${escapeHtml(sample.title)}</option>`).join("");
}

async function loadSample(slug) {
  try {
    const sample = await api(`/api/v1/samples/${encodeURIComponent(slug)}`);
    state.activeSample = slug;
    state.currentCase = sample;
    $("sampleSelect").value = slug;
    $("deidentifiedConfirm").checked = false;
    fillForm(sample);
    toast(`Loaded synthetic case: ${sample.title}`, 2200);
  } catch (error) { toast(error.message); }
}

function fillForm(caseData) {
  $("caseTitle").value = caseData.title || "";
  $("ageYears").value = caseData.age_years ?? "";
  $("sexAtBirth").value = caseData.sex_at_birth || "unknown";
  $("symptoms").value = (caseData.symptoms || []).join("; ");
  $("conditions").value = (caseData.conditions || []).join("; ");
  $("clinicalNote").value = caseData.clinical_note || "";
  const observations = caseData.observations || {};
  const mapping = {
    obsDiastolic: "diastolic_blood_pressure",
    obsHeartRate: "heart_rate", obsSpo2: "oxygen_saturation", obsGlucose: "fasting_blood_glucose",
    obsBmi: "bmi", obsCholesterol: "cholesterol", obsMaxHeartRate: "max_heart_rate",
    obsChestPainType: "chest_pain_type", obsRestEcg: "rest_ecg", obsOldpeak: "st_depression",
    obsSlope: "st_slope", obsCa: "major_vessels", obsThal: "thal"
  };
  Object.entries(mapping).forEach(([id, key]) => { $(id).value = observations[key] ?? ""; });
  $("obsSystolic").value = observations.resting_blood_pressure ?? observations.systolic_blood_pressure ?? "";
  $("obsExerciseAngina").value = observations.exercise_induced_angina == null ? "" : String(observations.exercise_induced_angina);
  $("obsFbs").value = observations.fasting_blood_sugar_gt_120 == null ? "" : String(observations.fasting_blood_sugar_gt_120);
  $("screenComplete").checked = observations.symptom_screen_complete === true;
  $("jsonEditor").value = JSON.stringify(caseData, null, 2);
}

function collectGuidedCase() {
  const base = structuredClone(state.currentCase || {});
  const observations = { ...(base.observations || {}) };
  const numericMap = {
    diastolic_blood_pressure: "obsDiastolic", heart_rate: "obsHeartRate",
    oxygen_saturation: "obsSpo2", fasting_blood_glucose: "obsGlucose", bmi: "obsBmi", cholesterol: "obsCholesterol",
    max_heart_rate: "obsMaxHeartRate", chest_pain_type: "obsChestPainType", rest_ecg: "obsRestEcg",
    st_depression: "obsOldpeak", st_slope: "obsSlope", major_vessels: "obsCa", thal: "obsThal"
  };
  Object.entries(numericMap).forEach(([key, id]) => {
    const value = valueOrNull(id);
    if (value == null) delete observations[key]; else observations[key] = value;
  });
  const systolic = valueOrNull("obsSystolic");
  delete observations.systolic_blood_pressure;
  if (systolic == null) delete observations.resting_blood_pressure;
  else observations.resting_blood_pressure = systolic;
  [["exercise_induced_angina", "obsExerciseAngina"], ["fasting_blood_sugar_gt_120", "obsFbs"]].forEach(([key, id]) => {
    const value = boolOrNull(id);
    if (value == null) delete observations[key]; else observations[key] = value;
  });
  observations.symptom_screen_complete = $("screenComplete").checked;
  const result = {
    ...base,
    case_id: base.case_id || `manual-${crypto.randomUUID().slice(0, 8)}`,
    title: $("caseTitle").value.trim() || "Untitled research case",
    source: base.source || "manual",
    age_years: valueOrNull("ageYears"),
    sex_at_birth: $("sexAtBirth").value,
    symptoms: listFrom($("symptoms").value),
    conditions: listFrom($("conditions").value),
    medications: base.medications || [],
    observations,
    timeline: base.timeline || [],
    clinical_note: $("clinicalNote").value.trim() || null
  };
  $("jsonEditor").value = JSON.stringify(result, null, 2);
  return result;
}

function loadJsonIntoForm() {
  try {
    const payload = JSON.parse($("jsonEditor").value);
    state.currentCase = payload;
    $("deidentifiedConfirm").checked = false;
    fillForm(payload);
    toast("JSON loaded into the guided workbench.");
  } catch (error) { toast(`Invalid JSON: ${error.message}`); }
}

async function analyzeCase(caseData) {
  const mode = selectedMode();
  if (!validateMode(mode) || state.running) return;
  state.currentCase = caseData;
  state.currentResult = null;
  setLoading(true, mode);
  try {
    const result = await streamAnalysis(caseData, mode);
    state.currentResult = result;
    renderResult(result);
    await refreshRuns();
    window.scrollTo({ top: 72, behavior: "smooth" });
  } catch (error) {
    toast(error.message || "Analysis failed safely.", 6500);
    $("emptyState").classList.remove("hidden");
  } finally {
    setLoading(false, mode);
  }
}

async function streamAnalysis(caseData, mode) {
  const response = await fetch(`/api/v1/analyze/stream?mode=${encodeURIComponent(mode)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "Accept": "application/x-ndjson" },
    body: JSON.stringify(caseData)
  });
  if (!response.ok) {
    const fallback = `Analysis request failed (${response.status})`;
    let payload = null;
    try { payload = await response.json(); } catch (_) { /* no JSON body */ }
    throw new Error(apiErrorMessage(payload, fallback));
  }
  if (!response.body) throw new Error("This browser cannot display the live analysis stream.");

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let result = null;

  const consume = (line) => {
    if (!line.trim()) return;
    let message;
    try { message = JSON.parse(line); }
    catch (_) { throw new Error("The server returned a malformed execution event."); }
    if (message.event === "progress") handleProgressEvent(message);
    else if (message.event === "result") result = message.result;
    else if (message.event === "error") throw new Error(message.detail || "The analysis failed safely.");
  };

  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
      const lines = buffer.split("\n");
      buffer = lines.pop() || "";
      lines.forEach(consume);
      if (done) break;
    }
    if (buffer.trim()) consume(buffer);
  } finally {
    reader.releaseLock();
  }
  if (!result) throw new Error("The execution stream ended without a result.");
  return result;
}

function setLoading(active, mode) {
  state.running = active;
  $("analyzeButton").disabled = active;
  $("analyzeJsonButton").disabled = active;
  $("resetButton").disabled = active;
  $("emptyState").classList.toggle("hidden", active || Boolean(state.currentResult));
  $("results").classList.toggle("hidden", active || !state.currentResult);
  $("loadingState").classList.toggle("hidden", !active);
  if (active) {
    state.progressEvents = [];
    $("safetyBanner").classList.add("hidden");
    $("runTimeline").innerHTML = '<p class="trace-waiting">Connected. Waiting for a validated backend event…</p>';
    $("loadingLabel").textContent = "Waiting for the first backend event…";
    $("loadingModeBadge").textContent = mode === "ai-agents"
      ? `AI coordinator · ${state.health?.ai_model || "gpt-5.6-luna"} · ${state.health?.ai_reasoning_effort || "low"} reasoning`
      : "Deterministic coordinator · local execution";
    document.querySelectorAll(".loading-stage").forEach((element) => {
      element.classList.remove("active", "completed", "failed", "fallback");
    });
  }
}

function handleProgressEvent(event) {
  state.progressEvents.push(event);
  $("loadingLabel").textContent = event.title;
  advancePipeline(event.stage, event.status);
  const timeline = $("runTimeline");
  timeline.querySelector(".trace-waiting")?.remove();
  timeline.insertAdjacentHTML("beforeend", renderTraceEvent(event));
  timeline.scrollTop = timeline.scrollHeight;
  if (event.status === "fallback") {
    $("fallbackNotice").textContent = `Fallback used · ${event.detail}`;
    $("fallbackNotice").classList.remove("hidden");
  }
}

function advancePipeline(stageName, status) {
  const order = ["profile", "safety", "route", "blueprint", "models", "agents", "consensus", "explainability"];
  const current = order.indexOf(stageName);
  if (current < 0) {
    if (stageName === "complete") document.querySelectorAll(".loading-stage").forEach((item) => item.classList.add("completed"));
    return;
  }
  document.querySelectorAll(".loading-stage").forEach((element) => {
    const index = order.indexOf(element.dataset.stage);
    if (index < current) { element.classList.add("completed"); element.classList.remove("active"); }
  });
  const element = document.querySelector(`.loading-stage[data-stage="${stageName}"]`);
  if (!element) return;
  element.classList.toggle("active", !["completed", "skipped", "fallback", "failed"].includes(status));
  if (["completed", "skipped", "fallback"].includes(status)) element.classList.add("completed");
  if (status === "fallback") element.classList.add("fallback");
  if (status === "failed") element.classList.add("failed");
}

function metadataValue(key, value) {
  if (value == null) return "—";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "number") {
    return /(score|confidence|uncertainty|completeness|quality)/.test(key) ? pct(value) : String(value);
  }
  if (Array.isArray(value)) {
    return value.map((item) => typeof item === "object"
      ? `${item.role || item.agent_id || "item"}${item.dynamic == null ? "" : item.dynamic ? " · generated" : " · core"}`
      : String(item)).join(" · ") || "None";
  }
  if (typeof value === "object") return Object.entries(value).map(([name, item]) =>
    `${titleCase(name)} ${typeof item === "number" ? pct(item) : item}`).join(" · ");
  return String(value);
}

function renderTraceEvent(event) {
  const inputs = (event.input_fields || []).map((item) => `<span>${escapeHtml(titleCase(item))}</span>`).join("");
  const tools = (event.tools || []).map((item) => `<span>${escapeHtml(titleCase(item))}</span>`).join("");
  const metadata = Object.entries(event.metadata || {}).map(([key, value]) =>
    `<div><dt>${escapeHtml(titleCase(key))}</dt><dd>${escapeHtml(metadataValue(key, value))}</dd></div>`).join("");
  return `<article class="trace-event status-${cssToken(event.status)}">
    <div class="trace-marker"><span>${String(Number(event.sequence || 0)).padStart(2, "0")}</span><i></i></div>
    <div class="trace-content">
      <div class="trace-event-head"><div><span class="trace-stage">${escapeHtml(titleCase(event.stage))}</span>${event.role ? `<span class="trace-agent">${escapeHtml(event.role)}</span>` : ""}</div><div><span class="trace-status">${escapeHtml(titleCase(event.status))}</span>${event.elapsed_ms == null ? "" : `<span class="trace-time">${Math.round(event.elapsed_ms)} ms</span>`}</div></div>
      <h4>${escapeHtml(event.title)}</h4><p>${escapeHtml(event.detail)}</p>
      ${inputs || tools ? `<div class="trace-io">${inputs ? `<div><strong>Permitted inputs</strong><span class="trace-chips">${inputs}</span></div>` : ""}${tools ? `<div><strong>Bounded tools</strong><span class="trace-chips">${tools}</span></div>` : ""}</div>` : ""}
      ${event.output_summary ? `<div class="trace-output"><strong>Visible output</strong><p>${escapeHtml(event.output_summary)}</p></div>` : ""}
      ${metadata ? `<details class="trace-metadata"><summary>Decision metadata</summary><dl>${metadata}</dl></details>` : ""}
    </div>
  </article>`;
}

function renderResult(result) {
  $("results").classList.remove("hidden");
  $("emptyState").classList.add("hidden");
  $("resultTitle").textContent = result.case.title;
  $("runId").textContent = result.run_id;
  $("resultSubtitle").textContent = result.consensus.summary;
  const routeScore = result.paradigm.scores[result.paradigm.selected];
  $("kpiParadigm").textContent = titleCase(result.paradigm.selected);
  $("kpiParadigmScore").textContent = `${pct(routeScore)} routing fit`;
  $("kpiAgents").textContent = `${result.blueprint.agents.length} agents`;
  $("kpiDynamicAgents").textContent = `${result.blueprint.agents.filter((agent) => agent.dynamic).length} generated for this case`;
  $("kpiConfidence").textContent = pct(result.consensus.overall_confidence);
  $("kpiConflicts").textContent = `${result.consensus.conflicts.length} conflicts · ${result.consensus.abstentions.length} abstentions`;
  $("kpiRuntime").textContent = result.elapsed_ms < 1000 ? `${Math.round(result.elapsed_ms)} ms` : `${(result.elapsed_ms / 1000).toFixed(2)} s`;
  $("kpiProvider").textContent = `${titleCase(result.execution_mode)} · ${result.provenance.provider}`;
  $("pipeQuality").textContent = `${pct(result.profile.quality_score)} quality`;
  $("pipeRoute").textContent = result.paradigm.selected;
  $("pipeBlueprint").textContent = `${result.blueprint.agents.length} agents`;
  $("pipeProvision").textContent = `${result.lifecycle.filter((event) => event.state === "completed").length} completed`;
  $("pipeConsensus").textContent = pct(result.consensus.overall_confidence);
  $("pipeExplain").textContent = `${result.explainability.consistency_checks.filter((check) => check.passed).length}/${result.explainability.consistency_checks.length} gates`;
  const warning = $("providerWarning");
  warning.classList.toggle("hidden", !result.provider_warning);
  warning.innerHTML = result.provider_warning
    ? `<strong>AI fallback recorded</strong><p>${escapeHtml(result.provider_warning)}</p>` : "";
  const trace = result.execution_trace?.length ? result.execution_trace : state.progressEvents;
  $("completedTimeline").innerHTML = trace.length
    ? trace.map(renderTraceEvent).join("")
    : '<p class="empty-inline">This older audit record does not contain streamed execution events.</p>';
  renderSafety(result.safety);
  renderProfile(result.profile);
  renderRoute(result.paradigm);
  renderAgents(result.blueprint, result.lifecycle, result.findings);
  renderTiers(result.consensus.tier_results);
  renderExplainability(result.explainability);
}

function renderSafety(safety) {
  $("safetyBanner").classList.toggle("hidden", !safety.emergency_escalation);
  $("safetyReasons").innerHTML = safety.reasons.map((reason) => `<li>${escapeHtml(reason)}</li>`).join("");
}

function renderProfile(profile) {
  $("qualityChip").textContent = pct(profile.quality_score);
  const rows = [["Quality", profile.quality_score, false], ["Completeness", profile.completeness_score, false], ["Uncertainty", profile.uncertainty_score, true], ["Complexity", profile.complexity_score, false], ["Rare-case signal", profile.rare_case_signal, false]];
  $("profileBars").innerHTML = rows.map(([label, value, negative]) => `<div class="score-row"><span>${escapeHtml(label)}</span><div class="bar ${negative ? "negative" : ""}"><i style="width:${Math.round(value * 100)}%"></i></div><span>${pct(value)}</span></div>`).join("");
  $("profileModalities").textContent = profile.modalities.map(titleCase).join(" · ");
  $("profileModels").textContent = profile.available_model_families.length ? profile.available_model_families.map(titleCase).join(" · ") : "No model above 75% coverage";
  $("profileWarnings").innerHTML = profile.warnings.map((warning) => `<div class="warning-item"><span>△</span><span>${escapeHtml(warning)}</span></div>`).join("");
}

function renderRoute(route) {
  $("routeChip").textContent = titleCase(route.selected);
  $("routeTask").textContent = route.task_definition;
  $("routeScores").innerHTML = Object.entries(route.scores).sort((a, b) => b[1] - a[1]).map(([name, score]) => `<div class="route-score ${name === route.selected ? "selected" : ""}"><span>${escapeHtml(titleCase(name))}</span><div class="bar"><i style="width:${Math.round(score * 100)}%"></i></div><span>${pct(score)}</span></div>`).join("");
  $("routeRationale").innerHTML = `<ul>${route.rationale.map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ul>`;
}

function findingSource(finding) {
  if (!finding) return "No finding";
  if (finding.analysis_source === "openai") return `${finding.provider_model || "Luna"} · ${finding.provider_reasoning_effort || "low"}`;
  if (finding.analysis_source === "deterministic-fallback") return "Deterministic fallback";
  return "Deterministic local";
}

function renderAgents(blueprint, lifecycle, findings) {
  $("blueprintSummary").textContent = blueprint.plan_summary;
  $("agentCountChip").textContent = `${blueprint.agents.length} active`;
  const finalStates = {};
  lifecycle.filter((event) => ["completed", "failed"].includes(event.state)).forEach((event) => { finalStates[event.agent_id] = event.state; });
  const findingByAgent = Object.fromEntries((findings || []).map((finding) => [finding.agent_id, finding]));
  $("agentRoster").innerHTML = blueprint.agents.map((agent) => {
    const finding = findingByAgent[agent.agent_id];
    const inputs = agent.input_fields.map((item) => `<span>${escapeHtml(titleCase(item))}</span>`).join("");
    const tools = agent.tools.map((tool) => `<span>${escapeHtml(titleCase(tool))}</span>`).join("");
    return `<article class="agent-card ${agent.dynamic ? "dynamic" : ""}">
      <div class="agent-top"><span class="agent-kind">${agent.dynamic ? "Generated specialist" : "Core guardrail"}</span><span class="agent-state">${escapeHtml(finalStates[agent.agent_id] || "completed")}</span></div>
      <h4>${escapeHtml(agent.role)}</h4><p>${escapeHtml(agent.selection_rationale)}</p>
      <div class="agent-source"><span>Finding source</span><strong>${escapeHtml(findingSource(finding))}</strong></div>
      <div class="agent-detail"><strong>Permitted inputs</strong><div class="tool-list">${inputs || "<span>None</span>"}</div></div>
      <div class="agent-detail"><strong>Bounded tools</strong><div class="tool-list">${tools || "<span>None</span>"}</div></div>
      ${finding ? `<div class="agent-visible-output"><strong>Visible conclusion</strong><p>${escapeHtml(finding.summary)}</p></div>` : ""}
      ${finding?.provider_warning ? `<div class="agent-warning">${escapeHtml(finding.provider_warning)}</div>` : ""}
      ${finding?.baseline_summary ? `<details class="agent-baseline"><summary>Compare deterministic baseline</summary><p>${escapeHtml(finding.baseline_summary)}</p></details>` : ""}
    </article>`;
  }).join("");
  $("rejectedAgents").innerHTML = Object.entries(blueprint.rejected_agents).map(([agent, reason]) => `<div class="rejected-row"><strong>${escapeHtml(titleCase(agent))}:</strong> ${escapeHtml(reason)}</div>`).join("");
}

function renderTiers(tiers) {
  const index = { descriptive: "01", diagnostic: "02", predictive: "03", prescriptive: "04" };
  $("tierGrid").innerHTML = tiers.map((tier) => `<article class="tier-card" data-tier="${escapeHtml(tier.tier)}"><div class="tier-inner"><div class="card-heading"><span class="tier-index">${index[tier.tier]}</span><span class="tier-status ${cssToken(tier.status)}">${escapeHtml(tier.status)}</span></div><h4>${escapeHtml(tier.headline)}</h4><p class="tier-summary">${escapeHtml(tier.summary)}</p><ul class="tier-points">${tier.key_points.slice(0, 5).map((point) => `<li>${escapeHtml(point)}</li>`).join("")}</ul><div class="tier-confidence"><span>Evidence confidence</span><strong>${pct(tier.confidence)}</strong></div></div></article>`).join("");
}

function renderExplainability(report) {
  $("attributions").innerHTML = report.feature_attributions.length ? report.feature_attributions.slice(0, 12).map((item) => {
    const width = Math.max(2, Math.round(Math.abs(item.contribution) * 50));
    const klass = item.contribution >= 0 ? "positive" : "negative";
    return `<div class="attribution-row" title="${escapeHtml(item.interpretation)}"><span class="feature">${escapeHtml(item.feature)}</span><div class="bi-bar"><i class="${klass}" style="width:${width}%"></i></div><code>${item.contribution >= 0 ? "+" : ""}${Number(item.contribution).toFixed(2)}</code></div>`;
  }).join("") : '<p class="empty-inline">No compatible model contribution is available. The predictive tier should show an explicit abstention.</p>';
  $("confidenceFactors").innerHTML = report.confidence_factors.map((factor) => `<div class="confidence-item"><strong>${escapeHtml(factor.factor)}</strong><span class="${factor.impact >= 0 ? "positive" : "negative"}">${factor.impact >= 0 ? "+" : ""}${Number(factor.impact).toFixed(2)}</span><p>${escapeHtml(factor.explanation)}</p></div>`).join("");
  $("decisionTrace").innerHTML = report.paradigm_trace.map((item) => `<li>${escapeHtml(item)}</li>`).join("");
  $("consistencyChecks").innerHTML = report.consistency_checks.map((check) => `<div class="check-item"><span class="check-icon ${check.passed ? "" : "fail"}">${check.passed ? "✓" : "×"}</span><div><strong>${escapeHtml(titleCase(check.check))}</strong><p>${escapeHtml(check.detail)}</p></div></div>`).join("");
  $("influenceMap").innerHTML = report.evidence_influence_map.slice(0, 24).map((edge) => `<div class="influence-edge"><span>${escapeHtml(edge.from)}</span><i>→</i><span>${escapeHtml(edge.to)}</span></div>`).join("");
  $("limitations").innerHTML = report.limitations.map((item) => `<div class="limitation">${escapeHtml(item)}</div>`).join("");
}

async function refreshRuns() {
  try {
    const runs = await api("/api/v1/runs?limit=10");
    $("runHistory").innerHTML = runs.length ? runs.map((run) => `<div class="run-row"><strong>${escapeHtml(run.title)}</strong><span class="run-mode">${escapeHtml(titleCase(run.execution_mode || "deterministic"))}</span><span class="run-paradigm">${escapeHtml(run.paradigm)}</span><span>${pct(run.confidence)} confidence</span><span>${escapeHtml(new Date(run.created_at).toLocaleString())}</span><button type="button" data-run-id="${escapeHtml(run.run_id)}">Open</button></div>`).join("") : '<p class="muted">No persisted runs yet.</p>';
    $("runHistory").querySelectorAll("[data-run-id]").forEach((button) => button.addEventListener("click", () => openRun(button.dataset.runId)));
  } catch (_) { $("runHistory").innerHTML = '<p class="muted">Run history is unavailable.</p>'; }
}

async function openRun(runId) {
  try {
    const result = await api(`/api/v1/runs/${encodeURIComponent(runId)}`);
    state.currentResult = result;
    state.progressEvents = result.execution_trace || [];
    renderResult(result);
    window.scrollTo({ top: 72, behavior: "smooth" });
  } catch (error) { toast(error.message); }
}

initialize().catch((error) => toast(`Initialization failed: ${error.message}`));
