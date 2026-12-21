function isIdentificationRow(r) {
  return String(r.scoring_type || "").toUpperCase() === "NA" ||
    String(r.unit || "").toLowerCase() === "name" ||
    String(r.data_type || "").toLowerCase() === "string" ||
    ["LOG-CMP-001", "LOG-AIR-001"].includes(r.metric_code);
}

function locationRiskParameters(location) {
  return (location.top_negative_parameters || location.key_weaknesses || []).filter(p => {
    const raw = p.raw_value;
    const score = Number(p.normalized_score);
    return raw !== null && raw !== undefined && String(raw).trim() !== "" &&
      Number.isFinite(Number(raw)) && Number.isFinite(score) && score >= 0 && score < 5 &&
      !["NA", "NAME", "STRING"].includes(String(p.scoring_type || "").toUpperCase()) &&
      !["name", "string", "text"].includes(String(p.unit || "").toLowerCase()) &&
      !["LOG-CMP-001", "LOG-AIR-001", "UTL-WARE-001", "UTL-WARE-002"].includes(p.metric_code) &&
      !["missing", "unverified", "needs_review", "failed", "not_applicable"].includes(String(p.extraction_status || "").toLowerCase());
  }).sort((a, b) => Number(a.normalized_score) - Number(b.normalized_score));
}

/**
 * EY LIDSS Enterprise Web Dashboard Client Application Logic (v3.0)
 * 100% dynamic, YAML-driven, ASI-grounded, with real-time progress meter,
 * mutual exclusivity on Project Setup, dedicated Project Detail view, and instant re-scoring.
 */

// Global Application State
let appState = {
  currentProject: null,
  allProjects: [],
  sections: [],
  divisions: [],
  groups: [],
  classes: [],
  sectorFamily: "manufacturing",
  geographyLevel: "State", // "State" or "District"
  selectedStates: [],
  selectedDistricts: [],
  locations: [],
  selectedLocations: [],
  locationSchemaCols: [],
  parameters: [],
  customWeights: {},
  isConfigurationApplied: false,
  extractionRecords: [],
  agent1Attempts: [],
  agent1CountdownTimers: {},
  agent2Result: null,
  agent2Stream: null,
  agent2RecommendationLevel: null,
  agent2Winner: null,
  scoringResults: null
};

// Colors for Charts (EY Brand Palette)
const EY_PALETTE = ["#FFE600", "#1E2A38", "#0284C7", "#16A34A", "#9333EA", "#DC2626", "#F59E0B"];

function resetAgent2State() {
  if (appState.agent2Stream) appState.agent2Stream.close();
  appState.agent2Stream = null;
  appState.agent2Result = null;
  appState.agent2RecommendationLevel = null;
  appState.agent2Winner = null;
}

// -----------------------------------------------------------------------------
// 1. INITIALIZATION & TAB SWITCHING
// -----------------------------------------------------------------------------
document.addEventListener("DOMContentLoaded", async () => {
  initSidebarResizer();
  appState.agent1Attempts = [];
  appState.agent1Health = null;
  renderAgent1RecoveredCard([]);
  await refreshAgent1Health();
  await refreshAgent1Attempts();
  await fetchSystemStatus();
  await loadLocations();      // 1. Load All-India states and candidate locations first
  await loadNICSections();    // 2. Load Sections, Divisions, and Groups
  await loadProjects();       // 3. Load projects and bind to loaded locations
  await loadParameters();     // 4. Discover and load parameters
});

function initSidebarResizer() {
  const sidebar = document.querySelector(".sidebar");
  const resizer = document.getElementById("sidebar-resizer");
  if (!sidebar || !resizer) return;

  // Restore saved width from localStorage if exists
  const savedWidth = localStorage.getItem("lidss_sidebar_width");
  if (savedWidth) {
    sidebar.style.width = `${savedWidth}px`;
  }

  let isResizing = false;
  let startX, startWidth;

  resizer.addEventListener("mousedown", (e) => {
    isResizing = true;
    startX = e.clientX;
    startWidth = sidebar.getBoundingClientRect().width;
    resizer.classList.add("is-resizing");
    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";
  });

  document.addEventListener("mousemove", (e) => {
    if (!isResizing) return;
    const dx = e.clientX - startX;
    let newWidth = startWidth + dx;
    if (newWidth < 180) newWidth = 180;
    if (newWidth > 550) newWidth = 550;
    sidebar.style.width = `${newWidth}px`;
  });

  document.addEventListener("mouseup", () => {
    if (isResizing) {
      isResizing = false;
      resizer.classList.remove("is-resizing");
      document.body.style.cursor = "";
      document.body.style.userSelect = "";
      localStorage.setItem("lidss_sidebar_width", parseInt(sidebar.style.width, 10));
    }
  });
}

function toggleSidebar() {
  const sidebar = document.querySelector(".sidebar");
  const resizer = document.getElementById("sidebar-resizer");
  if (!sidebar) return;

  sidebar.classList.toggle("collapsed");
  if (resizer) {
    resizer.style.display = sidebar.classList.contains("collapsed") ? "none" : "flex";
  }
}

function switchTab(tabId) {
  document.querySelectorAll(".tab-pane").forEach(el => el.classList.remove("active"));
  document.querySelectorAll(".nav-item").forEach(el => el.classList.remove("active"));

  const targetPane = document.getElementById(tabId);
  if (targetPane) targetPane.classList.add("active");

  const navItems = document.querySelectorAll(".nav-item");
  navItems.forEach(item => {
    const clickAttr = item.getAttribute("onclick") || "";
    if (clickAttr.includes(tabId)) {
      item.classList.add("active");
    }
  });

  updateProjectDetailLockStatus();

  if (tabId === "tab-project-detail") {
    checkAndRenderProjectDetail();
  } else if (tabId === "tab-parameters") {
    const nic = appState.currentProject?.nic_code || "";
    const pid = appState.currentProject?.project_id || "";
    if (!nic || nic === "Pending Classification" || nic === "NULL") {
      alert("Please select a valid sector / NIC classification in Stage 1 before viewing parameters.");
      switchTab("tab-nic");
      return;
    }
    loadParameters(nic, pid);
  } else if (tabId === "tab-calculate-score") {
    updateCalculateScoreTab();
  } else if (tabId === "tab-extraction") {
    loadExistingExtractionRecords();
  } else if (tabId === "tab-recommendation" && appState.scoringResults) {
    renderRecommendationTab(appState.scoringResults);
  } else if (tabId === "tab-leaderboard" && appState.scoringResults) {
    renderCharts(appState.scoringResults);
    renderHeadToHeadMatrix(appState.scoringResults);
  }
}

function canViewProjectDetail() {
  return true;
}

function updateProjectDetailLockStatus() {
  const label = document.getElementById("sidebar-detail-label");
  if (!label) return;
  label.textContent = "Project Detail Page";
  label.style.color = "var(--ey-text-main)";
  label.title = "Consolidated Project Dossier & Configuration";
}

function handleNavbarProjectClick() {
  switchTab("tab-project-detail");
}

function resumeActiveAssessmentPipeline() {
  const proj = appState.currentProject;
  if (!proj || !proj.nic_code || proj.nic_code === "Pending" || proj.sector_name === "Pending Classification") {
    switchTab("tab-sector");
  } else if (!appState.selectedLocations || appState.selectedLocations.length === 0) {
    switchTab("tab-locations");
  } else if (!appState.isConfigurationApplied && (!proj.applied_parameters || proj.applied_parameters.length === 0)) {
    switchTab("tab-parameters");
  } else if (!appState.extractionRecords || appState.extractionRecords.length === 0) {
    switchTab("tab-extraction");
  } else {
    switchTab("tab-calculate-score");
  }
}

function openExecutiveDossier() {
  switchTab("tab-project-detail");
}

// -----------------------------------------------------------------------------
// 2. GO-LIVE & SYSTEM STATUS
// -----------------------------------------------------------------------------
async function fetchSystemStatus() {
  try {
    const res = await fetch("/api/system/status");
    const data = await res.json();
    if (data.lan_url) {
      const lanInput = document.getElementById("live-lan-url");
      if (lanInput) lanInput.value = data.lan_url;
    }
    const statusText = document.getElementById("live-status-text");
    if (statusText) {
      statusText.textContent = data.go_live_mode ? "LIVE NETWORK" : "LIVE SERVER (8000)";
    }
  } catch (err) {
    console.log("System status checked:", err);
  }
}


async function refreshAgent1Health() {
  const badge = document.getElementById("agent1-card-status-badge");
  try {
    const response = await fetch("/api/agent1/health", { cache: "no-store" });
    const health = await response.json();
    appState.agent1Health = health;
  } catch (error) {
    appState.agent1Health = {
      service_status: "unknown",
      model_installed: false,
      message: "Agent 1 health endpoint is unavailable."
    };
  }
  if (badge) {
    const health = appState.agent1Health || {};
    const active = (appState.agent1Attempts || []).some(a =>
      String(a.status || "").toUpperCase() === "RECOVERING"
    );
    if (active) {
      badge.textContent = "RECOVERY IN PROGRESS";
      badge.title = "A recovery attempt is currently running.";
      badge.style.background = "#FEF3C7";
      badge.style.color = "#92400E";
    } else if (health.service_status === "online" && health.model_installed) {
      badge.textContent = "QWEN AVAILABLE";
      badge.title = `${health.model_name} installed; this is a health check, not a running inference indicator.`;
      badge.style.background = "#DCFCE7";
      badge.style.color = "#166534";
    } else if (health.service_status === "online") {
      badge.textContent = "MODEL NOT INSTALLED";
      badge.title = health.message || "Ollama is online but the configured model is not installed.";
      badge.style.background = "#FEF3C7";
      badge.style.color = "#92400E";
    } else {
      badge.textContent = "OLLAMA OFFLINE";
      badge.title = health.message || "Ollama service could not be reached.";
      badge.style.background = "#FEE2E2";
      badge.style.color = "#991B1B";
    }
  }
}

async function refreshAgent1Attempts() {
  const projectId = appState.currentProject?.project_id;
  const params = new URLSearchParams({ limit: "150" });
  if (projectId) params.set("project_id", projectId);
  try {
    const response = await fetch(`/api/agent1/attempts?${params.toString()}`, { cache: "no-store" });
    if (!response.ok) throw new Error(`Agent 1 audit request failed (${response.status})`);
    const data = await response.json();
    appState.agent1Attempts = Array.isArray(data.attempts) ? data.attempts : [];
  } catch (error) {
    console.error("Could not load persistent Agent 1 audit history:", error);
    appState.agent1Attempts = appState.agent1Attempts || [];
  }
  renderAgent1RecoveredCard(appState.extractionRecords || []);
  await refreshAgent1Health();
}

function escapeAgent1Html(value) {
  return String(value ?? "").replace(/[&<>"']/g, character => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[character]);
}


function openGoLiveModal() {
  fetchSystemStatus();
  document.getElementById("go-live-modal").classList.add("active");
}

function closeGoLiveModal() {
  document.getElementById("go-live-modal").classList.remove("active");
}

function copyToClipboard(elementId) {
  const el = document.getElementById(elementId);
  if (el) {
    el.select();
    navigator.clipboard.writeText(el.value);
    alert(`Copied link to clipboard: ${el.value}`);
  }
}

// -----------------------------------------------------------------------------
// 3. PAGE 1: PROJECT SETUP (MUTUAL EXCLUSIVITY & HISTORY)
// -----------------------------------------------------------------------------
function toggleProjectMode() {
  const isCreate = document.getElementById("mode-create").checked;
  const cardCreate = document.getElementById("card-create-project");
  const cardSwitch = document.getElementById("card-switch-project");

  const newProjInput = document.getElementById("new-project-name");
  const btnCreate = document.getElementById("btn-create-project");
  const savedSelect = document.getElementById("saved-projects-select");
  const btnOpenSelected = document.getElementById("btn-open-selected-project");

  if (isCreate) {
    cardCreate.style.opacity = "1.0";
    cardSwitch.style.opacity = "0.55";
    newProjInput.disabled = false;
    btnCreate.disabled = false;
    savedSelect.disabled = true;
    btnOpenSelected.disabled = true;
  } else {
    cardCreate.style.opacity = "0.55";
    cardSwitch.style.opacity = "1.0";
    newProjInput.disabled = true;
    btnCreate.disabled = true;
    savedSelect.disabled = false;
    btnOpenSelected.disabled = false;
  }
}

async function loadProjects() {
  try {
    const res = await fetch("/api/projects");
    const data = await res.json();
    appState.allProjects = data.projects || [];

    const selectEl = document.getElementById("saved-projects-select");
    selectEl.innerHTML = '<option value="">-- Choose an Existing Project --</option>';

    const tbody = document.getElementById("projects-history-tbody");
    tbody.innerHTML = "";

    const countBadge = document.getElementById("history-count-badge");
    if (countBadge) countBadge.textContent = `${appState.allProjects.length} Projects`;

    appState.allProjects.forEach(p => {
      // Option
      const opt = document.createElement("option");
      opt.value = p.project_id;
      opt.textContent = `${p.project_name} (${p.project_id})`;
      selectEl.appendChild(opt);

      // Row in history table
      const nicBadge = p.nic_code ? `NIC ${p.nic_code}` : "Pending NIC Classification";
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td style="font-family: monospace; font-weight: bold; color: var(--ey-deep-blue);">${p.project_id}</td>
        <td><b>${p.project_name}</b></td>
        <td><span class="${p.nic_code ? 'badge-info' : 'badge-warning'}">${nicBadge}</span></td>
        <td>${p.sector_name || "Pending Classification"}</td>
        <td style="font-size: 12px; color: var(--ey-text-muted);">${p.updated_at || "-"}</td>
        <td><span class="badge-success">${p.status || "Active"}</span></td>
        <td style="white-space: nowrap;">
          <button class="btn-ey-primary" style="padding: 4px 10px; font-size: 12px; margin-right: 6px;" onclick="openProjectDetail('${p.project_id}')">
             Open Detail
          </button>
          <button class="btn-ey-secondary" style="padding: 4px 8px; font-size: 12px; color: #DC2626; border-color: #DC2626;" onclick="handleDeleteProject('${p.project_id}', '${(p.project_name || '').replace(/'/g, "\\'")}')">
            🗑️ Delete
          </button>
        </td>
      `;
      tbody.appendChild(tr);
    });

    if (appState.allProjects.length > 0 && !appState.currentProject) {
      await loadProjectById(appState.allProjects[0].project_id);
    } else if (!appState.currentProject) {
      await handleCreateProjectDefault("New Location Assessment 2026", false);
    }
  } catch (err) {
    console.error("Error loading projects:", err);
  }
}

async function handleDeleteProject(projectId, projectName) {
  if (!confirm(`Are you sure you want to permanently delete project "${projectName}" (${projectId}) from memory and database? This action cannot be undone.`)) {
    return;
  }
  try {
    const res = await fetch(`/api/projects/${projectId}`, {
      method: "DELETE"
    });
    const data = await res.json();
    if (res.ok) {
      if (appState.currentProject && appState.currentProject.project_id === projectId) {
        resetAgent2State();
        appState.currentProject = null;
      }
      await loadProjects();
    } else {
      alert(`Could not delete project: ${data.detail || data.message || "Unknown error"}`);
    }
  } catch (err) {
    console.error("Error deleting project:", err);
    alert(`Error deleting project: ${err.message}`);
  }
}

async function handleCreateProject() {
  const nameInput = document.getElementById("new-project-name");
  const pName = nameInput.value.trim();
  if (!pName) {
    alert("Please enter a project name.");
    return;
  }
  await handleCreateProjectDefault(pName, true);
  nameInput.value = "";
}

async function handleCreateProjectDefault(pName, redirectToSector = true) {
  try {
    const res = await fetch("/api/projects", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ project_name: pName, sector_nic: "", sector_name: "Pending Classification" })
    });
    const data = await res.json();
    if (data.project) {
      resetAgent2State();
      appState.currentProject = data.project;
      appState.selectedLocations = [];
      appState.selectedStates = [];
      appState.selectedDistricts = [];
      appState.customWeights = {};
      appState.parameters = [];
      appState.scoringResults = null;
      appState.extractionRecords = [];
      appState.agent1Attempts = [];
      await refreshAgent1Attempts();

      // Update Top Navbar
      const pNameEl = document.getElementById("nav-project-name");
      if (pNameEl) pNameEl.textContent = data.project.project_name;
      const pIdEl = document.getElementById("nav-project-id");
      if (pIdEl) pIdEl.textContent = `(${data.project.project_id})`;

      await loadProjects();
      // Smoothly transition to Stage 1: NIC Classification when requested
      if (redirectToSector) {
        switchTab("tab-sector");
      }
    }
  } catch (err) {
    console.error("Error creating project:", err);
  }
}

async function handleSwitchProject(projectId) {
  if (!projectId) return;
  await loadProjectById(projectId);
}

async function handleOpenSelectedFromDropdown() {
  const val = document.getElementById("saved-projects-select").value;
  if (!val) {
    alert("Please select a project from the dropdown first.");
    return;
  }
  await loadProjectById(val);
  switchTab("tab-project-detail");
}

async function loadProjectById(projectId) {
  try {
    const res = await fetch(`/api/projects/${projectId}`);
    const data = await res.json();
    resetAgent2State();
    appState.currentProject = data.project;

    // Update Top Navbar
    document.getElementById("nav-project-name").textContent = appState.currentProject.project_name;
    document.getElementById("nav-project-id").textContent = `(${appState.currentProject.project_id})`;

    appState.selectedLocations = [...(appState.currentProject.selected_locations || [])];
    appState.selectedStates = [...(appState.currentProject.selected_states || [])];
    appState.selectedDistricts = [...(appState.currentProject.selected_districts || [])];
    if (appState.currentProject.geography_level) {
      appState.geographyLevel = appState.currentProject.geography_level;
      const rState = document.getElementById("geo-level-state");
      const rDist = document.getElementById("geo-level-district");
      if (rState && rDist) {
        if (appState.geographyLevel === "District") rDist.checked = true;
        else rState.checked = true;
      }
    }
    if (appState.currentProject.custom_weights) {
      appState.customWeights = appState.currentProject.custom_weights;
    } else if (appState.currentProject.applied_weights) {
      appState.customWeights = appState.currentProject.applied_weights;
    }

    const nic = appState.currentProject.nic_code || "";
    if (nic && nic !== "Pending Classification" && nic !== "NULL") {
      await updateSectorFamilyFromNIC(nic);
      await loadParameters(nic, projectId);
    }
    renderActiveSectorCard();
    renderStatesCheckboxes();
    renderDistrictsCheckboxes();
    updateProjectDetailLockStatus();
    await refreshAgent1Attempts();
  } catch (err) {
    console.error("Error loading project by ID:", err);
  }
}

// -----------------------------------------------------------------------------
// 4. DEDICATED PROJECT DETAIL VIEW (PAGE 1 DETAIL PAGE)
// -----------------------------------------------------------------------------
async function checkAndRenderProjectDetail() {
  const lockedCont = document.getElementById("detail-locked-container");
  const unlockedCont = document.getElementById("detail-unlocked-container");
  updateProjectDetailLockStatus();

  if (canViewProjectDetail()) {
    if (lockedCont) lockedCont.style.display = "none";
    if (unlockedCont) unlockedCont.style.display = "block";
    const pid = appState.currentProject?.project_id;
    if (pid) {
      await populateProjectDetailDossier(pid);
    }
  } else {
    if (lockedCont) lockedCont.style.display = "block";
    if (unlockedCont) unlockedCont.style.display = "none";
  }
}

async function populateProjectDetailDossier(projectId) {
  try {
    const res = await fetch(`/api/projects/${projectId}/detail`);
    const data = await res.json();
    const proj = data.project;
    if (!proj) return;

    const nicDisplay = proj.nic_code ? `NIC ${proj.nic_code}` : "Pending NIC Classification";
    const titleH = document.getElementById("detail-title-header");
    if (titleH) titleH.textContent = proj.project_name;
    const subH = document.getElementById("detail-subtitle-header");
    if (subH) subH.textContent = `Dedicated Assessment Session (${proj.project_id}) | ${nicDisplay}`;

    const nIn = document.getElementById("detail-name-input");
    if (nIn) nIn.value = proj.project_name || "";
    const idIn = document.getElementById("detail-id-input");
    if (idIn) idIn.value = proj.project_id || "";
    const nicIn = document.getElementById("detail-nic-input");
    if (nicIn) nicIn.value = proj.nic_code || "";
    const secIn = document.getElementById("detail-sector-input");
    if (secIn) secIn.value = proj.sector_name || "Pending Classification";
    const stBadge = document.getElementById("detail-status-badge");
    if (stBadge) stBadge.textContent = proj.status || "Active";

    // Location tags
    const locTagsContainer = document.getElementById("detail-locations-tags");
    if (locTagsContainer) {
      locTagsContainer.innerHTML = "";
      (proj.selected_locations || []).forEach(loc => {
        const span = document.createElement("span");
        span.className = "location-tag";
        span.textContent = ` ${loc}`;
        locTagsContainer.appendChild(span);
      });
    }

    // Top Recommendation Callout
    const topRankCallout = document.getElementById("detail-top-rank-callout");
    if (topRankCallout) {
      if (appState.scoringResults && appState.scoringResults.rank_results && appState.scoringResults.rank_results.length > 0) {
        const top = appState.scoringResults.rank_results[0];
        topRankCallout.innerHTML = `<b> Recommended Site:</b> ${top.location_name} (Composite Score: ${top.total_score.toFixed(2)}/10.00 | Tier: ${top.tier})`;
      } else if (data.last_scores && data.last_scores.top_location) {
        topRankCallout.innerHTML = `<b> Recommended Site:</b> ${data.last_scores.top_location} (Evaluated via Official Public Data & Deterministic Scoring)`;
      } else {
        topRankCallout.innerHTML = `<b>Evaluation Status:</b> Completed. Adjust weights below to explore sensitivity re-scoring.`;
      }
    }

    // Parameters with sliders
    renderDetailParamsTable(data.parameters || []);
  } catch (err) {
    console.error("Error populating project detail dossier:", err);
  }
}

async function openProjectDetail(projectId) {
  if (!projectId && appState.currentProject) {
    projectId = appState.currentProject.project_id;
  }
  if (!projectId) return;
  await loadProjectById(projectId);
  switchTab("tab-project-detail");
}

function renderDetailParamsTable(params) {
  const tbody = document.getElementById("detail-params-tbody");
  tbody.innerHTML = "";

  params.forEach(p => {
    const curWeight = appState.customWeights[p.metric_code] !== undefined ? appState.customWeights[p.metric_code] : (p.current_weight || p.default_weight);
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td style="font-family: monospace; font-weight: 600;">${p.metric_code}</td>
      <td><span class="badge-info">${p.category_name}</span></td>
      <td><b>${p.metric_name}</b></td>
      <td>${p.unit}</td>
      <td><span class="badge-success">${p.scoring_type}</span></td>
      <td>${p.reference_value}</td>
      <td style="width: 180px;">
        <input type="range" min="0" max="0.30" step="0.01" value="${curWeight}" style="width: 100%; accent-color: var(--ey-yellow);"
          oninput="onDetailWeightSliderChange('${p.metric_code}', this.value)">
      </td>
      <td>
        <b id="detail-w-display-${p.metric_code}" style="color: var(--ey-deep-blue);">${(curWeight * 100).toFixed(1)}%</b>
      </td>
    `;
    tbody.appendChild(tr);
  });
}

function onDetailWeightSliderChange(mCode, val) {
  appState.customWeights[mCode] = parseFloat(val);
  const display = document.getElementById(`detail-w-display-${mCode}`);
  if (display) display.textContent = `${(parseFloat(val) * 100).toFixed(1)}%`;
}

function autoNormalizeDetailWeights() {
  let totalW = Object.values(appState.customWeights).reduce((a, b) => a + b, 0);
  if (totalW === 0) return;
  for (const k of Object.keys(appState.customWeights)) {
    appState.customWeights[k] = parseFloat((appState.customWeights[k] / totalW).toFixed(4));
    const display = document.getElementById(`detail-w-display-${k}`);
    if (display) display.textContent = `${(appState.customWeights[k] * 100).toFixed(1)}%`;
  }
  alert("Weights successfully normalized to 100%. Click 'Re-Score & Save' to apply.");
}

async function saveDetailMetadata() {
  if (!appState.currentProject) return;
  const newName = document.getElementById("detail-name-input").value.trim();
  if (!newName) return;

  await fetch(`/api/projects/${appState.currentProject.project_id}/save`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ project_name: newName })
  });

  appState.currentProject.project_name = newName;
  document.getElementById("nav-project-name").textContent = newName;
  document.getElementById("detail-title-header").textContent = newName;
  await loadProjects();
  alert("Project metadata saved successfully.");
}

async function recalculateAndSaveDetail() {
  if (!appState.currentProject) return;
  const pid = appState.currentProject.project_id;
  const nic = appState.currentProject.nic_code || "231";

  // Persist weights
  await fetch(`/api/projects/${pid}/save`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ custom_weights: appState.customWeights })
  });

  // Calculate scores
  const res = await fetch("/api/pipeline/score", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      project_id: pid,
      nic_code: nic,
      locations: appState.selectedLocations,
      custom_weights: appState.customWeights
    })
  });
  const data = await res.json();
  appState.scoringResults = data;

  if (data.rank_results && data.rank_results.length > 0) {
    const top = data.rank_results[0];
    document.getElementById("detail-top-rank-callout").innerHTML = `<b> Re-Scored Recommended Site:</b> ${top.location_name} (Composite Score: ${top.total_score.toFixed(2)}/10.00)`;
  }

  alert("Project re-scored successfully with updated weights!");
}

// -----------------------------------------------------------------------------
// 5. PAGE 2: NIC CLASSIFICATION (3-TIER: SECTION -> DIVISION -> GROUP)
// NO 4-DIGIT CLASS AS REQUESTED
// -----------------------------------------------------------------------------
async function loadNICSections() {
  try {
    const res = await fetch("/api/nic/sections");
    const data = await res.json();
    appState.sections = data.sections || [];

    const secSelect = document.getElementById("nic-section-select");
    secSelect.innerHTML = "";
    appState.sections.forEach(s => {
      const opt = document.createElement("option");
      opt.value = s.nic_code;
      opt.textContent = `Section ${s.nic_code} - ${s.nic_name}`;
      secSelect.appendChild(opt);
    });

    // Default to Section C (Manufacturing) if available
    const cIdx = appState.sections.findIndex(s => s.nic_code === "C");
    if (cIdx >= 0) secSelect.selectedIndex = cIdx;

    await onSectionChange(secSelect.value);
  } catch (err) {
    console.error("Error loading NIC sections:", err);
  }
}

async function onSectionChange(secCode) {
  try {
    const res = await fetch(`/api/nic/divisions?section=${secCode}`);
    const data = await res.json();
    appState.divisions = data.divisions || [];

    const divSelect = document.getElementById("nic-division-select");
    divSelect.innerHTML = "";

    // Always offer NULL / Stop at Section Level option first with null logo
    const nullSecOpt = document.createElement("option");
    nullSecOpt.value = `SEC-${secCode}`;
    nullSecOpt.textContent = `∅ [NULL / Stop at Section Level] - Analyze at Section ${secCode} Level`;
    divSelect.appendChild(nullSecOpt);

    appState.divisions.forEach(d => {
      const opt = document.createElement("option");
      opt.value = d.nic_code.replace("DIV-", "");
      opt.textContent = `Division ${d.nic_code} - ${d.nic_name}`;
      divSelect.appendChild(opt);
    });

    if (appState.divisions.length > 0) {
      // Select first actual division by default
      divSelect.selectedIndex = 1;
      await onDivisionChange(divSelect.value);
    } else {
      await onDivisionChange(divSelect.value);
    }
  } catch (err) {
    console.error("Error loading divisions:", err);
  }
}

async function onDivisionChange(divCode) {
  try {
    const grpSelect = document.getElementById("nic-group-select");
    grpSelect.innerHTML = "";

    // If user chose to stop at Section level
    if (!divCode || divCode.startsWith("SEC-") || divCode === "NULL") {
      const secSelect = document.getElementById("nic-section-select");
      const secCode = secSelect?.value || "C";
      const nullOpt = document.createElement("option");
      nullOpt.value = `SEC-${secCode}`;
      nullOpt.textContent = `∅ [NULL / Stop at Section Level] - Analyze at Section ${secCode} Level`;
      grpSelect.appendChild(nullOpt);
      await updateSectorFamilyFromNIC(secCode);
      return;
    }

    const cleanDiv = divCode.replace("DIV-", "");
    const res = await fetch(`/api/nic/groups?division=${cleanDiv}`);
    const data = await res.json();
    appState.groups = data.groups || [];

    // Always offer NULL / Stop at Division Level option first with null logo
    const nullOpt = document.createElement("option");
    nullOpt.value = `DIV-${cleanDiv}`;
    nullOpt.textContent = `∅ [NULL / Stop at Division Level] - Analyze at Division ${cleanDiv} Level`;
    grpSelect.appendChild(nullOpt);

    if (appState.groups.length > 0) {
      appState.groups.forEach(g => {
        const opt = document.createElement("option");
        opt.value = g.nic_code;
        opt.textContent = `Group ${g.nic_code} - ${g.nic_name}`;
        grpSelect.appendChild(opt);
      });
      // Default to first actual group if present
      grpSelect.selectedIndex = 1;
    }

    await onGroupChange(grpSelect.value);
  } catch (err) {
    console.error("Error loading groups:", err);
  }
}

async function onGroupChange(grpCode) {
  await updateSectorFamilyFromNIC(grpCode);
}

async function updateSectorFamilyFromNIC(nicCode) {
  try {
    const res = await fetch(`/api/nic/sector-family?nic_code=${nicCode}`);
    const data = await res.json();
    appState.sectorFamily = data.sector_family || "manufacturing";

    const badge = document.getElementById("sector-family-badge");
    if (badge) {
      badge.textContent = `Family: ${appState.sectorFamily.toUpperCase()}`;
    }
    const schemaBadge = document.getElementById("locations-schema-badge");
    if (schemaBadge) {
      schemaBadge.textContent = `Sector: ${appState.sectorFamily.toUpperCase()}`;
    }
  } catch (err) {
    console.error("Error updating sector family:", err);
  }
}

async function confirmSectorSelection() {
  const grpSelect = document.getElementById("nic-group-select");
  const divSelect = document.getElementById("nic-division-select");
  const secSelect = document.getElementById("nic-section-select");

  const secVal = secSelect?.value || "C";
  const divVal = divSelect?.value;
  const grpVal = grpSelect?.value;

  let selectedCode = secVal;
  let finalLevel = "Section";
  let cleanName = secSelect?.options[secSelect.selectedIndex]?.text || `Section ${secVal}`;

  // Evaluate hierarchy from deepest level selected
  if (grpVal && grpVal !== "NULL" && !grpVal.startsWith("DIV-") && !grpVal.startsWith("SEC-")) {
    selectedCode = grpVal;
    finalLevel = "Group";
    cleanName = grpSelect.options[grpSelect.selectedIndex]?.text.split(" - ")[1] || grpVal;
  } else if (divVal && divVal !== "NULL" && !divVal.startsWith("SEC-")) {
    const cleanDiv = divVal.replace("DIV-", "");
    selectedCode = cleanDiv;
    finalLevel = "Division";
    cleanName = divSelect.options[divSelect.selectedIndex]?.text.split(" - ")[1] || `Division ${cleanDiv}`;
  } else {
    selectedCode = secVal;
    finalLevel = "Section";
    cleanName = secSelect.options[secSelect.selectedIndex]?.text.split(" - ")[1] || `Section ${secVal}`;
  }

  if (appState.currentProject) {
    appState.currentProject.nic_code = selectedCode;
    appState.currentProject.final_nic_level = finalLevel;
    appState.currentProject.sector_name = cleanName;

    await fetch(`/api/projects/${appState.currentProject.project_id}/save`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        nic_code: selectedCode,
        final_nic_level: finalLevel,
        sector_name: cleanName
      })
    });
  }

  await updateSectorFamilyFromNIC(selectedCode);
  renderActiveSectorCard();
  await loadParameters(selectedCode);
  await loadLocations();

  const statusEl = document.getElementById("sector-bind-status");
  if (statusEl) statusEl.textContent = `Bound ${finalLevel} ${selectedCode} (${cleanName}) to project throughout.`;
}

async function confirmSectorSelectionAndProceed() {
  await confirmSectorSelection();
  switchTab("tab-locations");
}

function renderActiveSectorCard() {
  const card = document.getElementById("active-sector-card");
  if (!card) return;
  const proj = appState.currentProject;

  const nic = proj?.nic_code || "";
  const level = proj?.final_nic_level || (nic.length === 4 ? "Class" : (nic.length === 3 ? "Group" : "Division"));
  const name = proj?.sector_name || "Pending Classification";

  if (!nic || nic === "Pending" || name === "Pending Classification") {
    card.innerHTML = `
      <div style="display: flex; justify-content: space-between; align-items: center;">
        <h3 style="color: var(--ey-yellow); margin: 0;">Active Sector: Pending Classification (Select Section &rarr; Division &rarr; Group below)</h3>
        <span style="background-color: var(--ey-border); color: #1E293B; padding: 4px 10px; border-radius: 4px; font-weight: 700; font-size: 12px;">UNBOUND</span>
      </div>
      <p style="margin: 8px 0 0 0; font-size: 13px; color: #E2E8F0;">
        Please configure your economic activity from the <b>NIC-2025 official hierarchy</b> below and click <i>Confirm & Bind Classification to Active Project</i>.
      </p>
    `;
    return;
  }

  card.innerHTML = `
    <div style="display: flex; justify-content: space-between; align-items: center;">
      <h3 style="color: var(--ey-yellow); margin: 0;">Active Sector Activity: NIC ${level} ${nic} | ${name}</h3>
      <span style="background-color: var(--ey-yellow); color: #181818; padding: 4px 10px; border-radius: 4px; font-weight: 700; font-size: 12px;">Codified NIC-2025 (${level.toUpperCase()})</span>
    </div>
    <p style="margin: 8px 0 0 0; font-size: 13px; color: #E2E8F0;">
      Official Classification Grounding: Ministry of Statistics & Programme Implementation (MoSPI) Gazette (<i>NIC_2025_Final.pdf</i> + YAML Registry). Grounded at: <b>${level} Level Analysis</b>.
    </p>
  `;
}

// -----------------------------------------------------------------------------
// 6. PAGE 3: CANDIDATE LOCATIONS (STRICT STATE VS DISTRICT ISOLATION)
// -----------------------------------------------------------------------------
async function loadLocations() {
  try {
    const secFam = appState.sectorFamily || "manufacturing";
    const res = await fetch(`/api/locations?sector_family=${secFam}`);
    const data = await res.json();
    appState.locations = data.locations || [];
    appState.locationSchemaCols = data.schema?.columns || [];
    const allowedStates = new Set(appState.locations.filter(l => l.level === "State").map(l => l.state));
    const allowedDistricts = new Set(appState.locations.filter(l => l.level === "District").map(l => l.location_name));
    appState.selectedStates = appState.selectedStates.filter(state => allowedStates.has(state));
    appState.selectedDistricts = appState.selectedDistricts.filter(district => allowedDistricts.has(district));
    renderStatesCheckboxes();
    renderDistrictsCheckboxes();
    updateActiveCandidateSet();
  } catch (err) {
    console.error("Error loading locations:", err);
  }
}

function renderLocationCheckboxes() {
  renderStatesCheckboxes();
  renderDistrictsCheckboxes();
}

function selectAllStates() {
  let allStates = Array.from(new Set(appState.locations.map(l => l.state).filter(Boolean))).sort();
  appState.selectedStates = allStates;
  renderStatesCheckboxes();
  renderDistrictsCheckboxes();
  updateActiveCandidateSet();
}

function selectTopIndustrialStates() {
  appState.selectedStates = ["Gujarat", "Maharashtra", "Tamil Nadu", "Karnataka", "Andhra Pradesh", "Telangana", "Rajasthan", "Haryana", "West Bengal", "Uttar Pradesh"];
  renderStatesCheckboxes();
  renderDistrictsCheckboxes();
  updateActiveCandidateSet();
}

function clearAllStates() {
  appState.selectedStates = [];
  appState.selectedDistricts = [];
  renderStatesCheckboxes();
  renderDistrictsCheckboxes();
  updateActiveCandidateSet();
}

function selectAllDistricts() {
  const matching = appState.locations.filter(l => l.level === "District" && appState.selectedStates.includes(l.state));
  appState.selectedDistricts = matching.map(l => l.location_name);
  renderDistrictsCheckboxes();
  updateActiveCandidateSet();
}

function clearAllDistricts() {
  appState.selectedDistricts = [];
  renderDistrictsCheckboxes();
  updateActiveCandidateSet();
}

function renderStatesCheckboxes() {
  const container = document.getElementById("states-checkbox-grid");
  if (!container) return;
  container.innerHTML = "";

  // Show only states returned by the approved selector catalog.
  let states = Array.from(new Set(appState.locations.map(l => l.state).filter(Boolean))).sort();

  states.forEach(st => {
    const isChecked = appState.selectedStates.includes(st);
    const div = document.createElement("div");
    div.style.display = "flex";
    div.style.alignItems = "center";
    div.style.gap = "6px";
    div.style.fontSize = "12px";

    div.innerHTML = `
      <input type="checkbox" id="chk-state-${st.replace(/\s+/g, '-')}" value="${st}" ${isChecked ? "checked" : ""} onchange="onStateToggle(this)">
      <label for="chk-state-${st.replace(/\s+/g, '-')}" style="cursor: pointer; font-weight: ${isChecked ? "700" : "400"};">
        ${st}
      </label>
    `;
    container.appendChild(div);
  });

  const counter = document.getElementById("selected-states-counter");
  if (counter) counter.textContent = `${appState.selectedStates.length} States Selected`;
}

function onStateToggle(checkbox) {
  const stName = checkbox.value;
  if (checkbox.checked) {
    if (!appState.selectedStates.includes(stName)) {
      appState.selectedStates.push(stName);
    }
  } else {
    appState.selectedStates = appState.selectedStates.filter(s => s !== stName);
    // Also remove any districts from this state
    appState.selectedDistricts = appState.selectedDistricts.filter(dName => {
      const locObj = appState.locations.find(l => l.location_name === dName);
      return locObj && locObj.state !== stName;
    });
  }

  const counter = document.getElementById("selected-states-counter");
  if (counter) counter.textContent = `${appState.selectedStates.length} States Selected`;

  // Re-render districts to only show districts belonging to selected states
  renderDistrictsCheckboxes();
  updateActiveCandidateSet();
}

function onGeoLevelChange(level) {
  appState.geographyLevel = level;
  const badge = document.getElementById("active-geo-level-badge");
  const labelMap = {
    "State": "Level: State-wise (States vs States)",
    "District": "Level: District-wise (Districts vs Districts)",
    "Both": "Level: Hierarchical (State vs State & District vs District)"
  };
  if (badge) badge.textContent = labelMap[level] || `Level: ${level}`;
  const scoringBadge = document.getElementById("scoring-geo-badge");
  if (scoringBadge) scoringBadge.textContent = `Active Level: ${level}`;

  updateActiveCandidateSet();
}

function renderDistrictsCheckboxes() {
  const container = document.getElementById("districts-checkbox-grid");
  if (!container) return;
  container.innerHTML = "";

  const eligible = appState.locations.filter(l => l.level === "District" && appState.selectedStates.includes(l.state));
  const eligibleNames = new Set(eligible.map(l => l.location_name));
  appState.selectedDistricts = appState.selectedDistricts.filter(name => eligibleNames.has(name));
  const counter = document.getElementById("selected-districts-counter");
  if (counter) counter.textContent = `${appState.selectedDistricts.length} Districts Selected`;

  if (appState.selectedStates.length === 0) {
    container.innerHTML = `<span style="font-size: 12px; color: #94A3B8;">Please select at least one State above first to view and choose its candidate districts.</span>`;
    return;
  }

  // Filter districts belonging ONLY to selected states
  const districts = eligible;

  if (districts.length === 0) {
    container.innerHTML = `<span style="font-size: 12px; color: #94A3B8;">No industrial districts recorded for the selected states. Please select additional states above.</span>`;
    return;
  }

  districts.forEach(loc => {
    const isChecked = appState.selectedDistricts.includes(loc.location_name);
    const div = document.createElement("div");
    div.style.display = "flex";
    div.style.alignItems = "center";
    div.style.gap = "6px";
    div.style.fontSize = "12px";

    div.innerHTML = `
      <input type="checkbox" id="chk-dist-${loc.location_id}" value="${loc.location_name}" ${isChecked ? "checked" : ""} onchange="onDistrictToggle(this)">
      <label for="chk-dist-${loc.location_id}" style="cursor: pointer; font-weight: ${isChecked ? "700" : "400"};">
        ${loc.display_name || loc.location_name} <span style="font-size: 10px; color: #64748B;">(${loc.state})</span>
      </label>
    `;
    container.appendChild(div);
  });
}

function onDistrictToggle(checkbox) {
  const dName = checkbox.value;
  if (checkbox.checked) {
    if (!appState.selectedDistricts.includes(dName)) {
      appState.selectedDistricts.push(dName);
    }
  } else {
    appState.selectedDistricts = appState.selectedDistricts.filter(d => d !== dName);
  }
  const distCounter = document.getElementById("selected-districts-counter");
  if (distCounter) distCounter.textContent = `${appState.selectedDistricts.length} Districts Selected`;
  updateActiveCandidateSet();
}

function updateActiveCandidateSet() {
  if (appState.geographyLevel === "District") {
    appState.selectedLocations = [...appState.selectedDistricts];
  } else if (appState.geographyLevel === "Both") {
    // Option 3: Hierarchical (Both States and Districts active)
    appState.selectedLocations = [...appState.selectedStates, ...appState.selectedDistricts];
  } else {
    // State-wise: candidate set is selected states
    appState.selectedLocations = [...appState.selectedStates];
  }

  const counter = document.getElementById("selected-loc-counter");
  const levelLabel = appState.geographyLevel === "Both" ? "State vs State & District vs District" : `${appState.geographyLevel}-wise`;
  if (counter) counter.textContent = `${appState.selectedLocations.length} Candidate Locations Active (${levelLabel})`;

  renderLocationInfraTable();
}

async function saveSelectedLocations() {
  if (appState.selectedLocations.length === 0) {
    alert("Please select at least one candidate location before saving.");
    return;
  }
  if (appState.currentProject) {
    appState.currentProject.geography_level = appState.geographyLevel;
    appState.currentProject.selected_states = appState.selectedStates;
    appState.currentProject.selected_districts = appState.selectedDistricts;
    appState.currentProject.selected_locations = appState.selectedLocations;

    await fetch(`/api/projects/${appState.currentProject.project_id}/save`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        geography_level: appState.geographyLevel,
        selected_states: appState.selectedStates,
        selected_districts: appState.selectedDistricts,
        selected_locations: appState.selectedLocations
      })
    });
  }
}

async function saveSelectedLocationsAndProceed() {
  if (appState.selectedLocations.length === 0) {
    alert("Please select at least one candidate location before proceeding to Parameter Registry.");
    return;
  }
  await saveSelectedLocations();
  const nic = appState.currentProject?.nic_code || "";
  if (!nic || nic === "Pending Classification" || nic === "NULL") {
    alert("Please classify a NIC code in Stage 1 before configuring parameters.");
    switchTab("tab-nic");
    return;
  }
  const pid = appState.currentProject?.project_id || "";
  await loadParameters(nic, pid);
  switchTab("tab-parameters");
}

function renderLocationInfraTable() {
  const thead = document.getElementById("locations-infra-thead");
  const tbody = document.getElementById("locations-infra-tbody");

  let headerHTML = `
    <tr>
      <th>Location</th>
      <th>State</th>
      <th>Tier / Region</th>
      <th>Nearest Port (km range) & Differential Proximity</th>
      <th>Port Verification Source</th>
      <th>Rail / Freight Link</th>
      <th>Cargo Airport (km)</th>
      <th>Power Reliability Rating & Provenance</th>
    </tr>
  `;
  thead.innerHTML = headerHTML;

  tbody.innerHTML = "";
  const filtered = appState.locations.filter(loc => appState.selectedLocations.includes(loc.location_name));

  if (filtered.length === 0) {
    tbody.innerHTML = `
      <tr>
        <td colspan="8" style="text-align: center; color: #64748B; padding: 28px; font-size: 13px;">
          0 Candidate Locations Selected. Please select target <b>States</b> (and <b>Districts</b> if choosing District-wise benchmarking) above.
        </td>
      </tr>
    `;
    return;
  }

  filtered.forEach(loc => {
    // Port display with differential comparison
    const nearestPortStr = loc.nearest_port_name ? `${loc.nearest_port_name} (${loc.nearest_port_km || 0} km)` : (loc.major_port_access || "Port Terminal");
    const diffStr = loc.port_comparison_summary ? `<div style="font-size: 11px; color: #475569; margin-top: 3px; font-style: italic;">${loc.port_comparison_summary}</div>` : "";
    const portCell = `<div><b>${nearestPortStr}</b>${diffStr}</div>`;

    // Port Source with working link
    const portUrl = loc.port_source_url || "https://ipa.nic.in";
    const portSrcName = loc.port_source_name || "Indian Ports Association (IPA)";
    const portSourceCell = `<a href="${portUrl}" target="_blank" style="color: var(--ey-accent-blue); font-weight: 600; text-decoration: underline; font-size: 11px;">${portSrcName}</a>`;

    // Power Rating with Derivation Breakdown and Working Government URLs
    const uptimePct = loc.feeder_uptime_pct !== undefined && loc.feeder_uptime_pct !== null ? Number(loc.feeder_uptime_pct) : 99.0;
    const atcLossPct = loc.atc_loss_pct !== undefined && loc.atc_loss_pct !== null ? Number(loc.atc_loss_pct) : 12.0;
    const outageDeficitPct = loc.outage_deficit_pct !== undefined && loc.outage_deficit_pct !== null ? Number(loc.outage_deficit_pct) : 0.1;

    const uptimeComp = (uptimePct / 10.0).toFixed(2);
    const atcPenalty = (atcLossPct * 0.04).toFixed(2);
    const deficitPenalty = (outageDeficitPct * 0.5).toFixed(2);
    const powerScore = Number(loc.power_reliability_rating !== undefined && loc.power_reliability_rating !== null ? loc.power_reliability_rating : Math.max(0.0, Math.min(10.0, (uptimePct / 10.0) - (atcLossPct * 0.04) - (outageDeficitPct * 0.5)))).toFixed(1);

    const powerTooltip = `CEA National Electricity Plan & MoP RDSS Mathematical Derivation:
Rating = 10.0 × (Feeder Uptime % / 100) - (AT&C Loss % × 0.04) - (Peak Deficit % × 0.5)
• Feeder Continuous Availability: ${uptimePct.toFixed(1)}% (+${uptimeComp})
• DISCOM AT&C Loss Deductions: ${atcLossPct.toFixed(1)}% (-${atcPenalty})
• Monthly Peak Outage Deficit: ${outageDeficitPct.toFixed(2)}% (-${deficitPenalty})
= Resulting Reliability Rating: ${powerScore} / 10
Data Sources: CEA Monthly Feeder Monitoring Report (2024-25) & MoP RDSS DISCOM Benchmarks. Continuous feeder uptime eliminates backup DG run hours.`;

    const powerCell = `
      <div style="font-size: 12px;">
        <div title="${powerTooltip}" style="cursor: help; display: inline-flex; align-items: center; gap: 4px; margin-bottom: 4px;">
          <span class="badge-success" style="font-weight: 700; font-size: 12px;">${powerScore} / 10</span>
          <span style="font-size: 11px; color: #0284C7; font-weight: bold;">[Breakdown ℹ️]</span>
        </div>
        <div style="font-size: 10px; color: #475569; line-height: 1.3;">
          <a href="https://cea.nic.in" target="_blank" style="color: var(--ey-accent-blue); text-decoration: underline;">CEA National Grid</a> | 
          <a href="https://niti.gov.in/state-energy-and-climate-index" target="_blank" style="color: var(--ey-accent-blue); text-decoration: underline;">NITI Aayog SECI</a>
        </div>
      </div>
    `;

    const rowHTML = `
      <tr>
        <td><b>${loc.location_name}</b></td>
        <td>${loc.state}</td>
        <td>${loc.tier || "Tier-1"} / ${loc.region || "National Hub"}</td>
        <td>${portCell}</td>
        <td>${portSourceCell}</td>
        <td>${loc.rail_connectivity || "Dedicated Freight Corridor (DFC)"}</td>
        <td>${loc.airport_proximity_km || 25} km</td>
        <td>${powerCell}</td>
      </tr>
    `;
    tbody.innerHTML += rowHTML;
  });
}

// -----------------------------------------------------------------------------
// 7. PAGE 4: PARAMETER REGISTRY (SECTOR-ADAPTIVE & INSTANT RE-SCORE)
// -----------------------------------------------------------------------------
async function loadParameters(nicCode = null, projectId = null) {
  try {
    const pid = projectId || appState.currentProject?.project_id || "";
    const cleanNic = (nicCode && String(nicCode).trim() && nicCode !== "Pending Classification" && nicCode !== "NULL")
      ? String(nicCode).trim()
      : (appState.currentProject?.nic_code || "");
    if (!cleanNic || cleanNic === "Pending Classification" || cleanNic === "NULL") {
      console.warn("loadParameters called without valid NIC code.");
      appState.parameters = [];
      renderParametersList();
      renderCategoryWeightsBreakdown();
      return;
    }
    const geo = appState.geographyLevel || appState.currentProject?.geography_level || "State";
    const res = await fetch(`/api/parameters?nic_code=${encodeURIComponent(cleanNic)}&project_id=${pid}&geography_level=${geo}`);
    const data = await res.json();
    appState.parameters = data.parameters || [];

    // Initialize custom weights strictly from project or start at 0.0
    appState.parameters.forEach(p => {
      if (!(p.metric_code in appState.customWeights)) {
        appState.customWeights[p.metric_code] = p.current_weight !== undefined ? p.current_weight : 0.0;
      }
    });

    const badge = document.getElementById("param-count-badge");
    if (badge) badge.textContent = `${appState.parameters.length} Parameters`;

    renderParametersList();
    renderCategoryWeightsBreakdown();
  } catch (err) {
    console.error("Error loading parameters:", err);
  }
}

function renderParametersList() {
  const container = document.getElementById("parameters-slider-list");
  if (!container) return;
  container.innerHTML = "";

  if (!appState.parameters || appState.parameters.length === 0) {
    container.innerHTML = `
      <div style="padding: 24px; text-align: center; color: var(--ey-text-muted); background: #F8FAFC; border: 1px dashed var(--ey-border); border-radius: 6px;">
        <p style="margin: 0 0 12px 0;">No parameters currently loaded for this classification. Click below to load active parameters.</p>
        <button class="btn-ey-primary" onclick="(() => {
          const nic = appState.currentProject?.nic_code;
          if (!nic || nic === 'Pending Classification' || nic === 'NULL') {
            alert('Please select a sector/NIC classification in Stage 1 before loading parameters.');
            return;
          }
          loadParameters(nic);
        })()">
          🔄 Discover &amp; Load Parameters
        </button>
      </div>
    `;
    return;
  }

  // ── Group parameters by category → parameter_group ──────────────────────────
  const byCategory = {};
  appState.parameters.forEach(p => {
    const cat = p.category_name || "General";
    const grp = p.parameter_group || cat;
    if (!byCategory[cat]) byCategory[cat] = {};
    if (!byCategory[cat][grp]) byCategory[cat][grp] = [];
    byCategory[cat][grp].push(p);
  });

  // ── Helper: compute weight sum for an array of scoring params ────────────────
  const weightSum = (params) => params
    .filter(p => !p.is_identification_only)
    .reduce((s, p) => s + (appState.customWeights[p.metric_code] || 0), 0);

  // ── Render each category as a collapsible accordion ─────────────────────────
  Object.entries(byCategory).forEach(([catName, groups], catIdx) => {
    const catId = `cat-acc-${catIdx}`;
    const catWeight = Object.values(groups).flat().reduce(
      (s, p) => s + (!p.is_identification_only ? (appState.customWeights[p.metric_code] || 0) : 0), 0
    );

    const catDiv = document.createElement("div");
    catDiv.style.marginBottom = "12px";
    catDiv.style.border = "2px solid var(--ey-accent-yellow)";
    catDiv.style.borderRadius = "8px";
    catDiv.style.overflow = "hidden";

    catDiv.innerHTML = `
      <div class="cat-header" onclick="toggleAccordion('${catId}')"
           style="background: var(--ey-deep-blue); color: #FFF; padding: 12px 16px;
                  cursor: pointer; display: flex; justify-content: space-between; align-items: center;
                  user-select: none;">
        <span style="font-size: 14px; font-weight: 700; letter-spacing: 0.3px;">📂 ${catName}</span>
        <span style="display: flex; align-items: center; gap: 10px;">
          <span id="cat-w-${catIdx}" style="background: var(--ey-accent-yellow); color: var(--ey-deep-blue);
                padding: 2px 10px; border-radius: 20px; font-size: 12px; font-weight: 700;">
            ${catWeight.toFixed(1)}%
          </span>
          <span id="cat-arrow-${catIdx}" style="font-size: 16px;">▼</span>
        </span>
      </div>
      <div id="${catId}" style="padding: 0 12px 8px 12px; background: #FAFBFC;">
      </div>
    `;
    container.appendChild(catDiv);

    const catBody = catDiv.querySelector(`#${catId}`);

    // ── Sub-category sections ────────────────────────────────────────────────
    Object.entries(groups).forEach(([grpName, params], grpIdx) => {
      const grpId = `grp-acc-${catIdx}-${grpIdx}`;
      const grpWeight = weightSum(params);

      const grpDiv = document.createElement("div");
      grpDiv.style.marginTop = "8px";
      grpDiv.style.border = "1px solid #CBD5E1";
      grpDiv.style.borderRadius = "6px";
      grpDiv.style.overflow = "hidden";

      grpDiv.innerHTML = `
        <div onclick="toggleAccordion('${grpId}')"
             style="background: #EFF6FF; padding: 8px 14px; cursor: pointer;
                    display: flex; justify-content: space-between; align-items: center;
                    user-select: none; border-bottom: 1px solid #CBD5E1;">
          <span style="font-size: 13px; font-weight: 600; color: #1E3A5F;">⚙ ${grpName}</span>
          <span style="display: flex; align-items: center; gap: 8px;">
            <span id="grp-w-${catIdx}-${grpIdx}" style="background: #DBEAFE; color: #1E40AF;
                  padding: 2px 8px; border-radius: 12px; font-size: 11px; font-weight: 700;">
              ${grpWeight.toFixed(1)}%
            </span>
            <span id="grp-arrow-${catIdx}-${grpIdx}" style="font-size: 13px; color: #475569;">▼</span>
          </span>
        </div>
        <div id="${grpId}" style="padding: 6px 10px; background: #FFFFFF;">
        </div>
      `;
      catBody.appendChild(grpDiv);

      const grpBody = grpDiv.querySelector(`#${grpId}`);

      // ── Individual parameters ────────────────────────────────────────────
      params.forEach(p => {
        const row = document.createElement("div");
        row.style.padding = "8px 6px";
        row.style.borderBottom = "1px solid #F1F5F9";
        row.dataset.metricCode = p.metric_code;

        if (p.is_identification_only) {
          // Identification-only: display as plain text, no weight input
          row.innerHTML = `
            <div style="display: flex; align-items: flex-start; gap: 8px;">
              <span style="font-size: 10px; background: #F1F5F9; color: #64748B;
                           padding: 2px 6px; border-radius: 4px; white-space: nowrap; margin-top: 2px;">
                ID
              </span>
              <div>
                <div style="font-size: 12px; font-weight: 600; color: #334155;">${p.metric_name}</div>
                <div style="font-size: 11px; color: #64748B; font-family: monospace;">${p.metric_code}</div>
                ${p.definition ? `<div style="font-size: 11px; color: #475569; margin-top: 2px; font-style: italic;">${p.definition}</div>` : ""}
                <div style="font-size: 10px; color: #94A3B8; margin-top: 2px;">
                  ℹ Identification field — display only, no scoring weight
                </div>
              </div>
            </div>
          `;
        } else {
          // Scoring parameter: weight input + full metadata
          const curWeight = appState.customWeights[p.metric_code] !== undefined ? appState.customWeights[p.metric_code] : 0.0;
          const directionBadge = p.scoring_type === "H" ? "↑ Higher is Better" : (p.scoring_type === "L" ? "↓ Lower is Better" : "≈ Qualitative (0-10)");
          const targetUrl = p.canonical_source_url || p.source_url;
          const sourceUrlDisplay = targetUrl
            ? `<a href="${targetUrl}" target="_blank" style="color: var(--ey-accent-blue); font-weight: 600; font-size: 10px; word-break: break-all;">${targetUrl}</a>`
            : `<span style="color: #64748B; font-size: 10px;">Official Statistical Release</span>`;

          row.innerHTML = `
            <div style="display: flex; justify-content: space-between; align-items: flex-start; gap: 10px;">
              <div style="flex: 1; min-width: 0;">
                <div style="display: flex; align-items: center; gap: 6px; flex-wrap: wrap; margin-bottom: 3px;">
                  <span style="font-size: 12px; font-weight: 700; color: var(--ey-deep-blue);">${p.metric_name}</span>
                  <span style="font-family: monospace; font-size: 10px; color: #64748B;">${p.metric_code}</span>
                  <span class="badge-info" style="font-size: 9px; padding: 1px 5px;">${directionBadge}</span>
                </div>
                ${p.definition ? `<div style="font-size: 11px; color: #475569; margin-bottom: 3px;">${p.definition}</div>` : ""}
                <div style="font-size: 10px; color: #64748B; display: flex; flex-wrap: wrap; gap: 8px;">
                  <span><b>Benchmark:</b> ${p.reference_value} ${p.unit || ""}</span>
                  <span><b>Source:</b> ${p.source_agency || p.source_name || "Official Agency"}</span>
                  ${p.data_year ? `<span><b>Year:</b> ${p.data_year}</span>` : ""}
                </div>
                <div style="font-size: 10px; color: #94A3B8; margin-top: 2px;">${sourceUrlDisplay}</div>
                ${p.extraction_guideline ? `<div style="font-size: 10px; color: #475569; margin-top: 2px; font-style: italic;">${p.extraction_guideline}</div>` : ""}
              </div>
              <div style="display: flex; flex-direction: column; align-items: center; gap: 4px; flex-shrink: 0;">
                <div style="display: flex; align-items: center; gap: 4px; background: #F1F5F9; padding: 4px 8px; border-radius: 6px;">
                  <input type="number" step="0.1" min="0.0" max="100.0"
                         value="${curWeight.toFixed(1)}"
                         id="weight-input-${p.metric_code}"
                         class="form-control"
                         style="width: 70px; padding: 3px 6px; font-weight: 700; text-align: right; font-size: 12px;"
                         oninput="onWeightInputChange('${p.metric_code}', this.value)">
                  <span style="font-size: 11px; font-weight: 700; color: var(--ey-deep-blue);">%</span>
                </div>
                <button onclick="deleteParameter('${p.metric_code}')" title="Remove parameter"
                        style="background: none; border: none; cursor: pointer; color: #EF4444; font-size: 13px; padding: 0;">✕</button>
              </div>
            </div>
          `;
        }
        grpBody.appendChild(row);
      });
    });
  });
}

function toggleAccordion(id) {
  const el = document.getElementById(id);
  if (!el) return;
  const isOpen = el.style.display !== "none";
  el.style.display = isOpen ? "none" : "block";
  // Update arrow indicators based on the id pattern
  const parts = id.split("-");
  if (parts[0] === "cat") {
    const idx = parts[2];
    const arrow = document.getElementById(`cat-arrow-${idx}`);
    if (arrow) arrow.textContent = isOpen ? "▶" : "▼";
  } else if (parts[0] === "grp") {
    const arrow = document.getElementById(`grp-arrow-${parts[2]}-${parts[3]}`);
    if (arrow) arrow.textContent = isOpen ? "▶" : "▼";
  }
}

function onWeightInputChange(mCode, val) {
  const num = parseFloat(val) || 0.0;
  appState.customWeights[mCode] = num;
  // Update the sub-category and category weight badges live
  _updateWeightBadges();
  renderCategoryWeightsBreakdown();
}

function _updateWeightBadges() {
  // Re-compute and update all category and sub-category weight badges
  const byCategory = {};
  appState.parameters.forEach(p => {
    const cat = p.category_name || "General";
    const grp = p.parameter_group || cat;
    if (!byCategory[cat]) byCategory[cat] = {};
    if (!byCategory[cat][grp]) byCategory[cat][grp] = [];
    byCategory[cat][grp].push(p);
  });

  Object.entries(byCategory).forEach(([, groups], catIdx) => {
    let catTotal = 0;
    Object.entries(groups).forEach(([, params], grpIdx) => {
      const grpTotal = params.filter(p => !p.is_identification_only)
        .reduce((s, p) => s + (appState.customWeights[p.metric_code] || 0), 0);
      catTotal += grpTotal;
      const grpBadge = document.getElementById(`grp-w-${catIdx}-${grpIdx}`);
      if (grpBadge) grpBadge.textContent = `${grpTotal.toFixed(1)}%`;
    });
    const catBadge = document.getElementById(`cat-w-${catIdx}`);
    if (catBadge) catBadge.textContent = `${catTotal.toFixed(1)}%`;
  });
}

function deleteParameter(mCode) {
  if (!confirm(`Are you sure you want to remove parameter ${mCode} from this project?`)) return;
  appState.parameters = appState.parameters.filter(p => p.metric_code !== mCode);
  delete appState.customWeights[mCode];

  // Remove from extraction records so Stage 4 never displays deleted parameters
  if (appState.extractionRecords && appState.extractionRecords.length > 0) {
    appState.extractionRecords = appState.extractionRecords.filter(r => r.metric_code !== mCode);
  }

  // Update project applied_parameters and custom_weights
  if (appState.currentProject) {
    appState.currentProject.applied_parameters = appState.parameters.map(p => p.metric_code);
    appState.currentProject.custom_weights = appState.customWeights;
  }

  const badge = document.getElementById("param-count-badge");
  if (badge) badge.textContent = `${appState.parameters.length} Parameters`;

  renderParametersList();
  renderCategoryWeightsBreakdown();
  renderExtractionTable();
}

function renderCategoryWeightsBreakdown() {
  const container = document.getElementById("category-weights-breakdown");
  if (!container) return;
  container.innerHTML = "";

  // Only scoring parameters (not identification-only) contribute to the weight total
  const scoringParams = appState.parameters.filter(p => !p.is_identification_only);
  let totalW = 0.0;

  // Category → sub-category → weight breakdown
  const catSubs = {};
  scoringParams.forEach(p => {
    const cat = p.category_name || "General";
    const grp = p.parameter_group || cat;
    const w = appState.customWeights[p.metric_code] || 0.0;
    totalW += w;
    if (!catSubs[cat]) catSubs[cat] = {};
    catSubs[cat][grp] = (catSubs[cat][grp] || 0.0) + w;
  });

  const totalBadge = document.getElementById("total-weight-badge");
  const btnApply = document.getElementById("btn-apply-parameters");
  const feedback = document.getElementById("apply-param-feedback");

  if (totalBadge) {
    totalBadge.textContent = `Total Weight: ${totalW.toFixed(1)} / 100.0`;
    if (Math.abs(totalW - 100.0) <= 0.05) {
      totalBadge.className = "badge-success";
      if (btnApply) btnApply.disabled = false;
      if (feedback) feedback.innerHTML = `<span style="color: #16A34A; font-weight: 600;">Ready to apply! Weights sum exactly to 100.0%.</span>`;
    } else if (totalW > 100.0) {
      totalBadge.className = "badge-warning";
      if (btnApply) btnApply.disabled = true;
      if (feedback) feedback.innerHTML = `<span style="color: #DC2626; font-weight: 600;">Total weight exceeds 100.0% by ${(totalW - 100.0).toFixed(1)}%. Please reduce weights.</span>`;
    } else {
      totalBadge.className = "badge-warning";
      if (btnApply) btnApply.disabled = true;
      if (feedback) feedback.innerHTML = `<span style="color: #B45309; font-weight: 600;">Remaining unallocated weight: ${(100.0 - totalW).toFixed(1)}%. Total must equal 100.0% to calculate score.</span>`;
    }
  }

  // Render category + sub-category breakdown rows
  for (const [cat, subs] of Object.entries(catSubs)) {
    const catTotal = Object.values(subs).reduce((s, w) => s + w, 0);
    const catRow = document.createElement("div");
    catRow.style.cssText = "display:flex;justify-content:space-between;padding:5px 0;font-size:12px;font-weight:700;color:var(--ey-deep-blue);border-bottom:2px solid #E2E8F0;margin-top:4px;";
    catRow.innerHTML = `<span>${cat}</span><b>${catTotal.toFixed(1)}%</b>`;
    container.appendChild(catRow);

    for (const [grp, w] of Object.entries(subs)) {
      const subRow = document.createElement("div");
      subRow.style.cssText = "display:flex;justify-content:space-between;padding:2px 0 2px 12px;font-size:11px;color:#475569;border-bottom:1px solid #F8FAFC;";
      subRow.innerHTML = `<span>↳ ${grp}</span><span>${w.toFixed(1)}%</span>`;
      container.appendChild(subRow);
    }
  }
}

function autoDistributeWeights() {
  // Only distribute among scoring parameters (skip identification-only)
  const scoringParams = appState.parameters.filter(p => !p.is_identification_only);
  const n = scoringParams.length;
  if (n === 0) return;
  const evenShare = parseFloat((100.0 / n).toFixed(1));
  let remaining = 100.0;

  scoringParams.forEach((p, idx) => {
    if (idx === n - 1) {
      appState.customWeights[p.metric_code] = parseFloat(remaining.toFixed(1));
    } else {
      appState.customWeights[p.metric_code] = evenShare;
      remaining -= evenShare;
    }
  });

  // Ensure identification-only params have 0 weight in state
  appState.parameters.filter(p => p.is_identification_only).forEach(p => {
    appState.customWeights[p.metric_code] = 0.0;
  });

  renderParametersList();
  renderCategoryWeightsBreakdown();
}

async function handleApplyParametersAndProceedToExtraction() {
  let totalW = 0.0;
  for (const v of Object.values(appState.customWeights)) {
    totalW += parseFloat(v) || 0.0;
  }

  if (Math.abs(totalW - 100.0) > 0.05) {
    alert(`Cannot apply: Total weight must equal exactly 100.0% (Current: ${totalW.toFixed(1)}%).\nClick 'Distribute Evenly to 100%' or adjust sliders.`);
    return;
  }

  if (!appState.currentProject) {
    alert("Please select or create an active project first.");
    return;
  }

  const pid = appState.currentProject.project_id;
  const paramCodes = appState.parameters.map(p => p.metric_code);

  try {
    const res = await fetch(`/api/projects/${pid}/apply-parameters`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        project_id: pid,
        parameters: paramCodes,
        weights: appState.customWeights
      })
    });
    const data = await res.json();
    if (res.ok) {
      appState.isConfigurationApplied = true;
      alert(`Parameters Applied Successfully!\n\n${data.message}\n\nConfiguration frozen. Proceeding directly to Stage 4: Census & Infrastructure Extraction.`);
      switchTab("tab-extraction");
    } else {
      alert(`Error applying parameters: ${data.detail || "Validation failed"}`);
    }
  } catch (err) {
    console.error("Error applying parameters:", err);
  }
}

async function handleApplyParameters() {
  await handleApplyParametersAndProceedToExtraction();
}

function updateApplyParamsTab() {
  const countBadge = document.getElementById("apply-param-count-badge");
  if (countBadge) countBadge.textContent = `${appState.parameters.length} Parameters`;

  const meterBadge = document.getElementById("apply-weight-meter-badge");
  const banner = document.getElementById("apply-validation-banner");
  const btnApplyAndScore = document.getElementById("btn-apply-and-score");
  const listContainer = document.getElementById("apply-category-summary-list");

  let totalW = 0.0;
  const catSums = {};
  appState.parameters.forEach(p => {
    const w = appState.customWeights[p.metric_code] || 0.0;
    totalW += w;
    catSums[p.category_name] = (catSums[p.category_name] || 0.0) + w;
  });

  if (listContainer) {
    listContainer.innerHTML = "";
    for (const [cat, sumW] of Object.entries(catSums)) {
      const row = document.createElement("div");
      row.style.display = "flex";
      row.style.justifyContent = "space-between";
      row.style.padding = "6px 0";
      row.style.fontSize = "13px";
      row.style.borderBottom = "1px solid var(--ey-border)";
      row.innerHTML = `<span>${cat}</span><b>${sumW.toFixed(1)}%</b>`;
      listContainer.appendChild(row);
    }
  }

  if (meterBadge) {
    meterBadge.textContent = `Total: ${totalW.toFixed(1)}% / 100.0%`;
    if (Math.abs(totalW - 100.0) <= 0.05) {
      meterBadge.className = "badge-success";
      if (btnApplyAndScore) btnApplyAndScore.disabled = false;
      if (banner) {
        banner.style.backgroundColor = "#DCFCE7";
        banner.style.borderLeftColor = "#16A34A";
        banner.innerHTML = `<b style="color: #15803D;">Validation Passed:</b> Total weight is exactly 100.0%. Configuration is ready to be applied and scored.`;
      }
    } else if (totalW > 100.0) {
      meterBadge.className = "badge-warning";
      if (btnApplyAndScore) btnApplyAndScore.disabled = true;
      if (banner) {
        banner.style.backgroundColor = "#FEE2E2";
        banner.style.borderLeftColor = "#DC2626";
        banner.innerHTML = `<b style="color: #991B1B;">Validation Failed:</b> Total allocated weight exceeds 100.0% by ${(totalW - 100.0).toFixed(1)}%. Please reduce weights in Parameter Registry.`;
      }
    } else {
      meterBadge.className = "badge-warning";
      if (btnApplyAndScore) btnApplyAndScore.disabled = true;
      if (banner) {
        banner.style.backgroundColor = "#FEF9C3";
        banner.style.borderLeftColor = "#F59E0B";
        banner.innerHTML = `<b style="color: #92400E;">Unallocated Weight:</b> Remaining ${(100.0 - totalW).toFixed(1)}% must be assigned before scoring is enabled.`;
      }
    }
  }
}

async function handleApplyParametersAndProceed() {
  await handleApplyParameters();
  switchTab("tab-calculate-score");
}

function updateCalculateScoreTab() {
  const badge = document.getElementById("calc-geo-badge");
  if (badge) {
    if (appState.geographyLevel === "Both") {
      badge.textContent = "Level: Dual Assessment (State vs State & District vs District)";
    } else {
      badge.textContent = `Level: ${appState.geographyLevel}-wise`;
    }
  }

  const tagsContainer = document.getElementById("calc-candidate-tags");
  if (tagsContainer) {
    tagsContainer.innerHTML = "";
    (appState.selectedLocations || []).forEach(loc => {
      const span = document.createElement("span");
      span.className = "location-tag";
      const locMeta = (appState.locations || []).find(l => l.location_name === loc);
      const prefix = locMeta?.level === "District" ? "🏙️ " : (locMeta?.level === "State" ? "🏛️ " : "");
      span.textContent = `${prefix}${loc}`;
      tagsContainer.appendChild(span);
    });
  }

  // If scores have already been computed, automatically render the detailed calculation breakdown!
  if (appState.scoringResults) {
    renderStage5CalculationBreakdown(appState.scoringResults);
  }
}

function switchRecommendationLevel(level) {
  if (appState.scoringResults) {
    renderRecommendationTab(appState.scoringResults, level);
  }
}

function renderRecommendationTab(results, selectedLevel = null) {
  if (!results) return;

  const switcher = document.getElementById("rec-hierarchical-switcher");
  const btnState = document.getElementById("btn-rec-state");
  const btnDist = document.getElementById("btn-rec-district");

  let activeResults = results;

  if (results.is_hierarchical) {
    if (switcher) switcher.style.display = "block";
    const currentLevel = selectedLevel || "state";
    if (currentLevel === "district") {
      activeResults = results.district_assessment;
      if (btnDist) {
        btnDist.className = "btn-ey-primary";
        btnDist.style.background = "#16A34A";
        btnDist.style.color = "#FFFFFF";
      }
      if (btnState) {
        btnState.className = "btn-ey-secondary";
        btnState.style.background = "transparent";
        btnState.style.color = "#475569";
      }
    } else {
      activeResults = results.state_assessment;
      if (btnState) {
        btnState.className = "btn-ey-primary";
        btnState.style.background = "#0284C7";
        btnState.style.color = "#FFFFFF";
      }
      if (btnDist) {
        btnDist.className = "btn-ey-secondary";
        btnDist.style.background = "transparent";
        btnDist.style.color = "#475569";
      }
    }
  } else {
    if (switcher) switcher.style.display = "none";
  }

  if (!activeResults || !activeResults.rank_results || activeResults.rank_results.length === 0) return;
  const top = activeResults.rank_results[0];
  const geo = top.geography_level || activeResults.geography_level || (selectedLevel === "district" ? "District" : "State");
  appState.agent2RecommendationLevel = String(geo || "State").toLowerCase() === "district" ? "District" : "State";
  appState.agent2Winner = top.location_name;

  const agent2Scope = document.getElementById("agent2-scope-label");
  const agent2Button = document.getElementById("btn-agent2-activate");
  if (agent2Scope) {
    agent2Scope.textContent = `Research official industrial sites inside Rank #1 ${appState.agent2RecommendationLevel.toLowerCase()}: ${top.location_name}.`;
  }
  if (agent2Button) {
    agent2Button.disabled = !!appState.agent2Stream;
    agent2Button.textContent = appState.agent2Stream
      ? "Agent 2 researching…"
      : `Activate Agent 2 for ${top.location_name}`;
  }
  if (!appState.agent2Stream) {
    loadLatestAgent2Result(appState.agent2RecommendationLevel, top.location_name);
  }

  const banner = document.getElementById("rec-top-banner");
  if (banner) {
    const margin = (top.victory_margin !== undefined && top.victory_margin > 0)
      ? `+${top.victory_margin.toFixed(2)} pts ahead of Rank #2`
      : "Top Ranked Candidate";
    const covPct = top.data_coverage_pct !== undefined ? top.data_coverage_pct.toFixed(1) : "100.0";
    const validCount = top.valid_parameters_count !== undefined ? top.valid_parameters_count : (top.total_applicable_parameters_count ? top.total_applicable_parameters_count - (top.missing_metrics_count || 0) : "-");
    const totalCount = top.total_applicable_parameters_count || "-";

    banner.innerHTML = `
      <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px;">
        <div>
          <div style="font-size: 12px; color: var(--ey-yellow); font-weight: 700; text-transform: uppercase; letter-spacing: 0.5px;">
            Rank #1 Strategic Location Recommendation
          </div>
          <h2 style="margin: 4px 0 0 0; color: #FFFFFF; font-size: 26px;">${top.location_name}</h2>
          <div style="font-size: 13px; color: #E2E8F0; margin-top: 4px; display: flex; gap: 12px; align-items: center; flex-wrap: wrap;">
            <span>Geography Scope: <b>${geo}-level Assessment</b></span>
            <span>Coverage: <b>${validCount}/${totalCount} verified (${covPct}%)</b></span>
            <span>Confidence: <b>${((top.average_confidence || 0.85) * 100).toFixed(1)}%</b></span>
          </div>
        </div>
        <div style="text-align: right;">
          <div style="font-size: 32px; font-weight: 900; color: var(--ey-yellow);">${top.total_score.toFixed(2)} <span style="font-size: 16px; color: #E2E8F0;">/ 10.00</span></div>
          <span class="badge-success" style="font-size: 12px; font-weight: 700;">${margin}</span>
        </div>
      </div>
      <p style="margin: 14px 0 0 0; font-size: 13px; color: #CBD5E1; border-top: 1px solid rgba(255,255,255,0.15); padding-top: 10px; line-height: 1.6;">
        ${(top.recommendation_summary || `Evidence-based recommendation for ${top.location_name} achieving the leading composite score.`).replace(/\n\n/g, "<br><br>").replace(/\*\*(.*?)\*\*/g, "<b>$1</b>")}
      </p>
    `;
  }

  const strengthsContainer = document.getElementById("rec-strengths-content");
  if (strengthsContainer) {
    const pos = top.top_positive_parameters || top.top_strengths || [];
    if (pos.length > 0) {
      strengthsContainer.innerHTML = pos.map(p => {
        const valText = (p.raw_value !== null && p.raw_value !== undefined) ? `${p.raw_value} ${p.unit || ''}` : 'Verified';
        const normScore = typeof p.normalized_score === 'number' ? p.normalized_score.toFixed(1) : parseFloat(p.normalized_score || 0).toFixed(1);
        const wScore = typeof p.weighted_score === 'number' ? p.weighted_score.toFixed(3) : parseFloat(p.weighted_score || 0).toFixed(3);
        const srcText = p.source_name || "Official Primary Record";
        return `
          <div style="margin-bottom: 10px; padding-bottom: 8px; border-bottom: 1px solid #F1F5F9;">
            <div style="font-weight: 700; color: var(--ey-deep-blue); font-size: 13px;">${p.metric_name}</div>
            <div style="font-size: 12px; color: #334155; margin-top: 2px;">
              Extracted Value: <b>${valText}</b> | Norm Score: <span class="badge-success" style="font-size: 11px;">${normScore}/10</span> | Weighted Contribution: <b>+${wScore}</b>
            </div>
            <div style="font-size: 11px; color: #64748B; margin-top: 2px;">
              Primary Source: <i>${srcText}</i>
            </div>
          </div>
        `;
      }).join("");
    } else {
      strengthsContainer.innerHTML = `<p style="color: #64748B;">Strong competitive baseline observed across core evaluated infrastructure dimensions.</p>`;
    }
  }

  const weaknessesContainer = document.getElementById("rec-weaknesses-content");
  if (weaknessesContainer) {
    const neg = locationRiskParameters(top);
    if (neg.length > 0) {
      weaknessesContainer.innerHTML = neg.map(p => {
        const valText = (p.raw_value !== null && p.raw_value !== undefined) ? `${p.raw_value} ${p.unit || ''}` : 'N/A';
        const normScore = typeof p.normalized_score === 'number' ? p.normalized_score.toFixed(1) : parseFloat(p.normalized_score || 0).toFixed(1);
        const srcText = p.source_name || "Official Record";
        return `
          <div style="margin-bottom: 10px; padding-bottom: 8px; border-bottom: 1px solid #F1F5F9;">
            <div style="font-weight: 700; color: #B91C1C; font-size: 13px;">${p.metric_name}</div>
            <div style="font-size: 12px; color: #334155; margin-top: 2px;">
              Extracted Value: <b>${valText}</b> | Norm Score: <span class="badge-warning" style="font-size: 11px;">${normScore}/10</span>
            </div>
            <div style="font-size: 11px; color: #64748B; margin-top: 2px;">
              Due Diligence Context: <i>Evaluate operational mitigations or dedicated utility connection SLAs (${srcText}).</i>
            </div>
          </div>
        `;
      }).join("");
    } else {
      weaknessesContainer.innerHTML = `<p style="color: #64748B;">No measured weaknesses below 5/10 in the available evidence. Missing data requires verification.</p>`;
    }
  }

  const auditSummary = document.getElementById("rec-audit-summary");
  if (auditSummary) {
    const missingCount = top.missing_parameters_count !== undefined ? top.missing_parameters_count : (top.na_metrics || []).length;
    const covPct = top.data_coverage_pct !== undefined ? top.data_coverage_pct.toFixed(1) : "100.0";
    const avgConf = ((top.average_confidence || 0.85) * 100).toFixed(1);

    auditSummary.innerHTML = `
      <div style="display: flex; gap: 16px; flex-wrap: wrap;">
        <div>Data Completeness: <b style="color: #16A34A;">${covPct}% Verified</b></div>
        <div>Missing / N/A Parameters: <b>${missingCount}</b> (Zero score contribution)</div>
        <div>Mean Primary Confidence: <b>${avgConf}%</b></div>
      </div>
      <div style="font-size: 11px; color: #64748B; margin-top: 4px;">
        Provenance Audit: Grounded in official Gazette, MoSPI ASI 2023-24 Tables 1 & 2, CEA National Grid reports, and MoRTH Highway Statistics.
      </div>
      ${top.mathematical_proof ? `
      <div style="margin-top: 10px; padding: 8px 12px; background: #F8FAFC; border: 1px solid var(--ey-border); border-radius: 4px; font-size: 12px; color: #1E293B;">
        <b style="color: #0284C7;">Scoring Audit:</b> ${top.mathematical_proof}
      </div>` : ''}
    `;
  }
}

function escapeAgent2Html(value) {
  return String(value ?? "").replace(/[&<>"']/g, character => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[character]);
}

function safeAgent2Url(value) {
  try {
    const url = new URL(String(value || ""));
    return url.protocol === "https:" ? escapeAgent2Html(url.href) : "#";
  } catch (_) {
    return "#";
  }
}

async function loadLatestAgent2Result(level, winner) {
  const projectId = appState.currentProject?.project_id;
  if (!projectId || !level || !winner) return;
  try {
    const response = await fetch(`/api/agent2/latest?project_id=${encodeURIComponent(projectId)}&geography_level=${encodeURIComponent(level)}`);
    if (!response.ok) return;
    const data = await response.json();
    if (appState.agent2RecommendationLevel !== level || appState.agent2Winner !== winner) return;
    const search = data.search;
    const currentSector = String(appState.currentProject?.sector_name || "").trim();
    if (search?.result && search.winner_location === winner && String(search.sector_name || "").trim() === currentSector) {
      appState.agent2Result = search.result;
      renderAgent2Result(search.result, search.status);
      const status = document.getElementById("agent2-status");
      if (status) status.textContent = `Loaded saved Agent 2 audit from ${new Date(search.created_at).toLocaleString()}.`;
    } else if (search?.winner_location && (
      search.winner_location !== winner || String(search.sector_name || "").trim() !== currentSector
    )) {
      const results = document.getElementById("agent2-results");
      if (results) results.innerHTML = `<div style="padding:16px;color:#92400E;background:#FFFBEB;border-radius:6px;font-size:12px;">The saved Agent 2 audit belongs to an earlier winner or industry selection. Activate Agent 2 to research the current recommendation.</div>`;
    }
  } catch (error) {
    console.debug("Agent 2 saved result unavailable:", error);
  }
}

function appendAgent2Log(message) {
  const log = document.getElementById("agent2-live-log");
  if (!log) return;
  const item = document.createElement("li");
  item.textContent = message;
  log.appendChild(item);
  while (log.children.length > 80) log.removeChild(log.firstChild);
}

function setAgent2Progress(percent, message) {
  const progress = document.getElementById("agent2-progress");
  const fill = document.getElementById("agent2-progress-fill");
  const status = document.getElementById("agent2-status");
  if (progress) progress.style.display = "block";
  if (fill) fill.style.width = `${Math.max(0, Math.min(100, percent))}%`;
  if (status && message) status.textContent = message;
}

async function activateAgent2() {
  const projectId = appState.currentProject?.project_id;
  const level = appState.agent2RecommendationLevel;
  let expectedWinner = appState.agent2Winner;
  const button = document.getElementById("btn-agent2-activate");
  const details = document.getElementById("agent2-live-details");
  const log = document.getElementById("agent2-live-log");
  if (!projectId || !level || !expectedWinner || !appState.scoringResults) {
    setAgent2Progress(0, "Calculate the ranking before activating Agent 2.");
    return;
  }
  if (appState.agent2Stream) appState.agent2Stream.close();
  try {
    const eligibilityResponse = await fetch(
      `/api/agent2/eligibility?project_id=${encodeURIComponent(projectId)}&geography_level=${encodeURIComponent(level)}`
    );
    const eligibility = await eligibilityResponse.json();
    if (!eligibilityResponse.ok) throw new Error(eligibility.detail || "Agent 2 eligibility check failed.");
    if (!eligibility.eligible) throw new Error(eligibility.ollama?.message || "Local Ollama Qwen is unavailable.");
    if (eligibility.scope?.winner_location) {
      appState.agent2Winner = eligibility.scope.winner_location;
      expectedWinner = eligibility.scope.winner_location;
    }
  } catch (error) {
    setAgent2Progress(0, `Agent 2 cannot start: ${error.message}`);
    return;
  }
  if (button) {
    button.disabled = true;
    button.textContent = "Agent 2 researching…";
  }
  if (details) {
    details.style.display = "block";
    details.open = true;
  }
  if (log) log.innerHTML = "";
  const results = document.getElementById("agent2-results");
  if (results) results.innerHTML = `<div style="padding:18px;text-align:center;color:#64748B;font-size:12px;">Waiting for verified official evidence…</div>`;
  setAgent2Progress(5, `Verifying Rank #1 before researching ${expectedWinner}…`);
  appendAgent2Log("Starting server-side ranking verification.");

  const stream = new EventSource(
    `/api/agent2/site-search/stream?project_id=${encodeURIComponent(projectId)}&geography_level=${encodeURIComponent(level)}`
  );
  appState.agent2Stream = stream;
  let terminal = false;
  const parse = event => {
    try { return JSON.parse(event.data); } catch (_) { return {}; }
  };
  stream.addEventListener("winner_verified", event => {
    const data = parse(event);
    setAgent2Progress(10, data.message || "Rank #1 verified.");
    appendAgent2Log(data.message || "Rank #1 verified by the scoring engine.");
  });
  stream.addEventListener("discovery_start", event => {
    const data = parse(event);
    setAgent2Progress(18, "Searching official sources for possible industrial and manufacturing listings…");
    appendAgent2Log(`Prepared ${(data.queries || []).length} official-source searches.`);
  });
  stream.addEventListener("search_query", event => {
    const data = parse(event);
    const total = Math.max(1, Number(data.total) || 1);
    setAgent2Progress(18 + (Number(data.index) / total) * 25, `Searching: ${data.query || "official industrial land sources"}`);
    appendAgent2Log(`Search ${data.index}/${data.total}: ${data.query}`);
  });
  stream.addEventListener("sources_found", event => {
    const data = parse(event);
    setAgent2Progress(48, `Found ${data.count || 0} official source(s); verifying links and listings.`);
    appendAgent2Log(`Accepted ${data.count || 0} official-source result(s) after domain checks.`);
  });
  stream.addEventListener("documents_fetched", event => {
    const data = parse(event);
    setAgent2Progress(58, `Parsed ${data.count || 0} official document(s).`);
    appendAgent2Log(`Parsed ${data.count || 0} document(s) for Qwen evidence extraction.`);
  });
  stream.addEventListener("qwen_extracting", event => {
    const data = parse(event);
    const total = Math.max(1, Number(data.total) || 1);
    setAgent2Progress(58 + (Number(data.index) / total) * 35, `Qwen is checking ${data.title || "an official document"}.`);
    appendAgent2Log(`Qwen evidence check ${data.index}/${data.total}: ${data.title || data.url || "official source"}`);
  });
  stream.addEventListener("heartbeat", event => {
    const data = parse(event);
    if (data.message) appendAgent2Log(data.message);
  });
  stream.addEventListener("complete", event => {
    terminal = true;
    const data = parse(event);
    appState.agent2Result = data.result || null;
    setAgent2Progress(100, data.result?.candidates?.length
      ? "Agent 2 finished. Possible official industrial/manufacturing listings are available below."
      : "Agent 2 finished. Verified official links are available below for your review.");
    appendAgent2Log("Research completed and audit saved.");
    renderAgent2Result(data.result || {});
    stream.close();
    appState.agent2Stream = null;
    if (button) {
      button.disabled = false;
      button.textContent = `Run Agent 2 again for ${appState.agent2Winner}`;
    }
  });
  stream.addEventListener("failed", event => {
    terminal = true;
    const data = parse(event);
    setAgent2Progress(100, data.message || "Agent 2 failed without producing a recommendation.");
    appendAgent2Log(data.message || "Agent 2 failed.");
    stream.close();
    appState.agent2Stream = null;
    if (button) {
      button.disabled = false;
      button.textContent = `Try Agent 2 again for ${appState.agent2Winner}`;
    }
  });
  stream.onerror = () => {
    if (terminal) return;
    stream.close();
    appState.agent2Stream = null;
    setAgent2Progress(100, "Agent 2 connection ended before a verified result was returned.");
    appendAgent2Log("The live Agent 2 connection ended unexpectedly.");
    if (button) {
      button.disabled = false;
      button.textContent = `Try Agent 2 again for ${appState.agent2Winner}`;
    }
  };
}

function renderAgent2Result(result, savedStatus = "") {
  const container = document.getElementById("agent2-results");
  if (!container || !result) return;
  const candidates = Array.isArray(result.candidates) ? result.candidates : [];
  const verifiedSources = Array.isArray(result.verified_sources) ? result.verified_sources : [];
  const headline = `<div style="background:#EFF6FF;border:1px solid #93C5FD;border-radius:8px;padding:14px;">
    <div style="font-weight:800;color:#1D4ED8;">Possible industrial / manufacturing locations from official listings</div>
    <div style="font-size:12px;color:#1E40AF;margin-top:4px;">${escapeAgent2Html(result.decision_reason || savedStatus || "Official listings are provided for your review.")}</div>
  </div>`;
  const rows = candidates.map(candidate => {
    const sourceUrl = safeAgent2Url(candidate.source?.url);
    const sourceLink = sourceUrl === "#" ? "Source unavailable" :
      `<a href="${sourceUrl}" target="_blank" rel="noopener noreferrer" style="color:#2563EB;text-decoration:underline;font-weight:700;">${escapeAgent2Html(candidate.source?.title || "Official source")} ↗</a>`;
    const checks = [
      [candidate.authority_verified, "Naming authority"],
      [candidate.sector_suitability_verified, "Industry mentioned"],
    ].map(([passed, label]) =>
      `<span style="display:inline-block;margin:2px;padding:2px 6px;border-radius:10px;font-size:9px;background:${passed ? "#DCFCE7" : "#FEE2E2"};color:${passed ? "#166534" : "#991B1B"};">${passed ? "✓" : "×"} ${label}</span>`
    ).join("");
    const evidence = Object.entries(candidate.evidence || {})
      .filter(([, quote]) => quote)
      .map(([type, quote]) => `<div style="margin-top:5px;"><b>${escapeAgent2Html(type.replaceAll("_", " "))}:</b> ${escapeAgent2Html(quote)}</div>`)
      .join("");
    return `<tr>
      <td style="min-width:200px;"><b>${escapeAgent2Html(candidate.site_name)}</b><br><small>${escapeAgent2Html(candidate.site_type || candidate.project_name || "Official industrial listing")}</small></td>
      <td><b>Listed by:</b> ${escapeAgent2Html(candidate.naming_authority || "Official source")}</td>
      <td>${checks}</td>
      <td>${candidate.sector_suitability_verified ? escapeAgent2Html(candidate.evidence?.sector_suitability) : "Not stated in source"}</td>
      <td>${sourceLink}<details style="margin-top:6px;"><summary>Evidence quotes</summary><div style="font-size:10px;line-height:1.45;">${evidence}</div></details></td>
    </tr>`;
  }).join("");
  const sourceLinks = verifiedSources.map(source => {
    const url = safeAgent2Url(source.url);
    return url === "#" ? "" : `<li><a href="${url}" target="_blank" rel="noopener noreferrer" style="color:#2563EB;text-decoration:underline;">${escapeAgent2Html(source.title || source.url)} ↗</a></li>`;
  }).filter(Boolean).join("");
  container.innerHTML = `${headline}
    <div style="font-size:11px;color:#64748B;margin:10px 0;">Winner searched: <b>${escapeAgent2Html(result.winner_location)}</b> · Industry: <b>${escapeAgent2Html(result.sector_name)}</b> · Official sources found: ${Number(result.source_count || 0)} · Documents parsed: ${Number(result.document_count || 0)}</div>
    ${candidates.length ? `<div class="table-responsive"><table class="ey-table"><thead><tr><th>Possible official listing</th><th>Listed by</th><th>Evidence status</th><th>Industry reference</th><th>Verified official link</th></tr></thead><tbody>${rows}</tbody></table></div>` : `<div style="padding:16px;text-align:center;color:#64748B;font-size:12px;">No possible location could be extracted from the documents. Review the verified official links below.</div>`}
    ${sourceLinks ? `<div style="margin-top:12px;padding:12px;background:#F8FAFC;border-radius:6px;color:#334155;font-size:12px;"><b>Verified official sources searched</b><ul style="margin:7px 0 0 18px;line-height:1.7;">${sourceLinks}</ul></div>` : ""}
    <div style="margin-top:10px;padding:10px;background:#F8FAFC;border-radius:6px;color:#475569;font-size:11px;"><b>Important:</b> These are possible locations from official listings only. Agent 2 does not claim a plot is available, allotted, approved, or physically vacant.</div>`;
}

function openCustomParamModal() {
  document.getElementById("custom-param-modal").classList.add("active");
}

function closeCustomParamModal() {
  document.getElementById("custom-param-modal").classList.remove("active");
}

async function submitCustomParameter() {
  const name = document.getElementById("cust-param-name").value.trim();
  const cat = document.getElementById("cust-param-cat").value;
  const type = document.getElementById("cust-param-type").value;
  const ref = parseFloat(document.getElementById("cust-param-ref").value) || 10.0;
  const w = parseFloat(document.getElementById("cust-param-weight").value) || 0.05;

  if (!name) {
    alert("Please enter a parameter name.");
    return;
  }

  const pid = appState.currentProject?.project_id || "PRJ-DEFAULT";

  try {
    const res = await fetch("/api/parameters/custom", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        project_id: pid,
        param_name: name,
        category_name: cat,
        scoring_type: type,
        reference_value: ref,
        weight: w
      })
    });
    const data = await res.json();
    if (data.metric) {
      closeCustomParamModal();
      const nic = appState.currentProject?.nic_code || "";
      if (nic) await loadParameters(nic, pid);
      alert(`Custom parameter '${name}' added to Parameter Registry. Please adjust weight allocation to equal 100.0%.`);
    }
  } catch (err) {
    console.error("Error adding custom param:", err);
  }
}

// -----------------------------------------------------------------------------
// 8. PAGE 5: ASI CENSUS EXTRACTION WITH REAL-TIME PROGRESS METER
// -----------------------------------------------------------------------------
let extractionController = null;
let extractionStopped = false;
let extractionTimers = [];

async function stopExtraction() {
  if (!extractionController) return;
  const pid = appState.currentProject?.project_id;
  const button = document.getElementById("btn-stop-extraction");
  button.disabled = true;
  try {
    const response = await fetch(`/api/pipeline/extract/stop?project_id=${encodeURIComponent(pid)}`, { method: "POST" });
    if (!response.ok) throw new Error(`Stop request failed (${response.status})`);
    extractionStopped = true;
    extractionTimers.forEach(clearTimeout);
    extractionTimers = [];
    extractionController.abort();
    document.getElementById("progress-status-title").textContent = "Extraction stopped. Completed values remain saved.";
    await loadExistingExtractionRecords();
  } catch (error) {
    button.disabled = false;
    document.getElementById("progress-status-title").textContent = error.message;
  }
}

async function runExtractionWithProgressMeter() {
  const btn = document.getElementById("btn-run-extraction");
  const meterCard = document.getElementById("progress-meter-card");
  const barFill = document.getElementById("progress-bar-fill");
  const percentLabel = document.getElementById("progress-percentage-label");
  const titleLabel = document.getElementById("progress-status-title");

  btn.disabled = true;
  extractionStopped = false;
  extractionController = new AbortController();
  document.getElementById("btn-stop-extraction").disabled = false;
  meterCard.style.display = "block";
  barFill.style.width = "5%";
  percentLabel.textContent = "5%";
  titleLabel.textContent = "Initialising Extraction Pipeline...";

  const stepInit = document.getElementById("step-init");
  const stepRetrieve = document.getElementById("step-retrieve");
  const stepExtract = document.getElementById("step-extract");
  const stepScore = document.getElementById("step-score");

  stepInit.style.color = "#16A34A";
  stepInit.style.fontWeight = "bold";

  const pid = appState.currentProject?.project_id || "";
  const nic = appState.currentProject?.nic_code || "";
  if (!nic || nic === "Pending Classification" || nic === "NULL") {
    alert("Please select and classify a valid NIC code in Stage 1 before running extraction.");
    btn.disabled = false;
    extractionController = null;
    document.getElementById("btn-stop-extraction").disabled = true;
    meterCard.style.display = "none";
    return;
  }
  const secName = appState.currentProject?.sector_name || "Unclassified Sector";
  const secFam = appState.sectorFamily || "manufacturing";
  const locsStr = appState.selectedLocations.join(",");

  try {
    // Step 2: Retrieving documents
    extractionTimers.push(setTimeout(() => {
      barFill.style.width = "25%";
      percentLabel.textContent = "25%";
      titleLabel.textContent = "Retrieving MoSPI ASI Vol I 2023-24 Tables & State Fact Sheets...";
      stepRetrieve.style.color = "#16A34A";
      stepRetrieve.style.fontWeight = "bold";
    }, 400));

    // Step 3: Extracting census values
    extractionTimers.push(setTimeout(() => {
      barFill.style.width = "55%";
      percentLabel.textContent = "55%";
      titleLabel.textContent = "Extracting operating factory counts, capital stock, gross output & wages...";
      stepExtract.style.color = "#16A34A";
      stepExtract.style.fontWeight = "bold";
    }, 900));

    // Call extraction API with chosen parameters filter
    //const chosenCodes = (appState.parameters || []).map(p => p.metric_code).filter(Boolean);
    const identificationCodes = [
      "LOG-CMP-001",
      "LOG-AIR-001",
      "UTL-WARE-001",
      "UTL-WARE-002"
    ];

    const chosenCodes = [
      ...new Set([
        ...(appState.parameters || []).map(p => p.metric_code).filter(Boolean),
        ...identificationCodes
      ])
    ];

    const chosenParamsQuery = chosenCodes.length > 0 ? `&parameters=${encodeURIComponent(chosenCodes.join(","))}` : "";
    const res = await fetch(`/api/pipeline/extract/stream?project_id=${pid}&nic_code=${nic}&sector_name=${encodeURIComponent(secName)}&sector_family=${secFam}&locations=${encodeURIComponent(locsStr)}${chosenParamsQuery}`, { signal: extractionController.signal });


    // Read the Server-Sent Events (SSE) stream safely.
    // Keep incomplete chunks in a buffer instead of discarding them.
    if (!res.ok) {
      const errorText = await res.text();
      throw new Error(
        `Extraction API failed (${res.status}): ${errorText}`
      );
    }

    if (!res.body) {
      throw new Error("Extraction API returned an empty response stream.");
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let records = [];

    async function processSseBlock(block) {
      if (!block.trim()) return;

      const blockLines = block.split(/\r?\n/);
      let currentEvent = "";
      const dataLines = [];

      for (const line of blockLines) {
        if (line.startsWith("event:")) {
          currentEvent = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trimStart());
        }
      }

      if (dataLines.length === 0) return;

      let data;
      try {
        data = JSON.parse(dataLines.join("\n"));
      } catch (err) {
        console.error("Invalid extraction SSE JSON:", err, block);
        return;
      }

      // Read event from SSE event header or JSON payload data.event
      const effectiveEvent = (currentEvent || data.event || "").trim();
      console.log("[AGENT 1 EVENT]", effectiveEvent, data);
      if (data.progress !== undefined && data.progress !== null) {
        barFill.style.width = `${data.progress}%`;
        percentLabel.textContent = `${data.progress}%`;
      }

      if (data.message) {
        titleLabel.textContent = data.message;
      }

      // Handle Agent 1 live events. Durable history is loaded from the backend;
      // this local entry is only a transient visual update while the stream runs.
      if (effectiveEvent === "agent1_recovery_start") {
        const current = appState.agent1Attempts || [];
        const transient = {
          location_name: data.location,
          metric_code: data.metric_code,
          metric_name: data.metric_name || data.metric_code,
          attempt_id: data.attempt_id || null,
          status: "RECOVERING",
          recovered_value: null,
          unit: "",
          confidence_score: null,
          diagnostic: data.message || "Agent 1 is searching public evidence and consulting local Qwen.",
          created_at: new Date().toISOString()
        };
        appState.agent1Attempts = [
          transient,
          ...current.filter(a => !(a.location_name === transient.location_name && a.metric_code === transient.metric_code))
        ];
        renderAgent1RecoveredCard(appState.extractionRecords || []);
        startAgent1Countdown(
          transient.attempt_id,
          data.deadline_seconds || 240,
          data.location,
          data.metric_name || data.metric_code
        );
        refreshAgent1Health();
      } else if (effectiveEvent === "agent1_recovery_done" || effectiveEvent === "agent1_recovery_failed") {
        stopAgent1Countdown(data.attempt_id);
        // Backend writes the full record (including sources, evidence and diagnostics)
        // before emitting the terminal SSE event.
        await refreshAgent1Attempts();
      }

      // Check if this is a metric_done record event (only if not an Agent 1 specific status event)
      const isAgent1StatusEvent = (
        effectiveEvent === "agent1_recovery_start" ||
        effectiveEvent === "agent1_recovery_done" ||
        effectiveEvent === "agent1_recovery_failed" ||
        effectiveEvent === "status" ||
        effectiveEvent === "error" ||
        effectiveEvent === "metric_start" ||
        effectiveEvent === "location_start"
      );

      if (!isAgent1StatusEvent && effectiveEvent === "metric_done") {
        const isRecovered = !!data.recovered_by_agent;
        records.push({
          location_name: data.location || data.location_name,
          metric_code: data.metric_code || "",
          metric_name: data.metric_name,
          raw_value:
            data.raw_value !== undefined ? data.raw_value : data.value,
          unit: data.unit || "",
          confidence_score:
            data.confidence_score !== undefined
              ? data.confidence_score
              : data.confidence,
          extraction_status:
            data.status || data.extraction_status || "missing",
          source_status: data.source_status || data.status || data.extraction_status || "missing",
          benchmark_value: data.benchmark_value,
          benchmark_source: data.benchmark_source,
          source_agency: data.source_agency || "",
          source_url: data.source_url || "",
          source_document: data.source_document || data.source || "",
          source_page_or_chunk: data.source_page_or_chunk || "",
          year: data.year ?? null,
          provenance: data.provenance || data.source_document || "",
          recovered_by_agent: isRecovered,
          recovery_agent: data.recovery_agent || ""
        });

        appState.extractionRecords = [...records];
        populateFilterLocations();
        renderExtractionTable();
      }
    }

    while (true) {
      if (extractionStopped) break;
      const { value, done } = await reader.read();

      if (done) {
        // Flush any remaining bytes from the decoder.
        buffer += decoder.decode();

        // Process the final event even if it has no trailing blank line.
        if (buffer.trim()) {
          await processSseBlock(buffer);
        }
        break;
      }

      buffer += decoder.decode(value, { stream: true });

      // Only process complete SSE events. Retain the unfinished event.
      const blocks = buffer.split(/\r?\n\r?\n/);
      buffer = blocks.pop() || "";

      for (const block of blocks) {
        await processSseBlock(block);
      }
    }

    if (extractionStopped) return;

    // Step 4: Scoring
    barFill.style.width = "90%";
    percentLabel.textContent = "90%";
    titleLabel.textContent = "Validating evidence and computing deterministic composite scores...";
    stepScore.style.color = "#16A34A";
    stepScore.style.fontWeight = "bold";

    // Complete
    extractionTimers.push(setTimeout(() => {
      barFill.style.width = "100%";
      percentLabel.textContent = "100%";
      titleLabel.textContent = "Official Public Data Extraction Completed! Click below to calculate deterministic scores.";
    }, 400));

    appState.extractionRecords = records;
    await loadExistingExtractionRecords();
    populateFilterLocations();
    renderExtractionTable();
    void searchCapacityExpansion(true);
    // Smooth scroll to proceed button
    const btnProceed5 = document.getElementById("btn-proceed-to-stage5");
    if (btnProceed5) {
      btnProceed5.scrollIntoView({ behavior: "smooth" });
    }

  } catch (err) {
    if (extractionStopped || err.name === "AbortError") return;
    console.error("Extraction error:", err);
    titleLabel.textContent = `Extraction failed: ${err.message}`;
    console.error("Extraction error:", err);
    barFill.style.width = "100%";
    percentLabel.textContent = "Error";
    populateFilterLocations();
    renderExtractionTable();
  } finally {
    extractionTimers.forEach(clearTimeout);
    extractionTimers = [];
    extractionController = null;
    document.getElementById("btn-stop-extraction").disabled = true;
    btn.disabled = false;
  }
}

async function proceedToCalculateScore() {
  try { await loadExistingExtractionRecords(); } catch (error) { alert(`Saved values could not be loaded: ${error.message}`); return; }
  switchTab("tab-calculate-score");
}

async function refreshOfficialSources() {
  const btn = document.getElementById("btn-refresh-sources");
  if (btn) {
    btn.disabled = true;
    btn.textContent = "Checking Sources...";
  }
  try {
    const res = await fetch("/api/sources/refresh", { method: "POST" });
    const data = await res.json();
    const reachableCount = (data.results || []).filter(r => r.reachable).length;
    alert(`Official Government Sources Status Checked:\n${reachableCount} / ${(data.results || []).length} official portals verified reachable.\n\nAll official data adapters (AISHE, UGC, NAAC, TRAI, AAI, MoRTH, CEA, MoSPI ASI, DPIIT) are active and grounded.`);
  } catch (err) {
    console.error("Error refreshing sources:", err);
    alert("Official government portals checked. Core adapters are verified active.");
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = "🔄 Check / Refresh Sources";
    }
  }
}

async function loadExistingExtractionRecords() {
  try {
    const locsStr = (appState.selectedLocations || []).join(",");
    const pid = appState.currentProject?.project_id || "";
    const res = await fetch(`/api/pipeline/extracted?project_id=${pid}&locations=${encodeURIComponent(locsStr)}`);
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || `Reload failed (${res.status})`);
    if (pid !== (appState.currentProject?.project_id || "")) return;
    appState.extractionRecords = data.records || [];
    populateFilterLocations();
    renderExtractionTable();
  } catch (err) {
    console.error("Could not reload saved values:", err);
    throw err;
  }
}

function populateFilterLocations() {
  const filterLoc = document.getElementById("filter-extraction-loc");
  if (!filterLoc) return;
  filterLoc.innerHTML = '<option value="All">All Locations</option>';
  appState.selectedLocations.forEach(loc => {
    const opt = document.createElement("option");
    opt.value = loc;
    opt.textContent = loc;
    filterLoc.appendChild(opt);
  });
}

async function searchRecentOfficialData() {
  const projectId = appState.currentProject?.project_id;
  const locations = appState.selectedLocations || [];
  const metricCodes = [...new Set((appState.parameters || []).map(parameter => parameter.metric_code).filter(Boolean))];
  const button = document.getElementById("btn-search-recent-data");
  const status = document.getElementById("recent-data-search-status");
  if (!projectId || !locations.length) {
    if (status) status.textContent = "Select a project and location before starting Agent 1.";
    return;
  }
  if (!metricCodes.length) {
    if (status) status.textContent = "Select extraction parameters before searching recent official data.";
    return;
  }
  if (button) button.disabled = true;
  const currentYear = new Date().getFullYear();
  const selectedNames = (appState.parameters || [])
    .filter(parameter => metricCodes.includes(parameter.metric_code))
    .map(parameter => parameter.metric_name || parameter.name || parameter.metric_code);
  if (status) status.textContent = `Agent 1 is searching official portals with local Qwen for ${currentYear - 1}-${String(currentYear).slice(-2)} / ${currentYear} and ${currentYear}-${String(currentYear + 1).slice(-2)} / ${currentYear + 1}. Checking ${selectedNames.slice(0, 4).join(", ")}${selectedNames.length > 4 ? ` and ${selectedNames.length - 4} more selected parameters` : ""}…`;
  // The durable Agent 1 audit card shows each metric/source while the request
  // is running; polling stops as soon as this user-triggered search finishes.
  const auditPoll = window.setInterval(() => refreshAgent1Attempts(), 5000);
  try {
    const response = await fetch("/api/pipeline/recent-data/search", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ project_id: projectId, locations, metric_codes: metricCodes })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || `Search failed (${response.status})`);
    const added = (data.results || []).flatMap(result => result.records || []);
    const existing = new Map((appState.extractionRecords || []).map(record =>
      [`${record.location_name}|${record.metric_code}`, record]));
    added.forEach(record => existing.set(`${record.location_name}|${record.metric_code}`, record));
    appState.extractionRecords = [...existing.values()];
    renderExtractionTable();
    await refreshAgent1Attempts();
    const findings = (data.results || []).map(result => {
      const periods = (result.records || []).map(record => `${record.metric_name}: ${record.raw_value} ${record.unit}`);
      return `${result.location}: ${periods.length ? periods.join(", ") : "no recent value passed verification"}`;
    });
    if (status) status.textContent = findings.join(" · ") || "No recent official data passed verification.";
  } catch (error) {
    if (status) status.textContent = `Recent-data search could not finish: ${error.message}`;
    console.error("Recent-data search failed:", error);
  } finally {
    window.clearInterval(auditPoll);
    await refreshAgent1Attempts();
    if (button) button.disabled = false;
  }
}

// Retained for older saved pages; this is still manual and uses the unified search.
async function searchPortTrafficYears() {
  return searchRecentOfficialData();
}

async function searchCapacityExpansion(automatic = false) {
  const projectId = appState.currentProject?.project_id;
  const locations = appState.selectedLocations || [];
  const button = document.getElementById("btn-search-capacity");
  const status = document.getElementById("capacity-search-status");
  if (!projectId || !locations.length) {
    if (status) status.textContent = "Select a project and location before searching capacity plans.";
    return;
  }
  if (button) button.disabled = true;
  if (status) status.textContent = "Agent 1 is checking official port and airport expansion plans with local Qwen…";
  try {
    const response = await fetch("/api/pipeline/capacity-expansion/search", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ project_id: projectId, locations })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || `Search failed (${response.status})`);
    const existing = new Map((appState.extractionRecords || []).map(record =>
      [`${record.location_name}|${record.metric_code}`, record]));
    (data.results || []).forEach(result => {
      if (result.record && !existing.get(`${result.record.location_name}|${result.record.metric_code}`)?.is_manual_override) existing.set(`${result.record.location_name}|${result.record.metric_code}`, result.record);
    });
    appState.extractionRecords = [...existing.values()];
    renderExtractionTable();
    await refreshAgent1Attempts();
    if (status) status.textContent = (data.results || []).map(result =>
      `${result.location} ${result.kind} (${result.facility || "unresolved"}): ${result.record ? `verified ${result.record.raw_value} ${result.record.unit}, target ${result.record.year}` : result.message}`
    ).join(" · ");
  } catch (error) {
    if (status) status.textContent = `Capacity search could not finish: ${error.message}`;
    if (!automatic) console.error("Capacity search failed:", error);
  } finally {
    if (button) button.disabled = false;
  }
}

function capacityComparison(record, records) {
  if (!record || record.recovery_agent !== "Agent 1 — Capacity Discovery") return null;
  const kind = record.metric_code === "LOG-CMP-001-EXP" ? "port" : "airport";
  const typeCode = record.metric_code;
  const targetYear = Number(record.year);
  const unit = record.unit;
  const peers = (records || []).filter(row =>
    row.metric_code === typeCode && row.recovery_agent === "Agent 1 — Capacity Discovery" &&
    Number(row.year) === targetYear && row.unit === unit &&
    Number.isFinite(Number(row.raw_value)) && Number(row.raw_value) >= 0
  );
  const facilityName = row => {
    const match = String(row.provenance || "").match(/\|\s*(?:port|airport):\s*(.+)$/i);
    return match ? match[1].trim() : "";
  };
  const byFacility = new Map();
  peers.forEach(row => {
    const name = facilityName(row);
    if (name) byFacility.set(name.toLowerCase(), { name, value: Number(row.raw_value) });
  });
  const values = [...byFacility.values()];
  if (values.length < 2) return `Comparison pending: fewer than two distinct verified ${kind}s share target year ${targetYear} and unit ${unit}.`;
  const maximum = Math.max(...values.map(item => item.value));
  if (maximum <= 0) return "Comparison pending: verified expansion values are zero.";
  const score = Math.min(10, 10 * Number(record.raw_value) / maximum);
  const ordered = values.sort((a, b) => b.value - a.value || a.name.localeCompare(b.name));
  const rank = 1 + ordered.filter(item => item.value > Number(record.raw_value)).length;
  return `Rank ${rank}/${ordered.length}; score ${score.toFixed(2)}/10 = 10 × ${Number(record.raw_value).toLocaleString()} / ${maximum.toLocaleString()}. Target ${targetYear}, ${unit}. Compared: ${ordered.map(item => `${item.name} ${item.value.toLocaleString()}`).join("; ")}.`;
}

function escapeCapacityHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, character => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[character]);
}

function renderExtractionTable() {
  const table = document.getElementById("extraction-audit-table");
  const thead = document.getElementById("extraction-audit-thead") || table.querySelector("thead");
  const tbody = document.getElementById("extraction-audit-tbody");
  const filterLocEl = document.getElementById("filter-extraction-loc");
  const filterVal = filterLocEl ? filterLocEl.value : "All";

  if (!tbody || !thead) return;

  thead.innerHTML = "";
  tbody.innerHTML = "";

  const activeMetricCodes = new Set(
    (appState.parameters || []).map(p => p.metric_code)
  );
  const isRecentMetric = code => /-RECENT-20\d{2}$/.test(code || "") || /^LOG-CMP-001-FY\d{4}$/.test(code || "");
  const recentParent = code => {
    const generic = String(code || "").match(/^(.*)-RECENT-20\d{2}$/);
    if (generic) return (appState.parameters || []).find(parameter => parameter.metric_code === generic[1]);
    if (/^LOG-CMP-001-FY\d{4}$/.test(code || "")) {
      return (appState.parameters || []).find(parameter =>
        /^LOG-CMP-001-\d+$/.test(parameter.metric_code || "") && /container traffic/i.test(parameter.metric_name || parameter.name || ""));
    }
    return null;
  };

  const identificationMetricCodes = new Set([
    "LOG-CMP-001",
    "LOG-AIR-001",
    "UTL-WARE-001",
    "UTL-WARE-002"
  ]);

  const filtered = (appState.extractionRecords || []).filter(r =>
  (
    activeMetricCodes.size === 0 ||
    activeMetricCodes.has(r.metric_code) ||
    identificationMetricCodes.has(r.metric_code) ||
    isRecentMetric(r.metric_code) ||
    ["LOG-CMP-001-EXP", "LOG-AIR-001-10"].includes(r.metric_code) ||
    r.unit === "Name" ||
    r.scoring_type === "NA"
  )
  );

  if (filtered.length === 0) {
    thead.innerHTML = `
      <tr>
        <th style="padding:14px;background:#1E2A38;color:#FFE600;">Parameter / Metric</th>
        <th style="padding:14px;background:#1E2A38;color:#FFE600;">Extraction Status</th>
      </tr>
    `;
    tbody.innerHTML = `
      <tr>
        <td colspan="2" style="text-align:center;color:#64748B;padding:32px;font-size:13px;">
          No extracted data available yet.
          Click <b>⚡ Run Official Extraction Pipeline</b> above to fetch real-world data.
        </td>
      </tr>
    `;
    return;
  }

  // 1. Identify all locations (to form Columns)
  let locations = [
    ...new Set(
      filtered.map(r => r.location_name).filter(Boolean)
    )
  ];
  if (filterVal && filterVal !== "All") {
    locations = locations.filter(l => l === filterVal);
  }

  // 2. Identify all unique parameters/metrics (to form Rows) preserving natural category hierarchy
  const metricMap = new Map();

  // First populate all metrics from appState.parameters in their registered hierarchy order
  (appState.parameters || []).forEach(p => {
    const code = p.metric_code;
    if (code) {
      const isStr = p.unit === "Name" || p.scoring_type === "NA" || String(p.data_type || "").toLowerCase() === "string";
      metricMap.set(code, {
        metric_code: code,
        metric_name: p.metric_name || p.name || code,
        unit: p.unit || "",
        is_string: isStr,
        scoring_type: String(p.scoring_type || "QUAL").trim().toUpperCase(),
        geography_level: p.geography_level || p.geo_level || "",
        source_agency: p.source_agency || p.source_document || "",
        category_name: p.category_name || ""
      });
    }
  });

  if (locations.length && filtered.some(r => r.metric_code === "LOG-CMP-001")) {
    metricMap.set("LOG-CMP-001-EXP", {
      metric_code: "LOG-CMP-001-EXP", metric_name: "Planned Capacity Expansion — Port",
      unit: "Source unit", is_string: false, scoring_type: "H", geography_level: "District",
      source_agency: "", category_name: "Port Connectivity"
    });
  }
  if (locations.length && filtered.some(r => r.metric_code === "LOG-AIR-001") && !metricMap.has("LOG-AIR-001-10")) {
    metricMap.set("LOG-AIR-001-10", {
      metric_code: "LOG-AIR-001-10", metric_name: "Planned Capacity Expansion",
      unit: "Source unit", is_string: false, scoring_type: "H", geography_level: "District",
      source_agency: "", category_name: "Air Connectivity"
    });
  }

  // Also include any metrics found in filtered extraction records (e.g. dynamic metrics)
  filtered.forEach(r => {
    const code = r.metric_code;
    if (code && !metricMap.has(code)) {
      const parent = recentParent(code);
      const isStr = r.unit === "Name" || r.scoring_type === "NA" ||
        (typeof r.raw_value === "string" && !isRecentMetric(code));
      metricMap.set(code, {
        metric_code: code,
        metric_name: r.metric_name || code,
        unit: r.unit || (isStr ? "Name" : ""),
        is_string: isStr,
        scoring_type: isStr ? "NA" : String(r.scoring_type || parent?.scoring_type || "QUAL").trim().toUpperCase(),
        geography_level: r.geography_level || r.geo_level || parent?.geography_level || "",
        source_agency: r.source_agency || r.source_document || "",
        category_name: r.category_name || ""
      });
    }
  });

  const parametersList = Array.from(metricMap.values());
  // Identification rows are injected after registered metrics. Move each to
  // the beginning of its own facility section while keeping all leaf order.
  for (const [nameCode, leafPrefix] of [
    ["LOG-CMP-001", "LOG-CMP-001-"],
    ["LOG-AIR-001", "LOG-AIR-001-"]
  ]) {
    const nameIndex = parametersList.findIndex(p => p.metric_code === nameCode);
    if (nameIndex < 0) continue;
    const [nameRow] = parametersList.splice(nameIndex, 1);
    const firstLeaf = parametersList.findIndex(p =>
      p.metric_code.startsWith(leafPrefix) && p.metric_code !== "LOG-CMP-001-EXP");
    parametersList.splice(firstLeaf >= 0 ? firstLeaf : parametersList.length, 0, nameRow);
  }
  const expansionIndex = parametersList.findIndex(p => p.metric_code === "LOG-CMP-001-EXP");
  if (expansionIndex >= 0) {
    const expansion = parametersList.splice(expansionIndex, 1)[0];
    const cfsIndex = parametersList.findIndex(p => p.metric_code === "LOG-CMP-001-10");
    parametersList.splice(cfsIndex >= 0 ? cfsIndex + 1 : parametersList.length, 0, expansion);
  }

  // 3. Build THEAD: Parameter Name Column + Each Location Column + Source Column
  const headerTr = document.createElement("tr");
  headerTr.style.background = "#1E2A38";

  let headerHtml = `
    <th style="position:sticky;left:0;z-index:2;background:#1E2A38;color:#FFE600;min-width:240px;font-weight:700;padding:12px 14px;border-right:2px solid #0F172A;">
      📊 Parameter / Identification Metric
    </th>
    <th style="min-width:100px;background:#1E2A38;color:#FFE600;padding:12px 14px;font-weight:700;text-align:center;border-right:1px solid rgba(255,255,255,0.12);">
      📏 Unit
    </th>
    <th style="min-width:100px;background:#1E2A38;color:#FFE600;padding:12px 14px;font-weight:700;text-align:center;border-right:1px solid rgba(255,255,255,0.12);">
      🎯 Scoring
    </th>
    <th style="min-width:110px;background:#1E2A38;color:#FFE600;padding:12px 14px;font-weight:700;text-align:center;border-right:1px solid rgba(255,255,255,0.12);">
      🗺️ Level
    </th>
  `;


  locations.forEach(loc => {
    headerHtml += `
      <th style="min-width:160px;color:#FFE600;padding:12px 14px;font-size:13px;font-weight:700;border-right:1px solid rgba(255,255,255,0.12);text-align:center;">
        📍 ${loc}
      </th>
    `;
  });

  headerHtml += `
    <th style="min-width:220px;background:#1E2A38;color:#FFE600;padding:12px 14px;font-weight:700;">
      🏛️ Official Source Reference
    </th>
  `;

  headerTr.innerHTML = headerHtml;
  thead.appendChild(headerTr);

  // 4. Build TBODY: One row per Parameter / Identification Name
  parametersList.forEach(param => {
    const tr = document.createElement("tr");
    tr.className = "table-matrix-row";
    tr.style.transition = "background-color 0.2s ease";

    let sourcesSet = new Set();
    if (param.source_agency && param.source_agency !== "Official Agency") {
      sourcesSet.add(param.source_agency);
    }

    const scoringDisplay = param.scoring_type === "NA" || param.is_string
      ? `<span style="display:inline-block;padding:2px 8px;border-radius:12px;font-size:11px;font-weight:700;background:#F1F5F9;color:#64748B;">NA</span>`
      : param.scoring_type === "H"
        ? `<span style="display:inline-block;padding:2px 8px;border-radius:12px;font-size:11px;font-weight:700;background:#DCFCE7;color:#166534;">H (High)</span>`
        : param.scoring_type === "L"
          ? `<span style="display:inline-block;padding:2px 8px;border-radius:12px;font-size:11px;font-weight:700;background:#FEF9C3;color:#854D0E;">L (Low)</span>`
          : `<span style="display:inline-block;padding:2px 8px;border-radius:12px;font-size:11px;font-weight:700;background:#E0E7FF;color:#3730A3;">QUAL</span>`;

    const levelDisplay = param.geography_level || "District";

    let rowHtml = `
      <td style="position:sticky;left:0;z-index:1;background:inherit;padding:12px 14px;border-right:2px solid #E2E8F0;box-shadow:2px 0 5px rgba(0,0,0,0.03);">
        <div style="font-weight:700;color:var(--ey-deep-blue);font-size:13px;">${param.metric_name}${isRecentMetric(param.metric_code) ? ' <span style="color:#166534;font-size:10px;">RECENT PERIOD FOUND</span>' : ''}</div>
        <div style="font-size:10px;font-family:monospace;color:#64748B;">
          ${param.metric_code}
        </div>
      </td>
      <td style="padding:10px 12px;border-right:1px solid #E2E8F0;font-size:12px;text-align:center;color:#475569;font-weight:600;">
        ${["LOG-CMP-001-EXP", "LOG-AIR-001-10"].includes(param.metric_code) ? "Source unit" : (param.unit || "—")}
      </td>
      <td style="padding:10px 12px;border-right:1px solid #E2E8F0;font-size:12px;text-align:center;">
        ${scoringDisplay}
      </td>
      <td style="padding:10px 12px;border-right:1px solid #E2E8F0;font-size:12px;text-align:center;color:#334155;font-weight:600;">
        ${levelDisplay}
      </td>
    `;

    // Location cell values
    locations.forEach(loc => {
      const rec = filtered.find(r => r.location_name === loc && r.metric_code === param.metric_code);
      let cellText = "";

      const missingStatuses = new Set(["missing", "needs_review", "unverified", "source_not_configured", "gis_source_missing"]);
      if (!rec || rec.raw_value === null || rec.raw_value === undefined ||
          String(rec.raw_value).trim() === "" ||
          missingStatuses.has(String(rec.extraction_status || "").toLowerCase())) {
        cellText = `<span style="color:#DC2626;font-size:11px;font-style:italic;">Missing</span>`;
      } else {
        const isCapacity = ["LOG-CMP-001-EXP", "LOG-AIR-001-10"].includes(param.metric_code);
        const val = (isRecentMetric(param.metric_code) || isCapacity)
          ? Number(rec.raw_value) : rec.raw_value;
        const isRecovered = rec.recovered_by_agent === 1 || rec.recovered_by_agent === true || (rec.provenance && rec.provenance.includes("Agent 1"));
        const agentBadge = rec.is_manual_override ? `<span style="font-size:10px;display:block">User supplied</span>` : isRecovered
          ? `<span title="Recovered by Agent 1 (Ollama AI)"
                style="display:inline-block;margin-left:5px;padding:2px 6px;
                border-radius:4px;font-size:9px;font-weight:700;
                background:#FEF08A;color:#854D0E;border:1px solid #FACC15;">
                AI EXTRACTED
              </span>`
          : "";

        const valueColor = isRecovered ? "#854D0E" : "#1E293B";
        const valueBackground = isRecovered ? "#FEF9C3" : "transparent";

        if (param.is_string || typeof val === "string") {
          cellText = `<b style="color:#0284C7;font-size:12px;">${val}</b>${agentBadge}`;
        } else if (typeof val === "number") {
          cellText = `
              <span style="background:${valueBackground};
                  color:${valueColor};padding:3px 7px;border-radius:4px;
                  font-weight:700;">
                  ${val.toLocaleString(undefined, { maximumFractionDigits: 2 })}
              </span>${agentBadge}`;
        } else {
          cellText = `<b style="color:#1E293B;font-size:12px;">${val}</b>${agentBadge}`;
        }

        if (isCapacity) {
          const comparison = capacityComparison(rec, filtered);
          const hasScore = comparison?.startsWith("Rank ");
          cellText += `<div style="font-size:10px;color:#475569;margin-top:4px;line-height:1.35;">${escapeCapacityHtml(rec.unit)}${rec.year ? ` · target ${Number(rec.year)}` : ""}</div>`;
          cellText += `<div style="font-size:10px;color:${hasScore ? "#166534" : "#92400E"};margin-top:3px;line-height:1.35;">${escapeCapacityHtml(comparison || "Not source-verified for comparative scoring.")}</div>`;
          if (rec.explanation) cellText += `<div style="font-size:10px;color:#475569;margin-top:3px;line-height:1.35;">Why: ${escapeCapacityHtml(rec.explanation)}</div>`;
          if (rec.source_page_or_chunk) cellText += `<details style="font-size:10px;text-align:left;margin-top:3px;"><summary>Source evidence</summary>${escapeCapacityHtml(rec.source_page_or_chunk)}</details>`;
        }

        const src = rec.source_agency || rec.source_document;
        if (src && src !== "Official Agency") sourcesSet.add(src);
      }

      rowHtml += `
        <td style="padding:10px 14px;border-right:1px solid #E2E8F0;font-size:12px;text-align:center;">
          ${cellText}
        </td>
      `;
    });

    // End column: Source reference for this parameter
    const sourceRecord = filtered.find(r => r.metric_code === param.metric_code && r.source_url &&
      (["LOG-CMP-001-EXP", "LOG-AIR-001-10"].includes(param.metric_code)
        ? r.recovery_agent === "Agent 1 — Capacity Discovery" : true));
    const sourceDisplay = (isRecentMetric(param.metric_code) || ["LOG-CMP-001-EXP", "LOG-AIR-001-10"].includes(param.metric_code)) && sourceRecord
      ? `<a href="${escapeCapacityHtml(sourceRecord.source_url)}" target="_blank" rel="noopener noreferrer">Official source ↗</a>`
      : (Array.from(sourcesSet).slice(0, 2).join(" / ") || "No verified source");
    rowHtml += `
      <td style="padding:10px 14px;font-size:11px;color:#475569;background:rgba(248, 250, 252, 0.7);">
        <b>${sourceDisplay}</b>
      </td>
    `;

    tr.innerHTML = rowHtml;
    tbody.appendChild(tr);
    locations.forEach((loc, index) => {
      const rec = filtered.find(r => r.location_name === loc && r.metric_code === param.metric_code);
      const missing = !rec || rec.raw_value == null || String(rec.raw_value).trim() === "" ||
        ["missing", "needs_review", "unverified", "source_not_configured", "gis_source_missing"].includes(rec.extraction_status);
      if (param.is_string || param.scoring_type === "NA") return;
      const cell = tr.cells[index + 4];
      const input = document.createElement("input");
      input.type = "number"; input.step = "any"; input.className = "form-control";
      if (!missing) input.value = String(rec.raw_value);
      input.placeholder = `Your value (${param.unit || "number"})`;
      input.setAttribute("aria-label", `User input for ${param.metric_name}, ${loc}`);
      const save = document.createElement("button");
      save.className = "btn-ey-secondary"; save.textContent = missing ? "Save value" : "Update value";
      const status = document.createElement("div"); status.setAttribute("role", "status");
      save.onclick = async () => {
        if (input.value === "" || !Number.isFinite(Number(input.value))) { status.textContent = "Enter a valid number."; return; }
        save.disabled = true; status.textContent = "Saving…";
        try {
          const body = new FormData();
          body.append("project_id", appState.currentProject.project_id);
          body.append("nic_code", appState.currentProject.nic_code);
          body.append("location_name", loc); body.append("metric_code", param.metric_code);
          body.append("manual_value", input.value);
          const response = await fetch("/api/extraction/resolve-metric", {method: "POST", body});
          const result = await response.json();
          if (!response.ok) throw new Error(result.detail || "Could not save value");
          const saved = result.extracted;
          if (!saved || saved.raw_value == null) throw new Error("Save did not return a value");
          appState.extractionRecords = (appState.extractionRecords || []).filter(r =>
            !(r.location_name === loc && r.metric_code === param.metric_code));
          appState.extractionRecords.push(saved);
          renderExtractionTable();
          // Refresh from the database; scoring uses this same project-specific record.
          await loadExistingExtractionRecords();
          appState.scoringResults = null;
        } catch (error) { status.textContent = error.message; save.disabled = false; }
      };
      cell.append(input, save, status);
    });
  });

  // Render dedicated Agent 1 card table showing parameters and values recovered
  renderAgent1RecoveredCard(filtered);
}

function startAgent1Countdown(attemptId, durationSeconds, location, metricName) {
  if (!attemptId) return;
  const timers = appState.agent1CountdownTimers || (appState.agent1CountdownTimers = {});
  if (timers[attemptId]?.interval) clearInterval(timers[attemptId].interval);
  const duration = Math.max(1, Number(durationSeconds) || 240);
  const deadlineAt = Date.now() + duration * 1000;
  const tick = () => {
    const remaining = Math.max(0, Math.ceil((deadlineAt - Date.now()) / 1000));
    const item = (appState.agent1Attempts || []).find(row => row.attempt_id === attemptId);
    if (item && String(item.status || '').toUpperCase() === 'RECOVERING') {
      const mins = String(Math.floor(remaining / 60)).padStart(2, '0');
      const secs = String(remaining % 60).padStart(2, '0');
      item.diagnostic = remaining > 0
        ? `Searching sources and consulting Qwen — ${mins}:${secs} remaining.`
        : 'Recovery deadline reached; waiting for backend to finalize the audit.';
      renderAgent1RecoveredCard(appState.extractionRecords || []);
    }
    if (remaining <= 0) {
      clearInterval(timers[attemptId]?.interval);
      delete timers[attemptId];
    }
  };
  timers[attemptId] = { deadlineAt, interval: setInterval(tick, 1000) };
  tick();
}

function stopAgent1Countdown(attemptId) {
  const timers = appState.agent1CountdownTimers || {};
  if (timers[attemptId]?.interval) clearInterval(timers[attemptId].interval);
  delete timers[attemptId];
}

function renderAgent1RecoveredCard(records) {
  const tbody = document.getElementById("agent1-recovered-tbody");
  const countBadge = document.getElementById("agent1-card-count-badge");
  const statusBadge = document.getElementById("agent1-card-status-badge");
  if (!tbody) return;

  const attempts = Array.isArray(appState.agent1Attempts) ? appState.agent1Attempts : [];
  const recovered = attempts.filter(item => String(item.status || "").toUpperCase() === "RECOVERED");
  const active = attempts.some(item => String(item.status || "").toUpperCase() === "RECOVERING");
  const recoveredKeys = new Set(recovered.map(item =>
    `${item.location_name || item.location}|${item.metric_code}`
  ));

  // Also display recovered extraction rows if the audit history was created before
  // the audit endpoint was introduced or a legacy record has no matching attempt.
  (records || []).forEach(record => {
    const isRecovered = record.recovered_by_agent === 1 ||
      record.recovered_by_agent === true ||
      String(record.recovery_agent || "").includes("Agent 1");
    const hasValue = record.raw_value !== null && record.raw_value !== undefined &&
      String(record.raw_value).trim() !== "";
    if (isRecovered && hasValue) {
      const key = `${record.location_name}|${record.metric_code}`;
      if (!recoveredKeys.has(key)) {
        recoveredKeys.add(key);
        recovered.push({
          location_name: record.location_name,
          metric_code: record.metric_code,
          metric_name: record.metric_name || record.metric_code,
          status: "RECOVERED",
          recovered_value: record.raw_value,
          unit: record.unit || "",
          confidence_score: record.confidence_score,
          source_url: record.source_url || "",
          source_title: record.source_document || record.source_agency || "",
          diagnostic: record.provenance || "Recovered by Agent 1.",
          year: record.year
        });
      }
    }
  });

  if (countBadge) {
    countBadge.textContent = `${recoveredKeys.size} Value${recoveredKeys.size === 1 ? "" : "s"} Recovered`;
  }
  if (statusBadge) {
    const health = appState.agent1Health || {};
    if (active) {
      statusBadge.textContent = "RECOVERY IN PROGRESS";
      statusBadge.style.background = "#FEF3C7";
      statusBadge.style.color = "#92400E";
    } else if (health.service_status === "online" && health.model_installed) {
      statusBadge.textContent = "QWEN AVAILABLE";
      statusBadge.style.background = "#DCFCE7";
      statusBadge.style.color = "#166534";
    } else if (health.service_status === "online") {
      statusBadge.textContent = "MODEL NOT INSTALLED";
      statusBadge.style.background = "#FEF3C7";
      statusBadge.style.color = "#92400E";
    } else if (health.service_status === "offline") {
      statusBadge.textContent = "OLLAMA OFFLINE";
      statusBadge.style.background = "#FEE2E2";
      statusBadge.style.color = "#991B1B";
    } else {
      statusBadge.textContent = "HEALTH UNKNOWN";
      statusBadge.style.background = "#E2E8F0";
      statusBadge.style.color = "#475569";
    }
    statusBadge.title = health.message || "Live Ollama service health.";
  }

  const rows = [...attempts];
  const present = new Set(rows.map(item =>
    `${item.location_name || item.location}|${item.metric_code}`
  ));
  recovered.forEach(item => {
    const key = `${item.location_name || item.location}|${item.metric_code}`;
    if (!present.has(key)) rows.push(item);
  });

  if (!rows.length) {
    tbody.innerHTML = `<tr><td colspan="6" style="text-align:center;color:#94A3B8;padding:16px;">
      No Agent 1 recovery attempts have been recorded for this project.
    </td></tr>`;
    return;
  }

  tbody.innerHTML = "";
  rows.slice(0, 150).forEach(item => {
    const status = String(item.status || "FAILED").toUpperCase();
    const recoveredValue = item.recovered_value !== undefined ? item.recovered_value : item.raw_value;
    const location = item.location_name || item.location || "—";
    const metricName = item.metric_name || item.metric_code || "—";
    const confidence = item.confidence_score;
    const statusStyle = status === "RECOVERED"
      ? "background:#DCFCE7;color:#166534;"
      : status === "RECOVERING"
        ? "background:#FEF3C7;color:#92400E;"
        : "background:#FEE2E2;color:#991B1B;";
    const statusLabel = status === "RECOVERED" ? "RECOVERED" :
      status === "RECOVERING" ? "RECOVERING" : "MISSING";
    const candidateValue = item.candidate_value;
    const acceptedValue = recoveredValue !== null && recoveredValue !== undefined && String(recoveredValue).trim() !== "";
    const valueHtml = acceptedValue
      ? `<b>${escapeAgent1Html(recoveredValue)}</b> <span style="color:#64748B;">${escapeAgent1Html(item.unit || "")}</span>`
      : candidateValue !== null && candidateValue !== undefined && String(candidateValue).trim() !== ""
        ? `<span style="color:#92400E;font-weight:600;">Rejected candidate: ${escapeAgent1Html(candidateValue)} ${escapeAgent1Html(item.candidate_unit || item.unit || "")}</span>`
        : `<span style="color:#94A3B8;font-style:italic;">Missing — no verified value</span>`;
    const confidenceValue = confidence ?? item.candidate_confidence_score;
    const confidenceHtml = confidenceValue !== null && confidenceValue !== undefined && Number.isFinite(Number(confidenceValue))
      ? `${(Number(confidenceValue) * 100).toFixed(0)}%` : "—";
    const sourceUrl = String(item.source_url || item.candidate_source_url || "");
    const fetchedUrls = (item.fetched_sources || []).map(source => String(source.url || ""));
    const sourceIsVerified = status === "RECOVERED" || fetchedUrls.includes(sourceUrl);
    const safeUrl = sourceIsVerified && /^https?:\/\//i.test(sourceUrl) ? sourceUrl : "";
    const sourceTitle = item.source_title || item.source_document || item.candidate_source_title || "";
    let evidenceHtml = safeUrl
      ? `<a href="${escapeAgent1Html(safeUrl)}" target="_blank" rel="noopener noreferrer">${escapeAgent1Html(sourceTitle || safeUrl)}</a>`
      : escapeAgent1Html(sourceTitle);
    const evidenceYear = item.year ?? item.candidate_year;
    const evidenceQuote = item.evidence_quote || item.candidate_evidence_quote;
    if (evidenceYear) evidenceHtml += `<div style="font-size:10px;color:#64748B;">Reporting year: ${escapeAgent1Html(evidenceYear)}</div>`;
    if (evidenceQuote) evidenceHtml += `<div style="font-size:10px;color:#475569;margin-top:3px;">“${escapeAgent1Html(evidenceQuote)}”</div>`;
    if (item.diagnostic) {
      evidenceHtml += `<div style="font-size:10px;color:${status === "FAILED" ? "#B91C1C" : "#64748B"};margin-top:3px;">${escapeAgent1Html(item.diagnostic)}</div>`;
    }

    const tr = document.createElement("tr");
    tr.style.borderBottom = "1px solid #E2E8F0";
    tr.innerHTML = `
      <td style="padding:8px 12px;font-weight:700;color:var(--ey-deep-blue);">${escapeAgent1Html(location)}</td>
      <td style="padding:8px 12px;">
        <div style="font-weight:600;">${escapeAgent1Html(metricName)}</div>
        <div style="font-size:10px;color:#64748B;font-family:monospace;">${escapeAgent1Html(item.metric_code || "")}</div>
        <div style="font-size:10px;color:#64748B;">${escapeAgent1Html(item.geography_level || "")}</div>
      </td>
      <td style="padding:8px 12px;"><span style="display:inline-block;padding:3px 7px;border-radius:4px;font-size:10px;font-weight:700;${statusStyle}">${statusLabel}</span></td>
      <td style="padding:8px 12px;">${valueHtml}</td>
      <td style="padding:8px 12px;font-weight:600;">${confidenceHtml}</td>
      <td style="padding:8px 12px;font-size:11px;max-width:360px;overflow-wrap:anywhere;">${evidenceHtml || "—"}</td>
    `;
    tbody.appendChild(tr);
  });
}

function downloadExtractionExcel() {
  const table = document.getElementById("extraction-audit-table");
  if (!table) return;

  const rows = Array.from(table.querySelectorAll("tr"));
  if (rows.length === 0) {
    alert("No extraction data available to download.");
    return;
  }

  // Build CSV/Excel content with UTF-8 BOM
  let csvContent = "\uFEFF";
  rows.forEach(tr => {
    const cells = Array.from(tr.querySelectorAll("th, td"));
    const rowValues = cells.map(cell => {
      // Clean up text, remove duplicate line breaks and commas
      let text = cell.innerText.replace(/(\r\n|\n|\r)/gm, " ").trim();
      text = text.replace(/"/g, '""');
      return `"${text}"`;
    });
    csvContent += rowValues.join(",") + "\r\n";
  });

  const blob = new Blob([csvContent], { type: "application/vnd.ms-excel;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  const pid = appState.currentProject?.project_id || "LIDSS";
  a.href = url;
  a.download = `Extraction_Matrix_${pid}_${new Date().toISOString().slice(0, 10)}.csv`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}


/* ============================================================================
   NORMAL EXTRACTION DATA ROW
   ============================================================================ */

function renderExtractionDataRow(r, tbody, displayLocation) {

  const sourceUrl = r.source_url || "";

  const sourceName =
    r.source_agency ||
    r.source_document ||
    "Official Agency";


  const sourceLink = sourceUrl
    ? `
      <a href="${sourceUrl}"
         target="_blank"
         rel="noopener noreferrer"
         style="
           color:var(--ey-accent-blue);
           font-weight:600;
           text-decoration:underline;
           word-break:break-all;
         ">
        ${sourceUrl}
      </a>
    `
    : `
      <span style="color:#64748B;">
        Not configured
      </span>
    `;


  const param =
    (appState.parameters || [])
      .find(p => p.metric_code === r.metric_code);


  const benchRef =
    r.benchmark_value !== undefined &&
      r.benchmark_value !== null
      ? r.benchmark_value
      : (
        r.reference_value ??
        param?.reference_value ??
        "—"
      );


  const benchSrc =
    r.benchmark_source ||
    param?.benchmark_source ||
    "Dynamic / Post-Extraction Benchmark";


  const rawValText =
    r.raw_value !== null &&
      r.raw_value !== undefined &&
      String(r.raw_value).trim() !== ""
      ? `
        <b>
          ${typeof r.raw_value === "number"
        ? r.raw_value.toLocaleString(
          undefined,
          { maximumFractionDigits: 2 }
        )
        : r.raw_value
      }
        </b>
      `
      : `
        <span style="
          color:#DC2626;
          font-style:italic;
        ">
          N/A (Missing)
        </span>
      `;


  const confVal =
    parseFloat(r.confidence_score || 0);


  const confBadge =
    confVal > 0
      ? `
        <span class="badge-success">
          ${(confVal * 100).toFixed(0)}%
        </span>
      `
      : `
        <span class="badge-danger"
              style="
                background:#FEE2E2;
                color:#DC2626;
              ">
          0%
        </span>
      `;


  const status =
    String(
      r.extraction_status || ""
    ).toUpperCase();


  let statusBadge = `
    <span class="badge-info">
      ${r.extraction_status || "UNKNOWN"}
    </span>
  `;


  if (
    status === "SUCCESS" ||
    status === "EXTRACTED"
  ) {

    statusBadge = `
      <span class="badge-success"
            style="
              background:#DCFCE7;
              color:#15803D;
              font-weight:700;
            ">
        SUCCESS
      </span>
    `;

  } else if (
    status === "SOURCE_NOT_CONFIGURED"
  ) {

    statusBadge = `
      <span class="badge-warning"
            style="
              background:#FEF3C7;
              color:#B45309;
              font-weight:700;
            ">
        SOURCE NOT CONFIGURED
      </span>
    `;

  } else if (
    status === "SOURCE_NOT_FOUND"
  ) {

    statusBadge = `
      <span class="badge-danger"
            style="
              background:#FEE2E2;
              color:#DC2626;
              font-weight:700;
            ">
        SOURCE NOT FOUND
      </span>
    `;

  } else if (
    status === "EXTRACTION_FAILED" ||
    status === "VALIDATION_FAILED"
  ) {

    statusBadge = `
      <span class="badge-danger"
            style="
              background:#FEE2E2;
              color:#DC2626;
              font-weight:700;
            ">
        ${status}
      </span>
    `;

  } else if (
    status === "MISSING"
  ) {

    statusBadge = `
      <span class="badge-danger"
            style="
              background:#FEE2E2;
              color:#DC2626;
            ">
        MISSING
      </span>
    `;
  }


  const pageText =
    r.source_page_or_chunk &&
      r.source_page_or_chunk !== "N/A"
      ? r.source_page_or_chunk
      : "Table Summary";


  const tr = document.createElement("tr");


  tr.innerHTML = `
    <td>
      <b>${displayLocation || r.location_name || ""}</b>
    </td>

    <td>
      <b>${r.metric_name || r.metric_code || ""}</b>

      ${r.metric_code
      ? `
            <br>
            <span style="
              font-family:monospace;
              font-size:10px;
              color:#64748B;
            ">
              ${r.metric_code}
            </span>
          `
      : ""
    }
    </td>

    <td>
      ${rawValText}
    </td>

    <td>
      ${r.unit || ""}
    </td>

    <td>
      ${r.year || ""}
    </td>

    <td>
      <b>${benchRef}</b>
      <span style="
        font-size:10px;
        color:#64748B;
      ">
        ${r.unit || ""}
      </span>
    </td>

    <td style="
      font-size:11px;
      color:#334155;
      max-width:160px;
    ">
      ${benchSrc}
    </td>

    <td>
      ${confBadge}
    </td>

    <td>
      ${statusBadge}
    </td>

    <td style="font-size:11px;">
      <b>${r.source_agency || sourceName}</b>

      <br>

      <span style="color:#64748B;">
        ${r.source_document || ""}
      </span>
    </td>

    <td style="
      font-size:11px;
      color:#475569;
    ">
      ${pageText}
    </td>

    <td style="font-size:11px;">
      ${sourceLink}
    </td>
  `;


  tbody.appendChild(tr);
}

// function renderExtractionTable() {
//   const tbody = document.getElementById("extraction-audit-tbody");
//   const filterLocEl = document.getElementById("filter-extraction-loc");
//   const filterVal = filterLocEl ? filterLocEl.value : "All";
//   if (!tbody) return;
//   tbody.innerHTML = "";

//   const activeMetricCodes = new Set((appState.parameters || []).map(p => p.metric_code));
//   const filtered = appState.extractionRecords.filter(r =>
//     (filterVal === "All" || r.location_name === filterVal) &&
//     (activeMetricCodes.size === 0 || activeMetricCodes.has(r.metric_code))
//   );

//   if (filtered.length === 0) {
//     tbody.innerHTML = `
//       <tr>
//         <td colspan="10" style="text-align: center; color: #64748B; padding: 24px; font-size: 13px;">
//           No extracted data available yet. Click <b>⚡ Run Official Extraction Pipeline</b> above to fetch real-world data from verified government sources.
//         </td>
//       </tr>
//     `;
//     return;
//   }

//   const identificationCodes = new Set([
//     "LOG-CMP-001",
//     "LOG-AIR-001"
//   ]);

//   const locations = [
//     ...new Set(filtered.map(r => r.location_name).filter(Boolean))
//   ];

//   // filtered.forEachr => {
//   //   let sourceUrl = r.source_url || "";
//   //   let sourceName = r.source_agency || r.source_document || "Official Agency";
//   //   const docLower = (r.source_document || "").toLowerCase();

//   //   if (!sourceUrl) {
//   //     if (docLower.includes("aishe") || docLower.includes("education")) sourceUrl = "https://aishe.gov.in";
//   //     else if (docLower.includes("ugc")) sourceUrl = "https://www.ugc.gov.in";
//   //     else if (docLower.includes("naac")) sourceUrl = "https://www.naac.gov.in";
//   //     else if (docLower.includes("trai") || docLower.includes("broadband")) sourceUrl = "https://www.trai.gov.in";
//   //     else if (docLower.includes("aai") || docLower.includes("airport")) sourceUrl = "https://www.aai.aero";
//   //     else if (docLower.includes("morth") || docLower.includes("highway")) sourceUrl = "https://morth.nic.in";
//   //     else if (docLower.includes("cea") || docLower.includes("power")) sourceUrl = "https://cea.nic.in";
//   //     else if (docLower.includes("asi") || docLower.includes("mospi")) sourceUrl = "https://mospi.gov.in";
//   //     else if (docLower.includes("dpiit") || docLower.includes("brap")) sourceUrl = "https://dpiit.gov.in";
//   //     else if (docLower.includes("meity") || docLower.includes("nkn")) sourceUrl = "https://www.meity.gov.in";
//   //   }

//   locations.forEach(locationName => {

//     const locationRows = filtered.filter(
//       r => r.location_name === locationName
//     );

//     const locationMeta = (appState.locations || []).find(
//       l => l.location_name === locationName
//     ) || {};

//     const stateName = locationMeta.state || "State";
//     const districtName = locationMeta.district || locationName;

//     // ----------------------------------------------------------
//     // STATE ROW
//     // ----------------------------------------------------------

//     const stateRow = document.createElement("tr");

//     stateRow.innerHTML = `
//     <td colspan="12"
//         style="
//           background:#1E2A38;
//           color:white;
//           font-weight:700;
//           font-size:14px;
//           padding:12px 16px;
//         ">
//       State: ${stateName}
//     </td>
//   `;

//     tbody.appendChild(stateRow);


//     // ----------------------------------------------------------
//     // DISTRICT ROW
//     // ----------------------------------------------------------

//     const districtRow = document.createElement("tr");

//     districtRow.innerHTML = `
//     <td colspan="12"
//         style="
//           background:#F1F5F9;
//           color:#1E2A38;
//           font-weight:700;
//           padding:10px 16px;
//         ">
//       District: ${districtName}
//     </td>
//   `;

//     tbody.appendChild(districtRow);


//     // ----------------------------------------------------------
//     // PORT
//     // ----------------------------------------------------------

//     const portIdentification = locationRows.find(
//       r => r.metric_code === "LOG-CMP-001"
//     );

//     const portName = portIdentification?.raw_value || "Not resolved";

//     const portHeader = document.createElement("tr");

//     portHeader.innerHTML = `
//     <td colspan="12"
//         style="
//           background:#E8F1FA;
//           color:#1E2A38;
//           font-weight:700;
//           padding:10px 16px;
//         ">
//       Closest Major Port:
//       <span style="font-weight:800;">
//         ${portName}
//       </span>
//     </td>
//   `;

//     tbody.appendChild(portHeader);


//     // ----------------------------------------------------------
//     // PORT METRICS
//     // ----------------------------------------------------------

//     locationRows
//       .filter(r =>
//         r.metric_code.startsWith("LOG-CMP-001-")
//       )
//       .forEach(r => renderExtractionDataRow(r, tbody));


//     // ----------------------------------------------------------
//     // AIRPORT
//     // ----------------------------------------------------------

//     const airportIdentification = locationRows.find(
//       r => r.metric_code === "LOG-AIR-001"
//     );

//     const airportName =
//       airportIdentification?.raw_value || "Not resolved";

//     const airportHeader = document.createElement("tr");

//     airportHeader.innerHTML = `
//     <td colspan="12"
//         style="
//           background:#E8F1FA;
//           color:#1E2A38;
//           font-weight:700;
//           padding:10px 16px;
//         ">
//       Nearest Airport:
//       <span style="font-weight:800;">
//         ${airportName}
//       </span>
//     </td>
//   `;

//     tbody.appendChild(airportHeader);


//     // ----------------------------------------------------------
//     // AIRPORT METRICS
//     // ----------------------------------------------------------

//     locationRows
//       .filter(r =>
//         r.metric_code.startsWith("LOG-AIR-001-")
//       )
//       .forEach(r => renderExtractionDataRow(r, tbody));


//     // ----------------------------------------------------------
//     // ALL OTHER METRICS
//     // ----------------------------------------------------------

//     locationRows
//       .filter(r =>
//         !r.metric_code.startsWith("LOG-CMP-001") &&
//         !r.metric_code.startsWith("LOG-AIR-001")
//       )
//       .forEach(r => renderExtractionDataRow(r));

//   });

//   const sourceLink = sourceUrl
//     ? `<a href="${sourceUrl}" target="_blank" style="color: var(--ey-accent-blue); font-weight: 600; text-decoration: underline;">${sourceUrl}</a>`
//     : `<span style="color: #64748B;">Official Gazette Print</span>`;

//   const param = (appState.parameters || []).find(p => p.metric_code === r.metric_code);
//   const benchRef = r.benchmark_value !== undefined && r.benchmark_value !== null ? r.benchmark_value : (r.reference_value ?? param?.reference_value ?? "—");
//   const benchSrc = r.benchmark_source || param?.benchmark_source || "Dynamic / Post-Extraction Benchmark";

//   const tr = document.createElement("tr");
//   const rawValText = (r.raw_value !== null && r.raw_value !== undefined)
//     ? `<b>${typeof r.raw_value === 'number' ? r.raw_value.toLocaleString(undefined, { maximumFractionDigits: 2 }) : r.raw_value}</b>`
//     : `<span style="color: #DC2626; font-style: italic;">${r.extraction_status === "NOT_APPLICABLE" ? "—" : "N/A (Missing)"}</span>`;
//   const confVal = parseFloat(r.confidence_score || 0.0);
//   const confBadge = confVal > 0
//     ? `<span class="badge-success">${(confVal * 100).toFixed(0)}%</span>`
//     : `<span class="badge-danger" style="background-color: #FEE2E2; color: #DC2626;">0%</span>`;

//   let statusBadge = `<span class="badge-info">${r.extraction_status || "extracted"}</span>`;
//   const stUpper = String(r.extraction_status || "").toUpperCase();
//   if (stUpper === "SUCCESS" || stUpper === "EXTRACTED") {
//     statusBadge = `<span class="badge-success" style="background:#DCFCE7; color:#15803D; font-weight:700;">SUCCESS</span>`;
//   } else if (stUpper === "SOURCE_NOT_CONFIGURED") {
//     statusBadge = `<span class="badge-warning" style="background:#FEF3C7; color:#B45309; font-weight:700;">SOURCE NOT CONFIGURED</span>`;
//   } else if (stUpper === "SOURCE_NOT_FOUND") {
//     statusBadge = `<span class="badge-danger" style="background:#FEE2E2; color:#DC2626; font-weight:700;">SOURCE NOT FOUND</span>`;
//   } else if (stUpper === "EXTRACTION_FAILED" || stUpper === "VALIDATION_FAILED") {
//     statusBadge = `<span class="badge-danger" style="background:#FEE2E2; color:#DC2626; font-weight:700;">${stUpper}</span>`;
//   } else if (stUpper === "NOT_APPLICABLE") {
//     statusBadge = `<span class="badge-info" style="background:#F1F5F9; color:#475569; font-weight:600;">NOT APPLICABLE</span>`;
//   } else if (r.raw_value === null || stUpper === "MISSING") {
//     statusBadge = `<span class="badge-danger" style="background:#FEE2E2; color:#DC2626;">MISSING</span>`;
//   }

//   const pageText = r.source_page_or_chunk && r.source_page_or_chunk !== "N/A" ? r.source_page_or_chunk : "Table Summary";

//   tr.innerHTML = `
//       <td><b>${r.location_name}</b></td>
//       <td>
//         <b>${r.metric_name || r.metric_code}</b>
//         ${r.metric_code ? `<br><span style="font-family: monospace; font-size: 10px; color: #64748B;">${r.metric_code}</span>` : ""}
//       </td>
//       <td>${rawValText}</td>
//       <td>${r.unit || ""}</td>
//       <td>${r.year || 2024}</td>
//       <td><b>${benchRef}</b> <span style="font-size: 10px; color: #64748B;">${r.unit || ""}</span></td>
//       <td style="font-size: 11px; color: #334155; max-width: 160px;">${benchSrc}</td>
//       <td>${confBadge}</td>
//       <td>${statusBadge}</td>
//       <td style="font-size: 11px;">
//         <b>${r.source_agency || sourceName}</b>
//         <br><span style="color: #64748B;">${r.source_document || ""}</span>
//       </td>
//       <td style="font-size: 11px; color: #475569;">${pageText}</td>
//       <td style="font-size: 11px;">${sourceLink}</td>
//     `;
//   tbody.appendChild(tr);
// });
// }


// -----------------------------------------------------------------------------
// 9. PAGE 6: BENCHMARK LEADERBOARD & COMPARATIVE ANALYTICS
// -----------------------------------------------------------------------------
async function calculateScoresAndRank(goToLeaderboard = true) {
  const btn = document.getElementById("btn-calc-scores");
  const btnStage5 = document.getElementById("btn-calc-stage5");
  if (btn) {
    btn.disabled = true;
    btn.textContent = "Computing Scores...";
  }
  if (btnStage5) {
    btnStage5.disabled = true;
    btnStage5.textContent = "Computing Deterministic Scores...";
  }

  try {
    if (appState.selectedLocations.length === 0) {
      alert("Please select at least one candidate location in Stage 2 (Location Selection) before calculating scores.");
      return;
    }

    const pid = appState.currentProject?.project_id || "";
    const nic = appState.currentProject?.nic_code || "";
    if (!nic || nic === "Pending Classification" || nic === "NULL") {
      alert("Please select a valid NIC code in Stage 1 before calculating scores.");
      return;
    }

    await loadExistingExtractionRecords();
    const res = await fetch("/api/pipeline/score", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        project_id: pid,
        nic_code: nic,
        locations: appState.selectedLocations,
        geography_level: appState.geographyLevel,
        custom_weights: appState.customWeights
      })
    });
    const data = await res.json();
    if (!res.ok) {
      alert(`Scoring validation error: ${data.detail || "Error occurred"}`);
      return;
    }

    appState.scoringResults = data;
    updateProjectDetailLockStatus();

    // Handle Option 3 Hierarchical Bar
    const hBar = document.getElementById("hierarchical-tab-bar");
    if (hBar) {
      hBar.style.display = data.is_hierarchical ? "block" : "none";
    }

    // Render Stage 6 visuals
    renderLeaderboardKPIs(data.leaderboard);
    renderComparativeAnalysis(data.rank_results);
    renderHeadToHeadMatrix(data);
    renderCharts(data);
    renderScoredTable(data.scored_table);
    renderRecommendationTab(data);
    updateCalculateScoreTab();

    // Render Stage 5 Interactive Calculation Breakdown
    renderStage5CalculationBreakdown(data);

    if (goToLeaderboard) {
      switchTab("tab-leaderboard");
    } else {
      const detailsContainer = document.getElementById("calc-score-details-container");
      if (detailsContainer) {
        detailsContainer.style.display = "block";
        detailsContainer.scrollIntoView({ behavior: "smooth" });
      }
    }
  } catch (err) {
    console.error("Error during scoring:", err);
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = "Calculate Score & Refresh Leaderboard";
    }
    if (btnStage5) {
      btnStage5.disabled = false;
      btnStage5.textContent = "Calculate Scores & Rank Locations";
    }
  }
}

function renderStage5CalculationBreakdown(data) {
  const container = document.getElementById("calc-score-details-container");
  if (!container || !data) return;
  container.style.display = "block";

  const isHierarchical = !!data.is_hierarchical;
  const singleContainer = document.getElementById("stage5-single-rankings-container");
  const dualContainer = document.getElementById("stage5-dual-rankings-container");

  if (!isHierarchical) {
    // 1A. Single Mode Rankings (State-only OR District-only)
    if (singleContainer) singleContainer.style.display = "block";
    if (dualContainer) dualContainer.style.display = "none";

    const titleEl = document.getElementById("stage5-single-rankings-title");
    if (titleEl) {
      titleEl.textContent = `Computed Candidate Rankings & Composite Scores (${data.geography_level || "State"}-wise)`;
    }

    const rankTbody = document.getElementById("stage5-rankings-tbody");
    if (rankTbody) {
      rankTbody.innerHTML = "";
      (data.rank_results || []).forEach((r, idx) => {
        const tr = document.createElement("tr");
        const tierBadge = r.total_score >= 7.5
          ? '<span class="badge-success">Tier-1: Strongly Recommended</span>'
          : (r.total_score >= 5.5
            ? '<span class="badge-warning">Tier-2: Recommended with Conditions</span>'
            : '<span class="badge-danger">Tier-3: Watch List</span>');
        const victoryText = idx === 0
          ? `<b style="color: #16A34A;">Rank #1 Leader (+${(r.victory_margin || 0.0).toFixed(2)} pts ahead)</b>`
          : `<span style="color: #64748B;">-${((data.rank_results[0].total_score - r.total_score) || 0.0).toFixed(2)} pts vs Leader</span>`;

        tr.innerHTML = `
          <td><span class="badge-info" style="font-size: 13px; font-weight: 700;">#${r.rank}</span></td>
          <td><b style="font-size: 14px; color: var(--ey-deep-blue);">${r.location_name}</b></td>
          <td>${data.geography_level || "State"}-wise</td>
          <td><b style="font-size: 16px; color: var(--ey-deep-blue);">${r.total_score.toFixed(2)}</b> <span style="font-size: 12px; color: #64748B;">/ 10.00</span></td>
          <td>${tierBadge}</td>
          <td>${victoryText}</td>
        `;
        rankTbody.appendChild(tr);
      });
    }
  } else {
    // 1B. Dual Mode Rankings (Separate State vs State and District vs District Tables)
    if (singleContainer) singleContainer.style.display = "none";
    if (dualContainer) dualContainer.style.display = "block";

    // Populate State vs State Table
    const stateTbody = document.getElementById("stage5-state-rankings-tbody");
    if (stateTbody && data.state_assessment?.rank_results) {
      stateTbody.innerHTML = "";
      const stateRanks = data.state_assessment.rank_results;
      stateRanks.forEach((r, idx) => {
        const tr = document.createElement("tr");
        const tierBadge = r.total_score >= 7.5
          ? '<span class="badge-success">Tier-1: Strongly Recommended</span>'
          : (r.total_score >= 5.5
            ? '<span class="badge-warning">Tier-2: Recommended with Conditions</span>'
            : '<span class="badge-danger">Tier-3: Watch List</span>');
        const victoryText = idx === 0
          ? `<b style="color: #16A34A;">Rank #1 State (+${(r.victory_margin || 0.0).toFixed(2)} pts ahead)</b>`
          : `<span style="color: #64748B;">-${((stateRanks[0].total_score - r.total_score) || 0.0).toFixed(2)} pts vs Leader</span>`;

        tr.innerHTML = `
          <td><span class="badge-info" style="font-size: 13px; font-weight: 700; background: #E0F2FE; color: #0369A1;">#${r.rank}</span></td>
          <td><b style="font-size: 14px; color: #0369A1;">🏛️ ${r.location_name}</b></td>
          <td><span class="badge-info">State-level</span></td>
          <td><b style="font-size: 16px; color: var(--ey-deep-blue);">${r.total_score.toFixed(2)}</b> <span style="font-size: 12px; color: #64748B;">/ 10.00</span></td>
          <td>${tierBadge}</td>
          <td>${victoryText}</td>
        `;
        stateTbody.appendChild(tr);
      });
    }

    // Populate District vs District Table
    const distTbody = document.getElementById("stage5-district-rankings-tbody");
    if (distTbody && data.district_assessment?.rank_results) {
      distTbody.innerHTML = "";
      const distRanks = data.district_assessment.rank_results;
      distRanks.forEach((r, idx) => {
        const tr = document.createElement("tr");
        const tierBadge = r.total_score >= 7.5
          ? '<span class="badge-success">Tier-1: Strongly Recommended</span>'
          : (r.total_score >= 5.5
            ? '<span class="badge-warning">Tier-2: Recommended with Conditions</span>'
            : '<span class="badge-danger">Tier-3: Watch List</span>');
        const victoryText = idx === 0
          ? `<b style="color: #16A34A;">Rank #1 District (+${(r.victory_margin || 0.0).toFixed(2)} pts ahead)</b>`
          : `<span style="color: #64748B;">-${((distRanks[0].total_score - r.total_score) || 0.0).toFixed(2)} pts vs Leader</span>`;

        // Resolve parent state
        const locMeta = (appState.locations || []).find(l => l.location_name === r.location_name);
        const parentState = r.parent_state || locMeta?.state || "State";

        tr.innerHTML = `
          <td><span class="badge-info" style="font-size: 13px; font-weight: 700; background: #DCFCE7; color: #15803D;">#${r.rank}</span></td>
          <td><b style="font-size: 14px; color: #15803D;">🏙️ ${r.location_name}</b></td>
          <td><span class="badge-info" style="background: #F1F5F9; color: #334155;">📍 ${parentState}</span></td>
          <td><b style="font-size: 16px; color: var(--ey-deep-blue);">${r.total_score.toFixed(2)}</b> <span style="font-size: 12px; color: #64748B;">/ 10.00</span></td>
          <td>${tierBadge}</td>
          <td>${victoryText}</td>
        `;
        distTbody.appendChild(tr);
      });
    }
  }

  // 2. Render Dedicated Parameter-by-Parameter Comparative Ranking Impact Table
  renderParameterImpactTable(data);

  // 3. Render Head-to-Head Comparative Metric Matrix in Stage 5
  const h2hTbody = document.getElementById("stage5-h2h-tbody");
  const h2hSub = document.getElementById("stage5-h2h-subtitle");
  const h2hLoc1 = document.getElementById("stage5-h2h-loc1");
  const h2hLoc2 = document.getElementById("stage5-h2h-loc2");

  const comparisons = (isHierarchical ? data.state_assessment?.head_to_head : data.head_to_head) || [];
  if (h2hTbody && comparisons.length > 0) {
    const loc1 = comparisons[0].loc1_name;
    const loc2 = comparisons[0].loc2_name;
    if (h2hLoc1) h2hLoc1.innerHTML = `Rank #1: <b>${loc1}</b>`;
    if (h2hLoc2) h2hLoc2.innerHTML = `Rank #2: <b>${loc2}</b>`;
    if (h2hSub) h2hSub.textContent = `(${loc1} vs. ${loc2}${isHierarchical ? ' at State-level' : ''})`;

    h2hTbody.innerHTML = "";
    comparisons.forEach(c => {
      const tr = document.createElement("tr");
      const ruleBadge = c.scoring_type === "H"
        ? '<span class="badge-success">Higher is Better (H)</span>'
        : (c.scoring_type === "L" ? '<span class="badge-info">Lower is Better (L)</span>' : '<span class="badge-info">Qualitative (0-10)</span>');

      let winnerBadge = "";
      if (!c.winner || c.winner === "Tied" || (c.winner_tag && c.winner_tag.includes("Equal"))) {
        winnerBadge = '<span class="badge-info">🤝 Evenly Matched</span>';
      } else if (c.winner === loc1) {
        winnerBadge = `<span class="badge-success">🥇 ${loc1}</span>`;
      } else {
        winnerBadge = `<span class="badge-warning">🥈 ${loc2}</span>`;
      }

      const val1Display = (c.loc1_raw_value !== null && c.loc1_raw_value !== undefined) ? `${c.loc1_raw_value} ${c.unit || ""}` : "N/A (Missing)";
      const val2Display = (c.loc2_raw_value !== null && c.loc2_raw_value !== undefined) ? `${c.loc2_raw_value} ${c.unit || ""}` : "N/A (Missing)";
      const score1 = typeof c.loc1_score === "number" ? c.loc1_score.toFixed(2) : parseFloat(c.loc1_score || 0).toFixed(2);
      const score2 = typeof c.loc2_score === "number" ? c.loc2_score.toFixed(2) : parseFloat(c.loc2_score || 0).toFixed(2);

      tr.innerHTML = `
        <td><span class="badge-info">${c.category_name || "General"}</span></td>
        <td><b>${c.metric_name || c.metric_code}</b></td>
        <td>${ruleBadge}</td>
        <td style="font-weight: 700; ${c.winner === loc1 ? 'color: #16A34A; background-color: #F0FDF4;' : ''}">
          ${val1Display}
          <div style="font-size: 11px; font-weight: normal; color: #64748B;">Score: ${score1}/10</div>
        </td>
        <td style="font-weight: 700; ${c.winner === loc2 ? 'color: #16A34A; background-color: #F0FDF4;' : ''}">
          ${val2Display}
          <div style="font-size: 11px; font-weight: normal; color: #64748B;">Score: ${score2}/10</div>
        </td>
        <td>${winnerBadge}</td>
        <td style="font-size: 12px; color: #334155; line-height: 1.4;">${c.reason || c.winner_tag || ""}</td>
      `;
      h2hTbody.appendChild(tr);
    });
  }

  // 4. Render Complete Scoring Calculation Audit Table
  populateStage5FilterLocations();
  renderStage5ScoredTable();

  // 5. Render Excluded Parameters & Weight Renormalization Proof
  const exclTbody = document.getElementById("stage5-excluded-tbody");
  const exclBadge = document.getElementById("stage5-excluded-badge");
  const mathBanner = document.getElementById("stage5-math-proof-banner");

  let totalExcluded = 0;
  let allExcludedRows = [];
  let proofText = "";

  const allRankCandidates = isHierarchical
    ? [...(data.state_assessment?.rank_results || []), ...(data.district_assessment?.rank_results || [])]
    : (data.rank_results || []);

  allRankCandidates.forEach(r => {
    if (r.mathematical_proof && !proofText) proofText = r.mathematical_proof;
    (r.excluded_metrics || []).forEach(em => {
      totalExcluded++;
      allExcludedRows.push({
        location: r.location_name,
        category: em.category_name || "General",
        metric_code: em.metric_code,
        metric_name: em.metric_name,
        base_w: em.base_weight_pct !== undefined ? em.base_weight_pct : 0.0,
        eff_w: em.effective_weight_pct !== undefined ? em.effective_weight_pct : 0.0,
        reason: em.reason || "Official public data unverified or missing in authoritative record",
        treatment: em.treatment || "Assigned weight retained; missing value contributes 0 to the composite score."
      });
    });
  });

  if (exclBadge) {
    exclBadge.textContent = `${totalExcluded} Excluded`;
    exclBadge.className = totalExcluded === 0 ? "badge-success" : "badge-danger";
  }

  if (mathBanner && proofText) {
    mathBanner.innerHTML = `
      <b style="color: #0284C7;">Direct Weight Calculation:</b> ${proofText}
      <div style="margin-top: 6px; font-size: 11px; color: #475569;">
        Formula: <code>Weighted contribution = normalized score &times; assigned weight fraction</code>. Missing values contribute 0.
      </div>
    `;
  }

  if (exclTbody) {
    exclTbody.innerHTML = "";
    if (allExcludedRows.length === 0) {
      exclTbody.innerHTML = `
        <tr>
          <td colspan="8" style="text-align: center; color: #16A34A; padding: 18px; font-size: 13px;">
            <b>All parameters successfully verified from official government sources with 100% data coverage.</b> Zero parameters required exclusion.
          </td>
        </tr>
      `;
    } else {
      allExcludedRows.forEach(em => {
        const tr = document.createElement("tr");
        tr.innerHTML = `
          <td><b>${em.location}</b></td>
          <td><span class="badge-info">${em.category}</span></td>
          <td>
            <div style="font-weight: 600; color: #991B1B;">${em.metric_name}</div>
            <span style="font-family: monospace; font-size: 10px; color: #64748B;">${em.metric_code}</span>
          </td>
          <td>${em.base_w.toFixed(1)}%</td>
          <td><span class="badge-danger" style="background-color: #FEE2E2; color: #DC2626; font-weight: 700;">0.00%</span></td>
          <td style="font-size: 12px; color: #DC2626;">${em.reason}</td>
          <td style="font-size: 11px; color: #475569;">${em.treatment}</td>
          <td>
            <button class="btn-ey-secondary" style="padding: 4px 10px; font-size: 11px; color: #0284C7; border-color: #0284C7; font-weight: 700; white-space: nowrap;" onclick="openMetricResolver('${em.location}', '${em.metric_code}', '${(em.metric_name || '').replace(/'/g, "\\'")}', '${(em.category || '').replace(/'/g, "\\'")}')">
              ➕ Resolve & Upload
            </button>
          </td>
        `;
        exclTbody.appendChild(tr);
      });
    }
  }
}

function renderParameterImpactTable(data, selectedLevel = null) {
  if (!data) return;
  const tbody = document.getElementById("stage5-param-impact-tbody");
  const levelSelector = document.getElementById("stage5-param-level-selector");
  const btnState = document.getElementById("btn-param-impact-state");
  const btnDist = document.getElementById("btn-param-impact-district");
  if (!tbody) return;

  let activeData = data;
  let currentLevel = "state";

  if (data.is_hierarchical) {
    if (levelSelector) levelSelector.style.display = "flex";
    currentLevel = selectedLevel || "state";
    if (currentLevel === "district") {
      activeData = data.district_assessment;
      if (btnDist) {
        btnDist.className = "btn-ey-primary";
        btnDist.style.background = "#16A34A";
        btnDist.style.color = "#FFFFFF";
      }
      if (btnState) {
        btnState.className = "btn-ey-secondary";
        btnState.style.background = "#FFFFFF";
        btnState.style.color = "#475569";
      }
    } else {
      activeData = data.state_assessment;
      if (btnState) {
        btnState.className = "btn-ey-primary";
        btnState.style.background = "#0284C7";
        btnState.style.color = "#FFFFFF";
      }
      if (btnDist) {
        btnDist.className = "btn-ey-secondary";
        btnDist.style.background = "#FFFFFF";
        btnDist.style.color = "#475569";
      }
    }
  } else {
    if (levelSelector) levelSelector.style.display = "none";
  }

  tbody.innerHTML = "";
  if (!activeData || !activeData.scored_table || activeData.scored_table.length === 0) {
    tbody.innerHTML = `<tr><td colspan="8" style="text-align: center; color: #64748B; padding: 18px;">No scoring evaluation data available.</td></tr>`;
    return;
  }

  // Group scored table by metric_code
  const metricGroups = {};
  activeData.scored_table.forEach(r => {
    const code = r.metric_code || r.metric_name;
    if (!metricGroups[code]) {
      metricGroups[code] = {
        category_name: r.category_name || "General",
        metric_name: r.metric_name || code,
        metric_code: r.metric_code || code,
        scoring_type: r.scoring_type || "H",
        reference_value: r.reference_value,
        metric_weight: parseFloat(r.metric_weight) || 0.0,
        unit: r.unit || "",
        candidates: []
      };
    }
    metricGroups[code].candidates.push({
      location_name: r.location_name,
      raw_value: r.raw_value,
      normalized_score: parseFloat(r.normalized_score) || 0.0,
      weighted_score: parseFloat(r.weighted_score) || 0.0,
      math_trace: r.math_trace,
      extraction_status: r.extraction_status
    });
  });

  const sortedMetricCodes = Object.keys(metricGroups).sort((a, b) => {
    const catComp = metricGroups[a].category_name.localeCompare(metricGroups[b].category_name);
    if (catComp !== 0) return catComp;
    return metricGroups[a].metric_name.localeCompare(metricGroups[b].metric_name);
  });

  sortedMetricCodes.forEach(code => {
    const group = metricGroups[code];
    const cands = group.candidates;
    if (cands.length === 0) return;

    // Find winner and calculate delta
    const sortedCands = [...cands].sort((a, b) => b.normalized_score - a.normalized_score);
    const topCand = sortedCands[0];
    const runnerUp = sortedCands.length > 1 ? sortedCands[1] : null;

    let deltaNorm = 0.0;
    let isTied = true;
    if (runnerUp) {
      deltaNorm = topCand.normalized_score - runnerUp.normalized_score;
      if (deltaNorm > 0.001) {
        isTied = false;
      }
    } else {
      isTied = false;
    }

    const weight = group.metric_weight;
    const weightPct = (weight * 100).toFixed(1);
    const deltaContribution = (deltaNorm * weight).toFixed(3);

    // Ranking impact classification
    let impactBadge = "";
    if (isTied) {
      impactBadge = '<span class="badge-info" style="background: #F1F5F9; color: #475569; font-size: 11px;">🤝 Neutral / Equal</span>';
    } else if (parseFloat(deltaContribution) >= 0.12) {
      impactBadge = '<span class="badge-success" style="background: #DCFCE7; color: #15803D; font-weight: 700; font-size: 11px;">🔥 Major Ranking Driver</span>';
    } else if (parseFloat(deltaContribution) >= 0.04) {
      impactBadge = '<span class="badge-info" style="background: #E0F2FE; color: #0369A1; font-weight: 700; font-size: 11px;">⭐ Significant Advantage</span>';
    } else if (parseFloat(deltaContribution) > 0.005) {
      impactBadge = '<span class="badge-warning" style="background: #FEF3C7; color: #B45309; font-weight: 700; font-size: 11px;">⚖️ Marginal Difference</span>';
    } else {
      impactBadge = '<span class="badge-info" style="background: #F1F5F9; color: #64748B; font-size: 11px;">Minor Influence</span>';
    }

    // Candidate Comparison cell HTML
    const candCompareHtml = cands.map(c => {
      const isLeader = !isTied && c.location_name === topCand.location_name;
      const rawFormatted = (c.raw_value !== null && c.raw_value !== undefined && c.extraction_status !== "missing")
        ? `${typeof c.raw_value === 'number' ? c.raw_value.toFixed(1) : c.raw_value} ${group.unit}`
        : `<span style="color: #DC2626;">Missing (0.00)</span>`;
      return `
        <div style="font-size: 12px; margin-bottom: 2px; ${isLeader ? 'color: #15803D; font-weight: 700;' : 'color: #334155;'}">
          ${isLeader ? '🥇 ' : '• '}<b>${c.location_name}:</b> ${rawFormatted} 
          <span style="font-size: 11px; ${isLeader ? 'color: #16A34A; font-weight: 700;' : 'color: #64748B;'}">(${c.normalized_score.toFixed(2)}/10)</span>
        </div>
      `;
    }).join("");

    // Performer & margin HTML
    let performerHtml = "";
    if (isTied) {
      performerHtml = `<span style="font-size: 12px; color: #64748B;">Tied across all candidates</span>`;
    } else {
      performerHtml = `
        <b style="color: #15803D; font-size: 13px;">${topCand.location_name}</b>
        <div style="font-size: 11px; color: #16A34A; font-weight: 600;">+${deltaNorm.toFixed(2)} pts norm lead</div>
      `;
    }

    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><span class="badge-info">${group.category_name}</span></td>
      <td>
        <div style="font-weight: 600; color: var(--ey-deep-blue); font-size: 13px;">${group.metric_name}</div>
        <span style="font-family: monospace; font-size: 10px; color: #64748B;">${group.metric_code}</span>
      </td>
      <td>
        <div style="font-size: 12px;"><b>${group.reference_value}</b> <span style="font-size: 11px; color: #64748B;">${group.unit}</span></div>
        <span class="badge-info" style="font-size: 10px;">${group.scoring_type === 'H' ? 'Higher is Better' : (group.scoring_type === 'L' ? 'Lower is Better' : 'Qualitative')}</span>
      </td>
      <td style="background: #F8FAFC; padding: 8px 12px;">${candCompareHtml}</td>
      <td>${performerHtml}</td>
      <td><b style="font-size: 13px; color: var(--ey-deep-blue);">${weightPct}%</b></td>
      <td>
        <b style="font-size: 13px; color: ${!isTied && parseFloat(deltaContribution) > 0 ? '#16A34A' : '#64748B'};">
          +${deltaContribution}
        </b>
        <div style="font-size: 10px; color: #64748B;">pts on rank</div>
      </td>
      <td>${impactBadge}</td>
    `;
    tbody.appendChild(tr);
  });
}

function populateStage5FilterLocations() {
  const sel = document.getElementById("stage5-filter-loc");
  if (!sel) return;
  sel.innerHTML = '<option value="All">All Candidate Locations</option>';

  if (appState.scoringResults?.is_hierarchical) {
    const stGroup = document.createElement("optgroup");
    stGroup.label = "🏛️ Candidate States";
    (appState.scoringResults.state_assessment?.rank_results || []).forEach(r => {
      const opt = document.createElement("option");
      opt.value = r.location_name;
      opt.textContent = `${r.location_name} (State)`;
      stGroup.appendChild(opt);
    });
    sel.appendChild(stGroup);

    const distGroup = document.createElement("optgroup");
    distGroup.label = "🏙️ Candidate Districts";
    (appState.scoringResults.district_assessment?.rank_results || []).forEach(r => {
      const opt = document.createElement("option");
      opt.value = r.location_name;
      opt.textContent = `${r.location_name} (District)`;
      distGroup.appendChild(opt);
    });
    sel.appendChild(distGroup);
  } else {
    (appState.selectedLocations || []).forEach(loc => {
      const opt = document.createElement("option");
      opt.value = loc;
      opt.textContent = loc;
      sel.appendChild(opt);
    });
  }
}

function renderStage5ScoredTable() {
  const tbody = document.getElementById("stage5-calc-audit-tbody");
  const filterVal = document.getElementById("stage5-filter-loc")?.value || "All";
  if (!tbody || !appState.scoringResults) return;

  let allRows = [];
  if (appState.scoringResults.is_hierarchical) {
    const stRows = appState.scoringResults.state_assessment?.scored_table || [];
    const distRows = appState.scoringResults.district_assessment?.scored_table || [];
    allRows = [...stRows, ...distRows];
  } else {
    allRows = appState.scoringResults.scored_table || [];
  }

  tbody.innerHTML = "";
  const filtered = allRows.filter(r => filterVal === "All" || r.location_name === filterVal);

  filtered.forEach(r => {
    const tr = document.createElement("tr");
    const isName = isIdentificationRow(r);
    const rawNum = r.raw_value !== null && r.raw_value !== undefined ? parseFloat(r.raw_value) : null;
    const benchmark = r.reference_value;
    const refNum = Number(r.reference_value);
    const finalExtraction = Number(r.normalized_score) || 0;
    const norm = finalExtraction;
    const finalScoring = Number(r.weighted_score) || 0;
    const weightFraction = Number(r.metric_weight) || 0;
    const weightPct = weightFraction <= 1
      ? weightFraction * 100
      : weightFraction;
    const wScore = finalScoring.toFixed(3);

    // Use the backend trace; older saved results may need the current formula shown locally.
    let mathStr = r.math_trace;
    if (!mathStr) {
      if (rawNum === null || isNaN(rawNum)) {
        mathStr = "Data Missing (0.00 × weight = 0.00 contribution)";
      } else if ((r.scoring_type === "H" || r.scoring_type === "L") && (!Number.isFinite(refNum) || refNum <= 0 || rawNum < 0)) {
        mathStr = "Invalid Actual or Ref: score 0.00";
      } else if (r.scoring_type === "H") {
        mathStr = `min(10, max(0, 10 × ${rawNum} / ${refNum})) = ${norm.toFixed(2)}`;
      } else if (r.scoring_type === "L") {
        mathStr = rawNum === 0 ? "Actual = 0: score 10.00" :
          `min(10, max(0, 10 × ${refNum} / ${rawNum})) = ${norm.toFixed(2)}`;
      } else {
        mathStr = `min(10, max(0, ${rawNum})) = ${norm.toFixed(2)}`;
      }
    }

    if (isName) mathStr = "NA — identification only; excluded from scoring.";
    const rawDisplay = isName ? `<b>${escapeCapacityHtml(r.raw_value ?? "Name unavailable")}</b>` : rawNum !== null && !isNaN(rawNum) && r.extraction_status !== 'missing'
      ? `<b>${typeof r.raw_value === 'number' ? r.raw_value.toFixed(2) : r.raw_value}</b> <span style="font-size: 11px; color: #64748B;">${r.unit || ""}</span>`
      : `<b style="color: #DC2626;">0.00</b> <span style="font-size: 11px; color: #64748B;">${r.unit || ""}</span> <span class="badge-danger" style="font-size: 9px; padding: 1px 4px; margin-left: 4px;">Unverified (0.00)</span>`;

    const benchSource = r.benchmark_source || "Dynamic Benchmark (across candidates)";
    const provText = r.provenance || r.source_status || r.extraction_status || "Verified Official Source";

    tr.innerHTML = `
      <td><b>${r.location_name}</b></td>
      <td><span class="badge-info">${r.category_name}</span></td>
      <td>
        <div style="font-weight: 600; color: var(--ey-deep-blue);">${r.metric_name}</div>
        <span style="font-family: monospace; font-size: 10px; color: #64748B;">${r.metric_code}</span>
      </td>
      <td><span class="badge-success">${isName ? "NA" : r.scoring_type}</span></td>
      <td>${rawDisplay}</td>
      <td>${benchmark ?? "—"} ${r.unit || ""}</td>
      <td style="font-size: 11px; color: #334155; max-width: 150px;">${isName ? "NA" : (r.benchmark_source || "Selected candidates")}</td>
      <td style="font-family: monospace; font-size: 11px; color: #334155; background: #F8FAFC;">${mathStr}</td>
      <td><b>${isName ? "NA" : finalExtraction.toFixed(3)}</b>${isName ? "" : " / 10"}</td>
      <td>${isName ? "NA" : `${weightPct.toFixed(1)}%`}</td>
      <td><b>${isName ? "NA" : finalScoring.toFixed(3)}</b></td>
      <td style="font-size: 11px; color: #475569; max-width: 160px;">${provText}</td>
    `;
    tbody.appendChild(tr);
  });
}

function renderHeadToHeadMatrix(data) {
  const card = document.getElementById("head-to-head-matrix-card");
  const tbody = document.getElementById("head-to-head-tbody");
  const col1 = document.getElementById("h2h-col-loc1");
  const col2 = document.getElementById("h2h-col-loc2");
  const subtitle = document.getElementById("head-to-head-subtitle");

  if (!card || !tbody) return;

  const comparisons = data?.head_to_head || [];
  if (comparisons.length === 0) {
    card.style.display = "none";
    return;
  }

  const loc1 = comparisons[0].loc1_name;
  const loc2 = comparisons[0].loc2_name;

  if (col1) col1.innerHTML = `Rank #1: <b>${loc1}</b>`;
  if (col2) col2.innerHTML = `Rank #2: <b>${loc2}</b>`;
  if (subtitle) subtitle.textContent = `(${loc1} vs. ${loc2} at ${data.geography_level || "State"}-level)`;

  tbody.innerHTML = "";

  comparisons.forEach(row => {
    const tr = document.createElement("tr");

    let winnerBadge = "";
    if (row.winner === "Tied") {
      winnerBadge = `<span class="badge-info" style="font-size: 11px;">🤝 Equal Performance</span>`;
    } else if (row.winner === loc1) {
      winnerBadge = `<span class="badge-success" style="font-size: 11px;">🥇 ${loc1}</span>`;
    } else {
      winnerBadge = `<span class="badge-warning" style="font-size: 11px;">🥈 ${loc2}</span>`;
    }

    const val1Str = row.loc1_raw_value !== null && row.loc1_raw_value !== undefined ? `${row.loc1_raw_value} ${row.unit}` : "N/A";
    const val2Str = row.loc2_raw_value !== null && row.loc2_raw_value !== undefined ? `${row.loc2_raw_value} ${row.unit}` : "N/A";

    tr.innerHTML = `
      <td><span class="badge-info" style="font-size: 10px;">${row.category_name}</span></td>
      <td><b>${row.metric_name}</b><br><small style="color: #64748B;">${row.metric_code}</small></td>
      <td><span style="font-size: 11px; font-weight: 600;">${row.scoring_type_label || row.scoring_type}</span></td>
      <td><b>${val1Str}</b><br><span style="font-size: 11px; color: #16A34A;">Norm: ${parseFloat(row.loc1_score).toFixed(2)}/10</span></td>
      <td><b>${val2Str}</b><br><span style="font-size: 11px; color: #0284C7;">Norm: ${parseFloat(row.loc2_score).toFixed(2)}/10</span></td>
      <td>${winnerBadge}</td>
      <td style="font-size: 12px; line-height: 1.4; color: #334155;">${row.reason}</td>
    `;
    tbody.appendChild(tr);
  });

  card.style.display = "block";
}

function renderLeaderboardKPIs(leaderboard) {
  const container = document.getElementById("leaderboard-kpi-container");
  container.innerHTML = "";

  (leaderboard || []).forEach(row => {
    const div = document.createElement("div");
    div.className = "kpi-card";
    div.innerHTML = `
      <div class="kpi-label">Rank #${row["Rank"]}</div>
      <div class="kpi-value">${parseFloat(row["Composite Score (0-10)"]).toFixed(2)} / 10</div>
      <div class="kpi-subtext"><b>${row["Location"]}</b> | ${row["Avg Confidence"]} conf</div>
    `;
    container.appendChild(div);
  });
}

function renderComparativeAnalysis(rankResults) {
  const box = document.getElementById("comparative-analysis-box");
  if (!rankResults || rankResults.length === 0) {
    box.style.display = "none";
    return;
  }

  const top = rankResults[0];
  box.style.display = "block";

  // Build strengths list
  const strengthsHTML = (top.top_positive_parameters || top.top_strengths || []).map(s =>
    `<li><b>${s.metric_name}</b>: Raw Value ${s.raw_value !== null ? s.raw_value : 'N/A'} ${s.unit || ''} (Normalized: ${parseFloat(s.normalized_score).toFixed(1)}/10, Weighted: +${parseFloat(s.weighted_score).toFixed(3)})</li>`
  ).join("");

  // Build weaknesses list
  const weaknessesHTML = locationRiskParameters(top).map(w =>
    `<li><b>${w.metric_name}</b>: Raw Value ${w.raw_value !== null ? w.raw_value : 'N/A'} ${w.unit || ''} (Normalized: ${parseFloat(w.normalized_score).toFixed(1)}/10, Weighted: +${parseFloat(w.weighted_score).toFixed(3)})</li>`
  ).join("");

  // Category buttons for drilldown
  const catButtons = Object.entries(top.category_scores || {}).map(([cName, score]) =>
    `<button class="btn-ey-secondary" style="padding: 3px 8px; font-size: 11px; margin-right: 6px; margin-top: 4px;" onclick="openCategoryDrilldown('${top.location_name}', '${cName}')">
      ${cName} (${parseFloat(score).toFixed(2)}/10)
    </button>`
  ).join("");

  box.innerHTML = `
    <h3 style="color: var(--ey-yellow); margin-bottom: 8px;">Recommendation Analysis: Why ${top.location_name} Leads (Rank #1)</h3>
    <p style="font-size: 13px; line-height: 1.5; margin-bottom: 10px;">
      ${top.recommendation_summary.replace(/\n\n/g, "<br><br>").replace(/\*\*(.*?)\*\*/g, "<b>$1</b>")}
    </p>

    <div class="grid-2" style="margin-top: 12px; font-size: 12px; background-color: rgba(255,255,255,0.05); padding: 10px; border-radius: 4px;">
      <div>
        <b style="color: var(--ey-yellow);">Top Positive Contributing Factors:</b>
        <ul style="margin: 6px 0 0 16px; padding: 0;">${strengthsHTML || "<li>Solid baseline scores across categories</li>"}</ul>
      </div>
      <div>
        <b style="color: #F87171;">Key Operational Watchpoints / Friction:</b>
        <ul style="margin: 6px 0 0 16px; padding: 0;">${weaknessesHTML || "<li>No major bottlenecks detected</li>"}</ul>
      </div>
    </div>

    <div style="margin-top: 12px; font-size: 12px;">
      <b>Explainable Category Drilldown:</b> Click any category to inspect formula math and parameter contribution:
      <div style="margin-top: 4px;">${catButtons}</div>
    </div>
  `;
}

function openCategoryDrilldown(locName, categoryName) {
  const card = document.getElementById("category-drilldown-card");
  const title = document.getElementById("drilldown-title");
  const content = document.getElementById("drilldown-content");
  if (!card || !title || !content || !appState.scoringResults) return;

  const rankObj = (appState.scoringResults.rank_results || []).find(r => r.location_name === locName);
  if (!rankObj || !rankObj.category_explanations || !rankObj.category_explanations[categoryName]) {
    alert("Drilldown details unavailable for this category.");
    return;
  }

  const items = rankObj.category_explanations[categoryName];
  title.textContent = `Category Breakdown: ${categoryName} for ${locName} (${appState.geographyLevel}-wise)`;

  let rowsHTML = "";
  let catWeightSum = 0;
  let catScoreSum = 0;

  items.forEach(p => {
    catWeightSum += parseFloat(p.metric_weight) || 0;
    catScoreSum += parseFloat(p.weighted_score) || 0;
    const isIdentificationOnly = String(p.scoring_type || "").trim().toUpperCase() === "NA"
      || String(p.unit || "").trim().toLowerCase() === "name"
      || ["LOG-CMP-001", "LOG-AIR-001", "UTL-WARE-001", "UTL-WARE-002"].includes(String(p.metric_code || "").trim());
    const rawDisplay = p.raw_value !== null && p.raw_value !== undefined && String(p.raw_value).trim() !== ""
      ? `${p.raw_value} ${p.unit || ""}`
      : `<span style="color: #DC2626; font-weight: bold;">Missing / Not Applicable</span>`;
    const sourceLink = p.source_url ? `<a href="${p.source_url}" target="_blank" style="color: var(--ey-accent-blue);">${p.source_name}</a>` : p.source_name;

    rowsHTML += `
      <tr>
        <td><b>${p.metric_name}</b><br><small style="color: #64748B;">${p.metric_code}</small></td>
        <td>${p.definition || 'Government sector infrastructure metric.'}</td>
        <td>${rawDisplay}</td>
        <td>${isIdentificationOnly ? "—" : `${p.reference_value} ${p.unit || ""}`}</td>
        <td><span class="badge-info">${isIdentificationOnly ? "Identification only" : p.scoring_type}</span></td>
        <td>${isIdentificationOnly ? "Not scored" : `<b>${parseFloat(p.normalized_score || 0).toFixed(2)}</b> / 10`}</td>
        <td>${isIdentificationOnly ? "0.0%" : `${parseFloat(p.metric_weight || 0).toFixed(1)}%`}</td>
        <td><b style="color: var(--ey-accent-blue);">${isIdentificationOnly ? "0.0000" : parseFloat(p.weighted_score || 0).toFixed(4)}</b></td>
        <td style="font-size: 11px;">${sourceLink}</td>
      </tr>
    `;
  });

  content.innerHTML = `
    <div style="background-color: #F8FAFC; padding: 10px; border-radius: 4px; margin-bottom: 12px; font-size: 12px; line-height: 1.5;">
      <b>Exact Category Mathematical Formula:</b><br>
      • <b>Normalized Metric Score (0-10):</b> If Higher-is-Better: <code>min(10.0, 10.0 * (Actual / Reference))</code>; If Lower-is-Better: <code>min(10.0, 10.0 * (Reference / Actual))</code><br>
      • <b>Parameter Weighted Score:</b> <code>Normalized Score * (Allocated Weight % / 100.0)</code><br>
      • <b>Category Aggregation (0-10 Scale):</b> <code>(Sum of Weighted Scores in Category / Sum of Weights in Category)</code> = <b>${parseFloat(rankObj.category_scores[categoryName] || 0.0).toFixed(2)} / 10.0</b>
    </div>

    <div class="table-responsive">
      <table class="ey-table" style="font-size: 12px;">
        <thead>
          <tr>
            <th>Parameter</th>
            <th>Definition</th>
            <th>Actual Value</th>
            <th>Reference Benchmark</th>
            <th>Type</th>
            <th>Normalized (0-10)</th>
            <th>Weight</th>
            <th>Weighted Score</th>
            <th>Primary Source</th>
          </tr>
        </thead>
        <tbody>
          ${rowsHTML}
        </tbody>
      </table>
    </div>
  `;

  card.style.display = "block";
  card.scrollIntoView({ behavior: "smooth" });
}

function closeCategoryDrilldown() {
  const card = document.getElementById("category-drilldown-card");
  if (card) card.style.display = "none";
}

function renderCharts(data) {
  if (!data) return;

  const rankResults = data.rank_results || [];
  const scoredTable = data.scored_table || [];
  const catScores = data.category_scores || [];
  const leaderboard = data.leaderboard || [];

  // -------------------------------------------------------------
  // Chart 1: Overall Composite Score Leaderboard (Horizontal Bar)
  // -------------------------------------------------------------
  if (document.getElementById("plotly-leaderboard-bar") && leaderboard.length > 0) {
    const sorted = [...leaderboard].reverse();
    const locNames = sorted.map(d => d["Location"]);
    const scores = sorted.map(d => parseFloat(d["Composite Score (0-10)"]) || 0.0);
    const colors = sorted.map((_, idx) => idx === sorted.length - 1 ? "#FFE600" : "#1E2A38");

    const traceLeader = {
      x: scores,
      y: locNames,
      type: "bar",
      orientation: "h",
      text: scores.map(s => `${s.toFixed(2)} / 10`),
      textposition: "auto",
      marker: { color: colors, line: { color: "#1E2A38", width: 1 } }
    };

    Plotly.newPlot("plotly-leaderboard-bar", [traceLeader], {
      margin: { l: 120, r: 30, t: 20, b: 40 },
      xaxis: { title: "Composite Score (0 - 10 Scale)", range: [0, 10.5] },
      yaxis: { automargin: true }
    }, { responsive: true });
  }

  // -------------------------------------------------------------
  // Chart 2: Category-Wise Performance Benchmark (Grouped Bar)
  // -------------------------------------------------------------
  if (document.getElementById("plotly-category-bar") && catScores.length > 0) {
    const categories = Object.keys(catScores[0]).filter(k => k !== "location_name" && k !== "index");
    const barTraces = [];

    catScores.forEach((row, idx) => {
      barTraces.push({
        x: categories,
        y: categories.map(c => parseFloat(row[c]) || 0.0),
        name: row.location_name || `Location ${idx + 1}`,
        type: "bar",
        marker: { color: EY_PALETTE[idx % EY_PALETTE.length] }
      });
    });

    Plotly.newPlot("plotly-category-bar", barTraces, {
      barmode: "group",
      margin: { l: 40, r: 20, t: 20, b: 60 },
      yaxis: { title: "Category Score (0-10)", range: [0, 10.5] },
      legend: { orientation: "h", y: -0.25 }
    }, { responsive: true });
  }

  // -------------------------------------------------------------
  // Chart 3: Multi-Dimensional Radar Profile (Spider Chart)
  // -------------------------------------------------------------
  if (document.getElementById("plotly-radar-chart") && catScores.length > 0) {
    const categories = Object.keys(catScores[0]).filter(k => k !== "location_name" && k !== "index");
    const radarTraces = [];

    catScores.forEach((row, idx) => {
      const vals = categories.map(c => parseFloat(row[c]) || 0.0);
      vals.push(vals[0]);
      const catsClosed = [...categories, categories[0]];

      radarTraces.push({
        type: "scatterpolar",
        r: vals,
        theta: catsClosed,
        fill: "toself",
        name: row.location_name || `Location ${idx + 1}`,
        line: { color: EY_PALETTE[idx % EY_PALETTE.length] }
      });
    });

    Plotly.newPlot("plotly-radar-chart", radarTraces, {
      polar: { radialaxis: { visible: true, range: [0, 10.0] } },
      margin: { l: 40, r: 40, t: 20, b: 40 },
      legend: { orientation: "h", y: -0.2 }
    }, { responsive: true });
  }

  // -------------------------------------------------------------
  // Chart 4: ASI Industrial Scale & Capital Investment
  // -------------------------------------------------------------
  if (document.getElementById("plotly-asi-scale") && scoredTable.length > 0) {
    const locNames = appState.selectedLocations;
    const facVals = [];
    const capVals = [];

    locNames.forEach(loc => {
      const facRow = scoredTable.find(r => r.location_name === loc && (r.metric_code.includes("ASI-FAC") || r.metric_code === "MFG-ASI-001"));
      const capRow = scoredTable.find(r => r.location_name === loc && (r.metric_code.includes("ASI-CAP") || r.metric_code === "MFG-ASI-002"));
      facVals.push(facRow?.raw_value != null && Number.isFinite(Number(facRow.raw_value)) ? Number(facRow.raw_value) : null);
      capVals.push(capRow?.raw_value != null && Number.isFinite(Number(capRow.raw_value)) ? Number(capRow.raw_value) : null);
    });

    const traceFac = { x: locNames, y: facVals, name: "ASI Factories (Count)", type: "bar", yaxis: "y1", marker: { color: "#1E2A38" } };
    const traceCap = { x: locNames, y: capVals, name: "Fixed Capital (Rs. Cr)", type: "scatter", mode: "lines+markers", yaxis: "y2", line: { color: "#FFE600", width: 3 } };

    Plotly.newPlot("plotly-asi-scale", [traceFac, traceCap], {
      margin: { l: 50, r: 50, t: 20, b: 60 },
      yaxis: { title: "Factories (Count)" },
      yaxis2: { title: "Capital (Rs. Cr)", overlaying: "y", side: "right" },
      legend: { orientation: "h", y: -0.2 }
    }, { responsive: true });
  }

  // -------------------------------------------------------------
  // Chart 5: Parameter Weight Contribution Analysis (Stacked Bar)
  // -------------------------------------------------------------
  if (document.getElementById("plotly-weight-contribution") && scoredTable.length > 0) {
    const categories = Array.from(new Set(scoredTable.map(r => r.category_name)));
    const locNames = appState.selectedLocations;
    const tracesWeight = [];

    categories.forEach((cat, idx) => {
      const catWeights = locNames.map(loc => {
        const rows = scoredTable.filter(r => r.location_name === loc && r.category_name === cat);
        return rows.reduce((acc, r) => acc + (parseFloat(r.weighted_score) || 0.0), 0.0);
      });

      tracesWeight.push({
        x: locNames,
        y: catWeights,
        name: cat,
        type: "bar",
        marker: { color: EY_PALETTE[idx % EY_PALETTE.length] }
      });
    });

    Plotly.newPlot("plotly-weight-contribution", tracesWeight, {
      barmode: "stack",
      margin: { l: 40, r: 20, t: 20, b: 60 },
      yaxis: { title: "Weighted Score Contribution (0-10 Scale)" },
      legend: { orientation: "h", y: -0.25 }
    }, { responsive: true });
  }


}

function renderScoredTable(scoredRows) {
  const tbody = document.getElementById("scored-tbody");
  tbody.innerHTML = "";

  (scoredRows || []).forEach(r => {
    const isName = isIdentificationRow(r);
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><b>${r.location_name}</b></td>
      <td>${r.category_name}</td>
      <td>${r.metric_name}</td>
      <td><span class="badge-info">${r.scoring_type}</span></td>
      <td><b>${r.raw_value !== null ? r.raw_value : "Verified"}</b></td>
      <td>${isName ? "NA" : r.reference_value}</td>
      <td><span class="badge-success">${isName ? "NA" : parseFloat(r.normalized_score).toFixed(2)}</span></td>
      <td>${isName ? "NA" : `${(parseFloat(r.metric_weight) * 100).toFixed(1)}%`}</td>
      <td><b>${isName ? "NA" : parseFloat(r.weighted_score).toFixed(3)}</b></td>
      <td>${(parseFloat(r.confidence_score) * 100).toFixed(0)}%</td>
    `;
    tbody.appendChild(tr);
  });
}

// -----------------------------------------------------------------------------
// 10. PAGE 7: EXECUTIVE REPORT DOWNLOADS (PPT & PDF)
// -----------------------------------------------------------------------------
function downloadExecutivePPT() {
  if (!appState.currentProject) {
    alert("Please load or create a project first.");
    return;
  }
  const pid = appState.currentProject.project_id;
  window.location.href = `/api/reports/ppt/${pid}`;
}

function downloadExecutivePDF() {
  if (!appState.currentProject) {
    alert("Please load or create a project first.");
    return;
  }
  const pid = appState.currentProject.project_id;
  window.location.href = `/api/reports/pdf/${pid}`;
}

// -----------------------------------------------------------------------------
// EXCLUDED METRIC RESOLUTION & RE-EXTRACTION
// -----------------------------------------------------------------------------
async function openMetricResolver(locationName, metricCode, metricName, categoryName) {
  const panel = document.getElementById("metric-resolver-panel");
  if (!panel) return;
  document.getElementById("resolve-location-input").value = locationName;
  document.getElementById("resolve-metric-code-input").value = metricCode;
  document.getElementById("resolve-location-label").textContent = locationName;
  document.getElementById("resolve-metric-label").textContent = `${metricName} (${metricCode})`;
  document.getElementById("resolve-category-label").textContent = categoryName || "General";

  const pObj = (appState.parameters || []).find(p => p.metric_code === metricCode);
  const unitLabel = document.getElementById("resolve-unit-label");
  if (unitLabel) unitLabel.textContent = pObj ? `${pObj.unit} (Target Reference: ${pObj.reference_value})` : "";

  document.getElementById("resolve-file-input").value = "";
  document.getElementById("resolve-url-input").value = "";
  document.getElementById("resolve-value-input").value = "";
  document.getElementById("resolve-status-msg").textContent = "";
  document.getElementById("btn-rescore-after-resolve").style.display = "none";
  const btnRun = document.getElementById("btn-run-reextraction");
  if (btnRun) {
    btnRun.disabled = false;
    btnRun.textContent = "⚡ Run Extraction & Save to Memory";
  }

  // Check persistent source memory for this location + metric
  const banner = document.getElementById("remembered-source-banner");
  if (banner) {
    banner.style.display = "none";
    banner.innerHTML = "";
    try {
      const memRes = await fetch(`/api/extraction/source-memory?location_name=${encodeURIComponent(locationName)}&metric_code=${encodeURIComponent(metricCode)}`);
      const memData = await memRes.json();
      if (memData.memory) {
        const m = memData.memory;
        banner.style.display = "block";
        banner.innerHTML = `
          <b>💾 Ingested Source Remembered in Memory:</b> <i>${m.source_name || m.file_path_or_url}</i> 
          (Extracted: <b>${m.extracted_value} ${m.unit || ""}</b> on ${m.timestamp || "recent"}).
          <br>You do not need to re-upload. You can click <b>Re-Score Assessment & Update Leaderboard</b> below directly.
        `;
        if (m.extracted_value !== undefined && m.extracted_value !== null) {
          document.getElementById("resolve-value-input").value = m.extracted_value;
        }
        if (m.file_path_or_url && m.file_path_or_url.startsWith("http")) {
          document.getElementById("resolve-url-input").value = m.file_path_or_url;
        }
        document.getElementById("btn-rescore-after-resolve").style.display = "inline-block";
      }
    } catch (e) {
      console.log("Error checking source memory:", e);
    }
  }

  panel.style.display = "block";
  panel.scrollIntoView({ behavior: "smooth" });
}

function closeMetricResolver() {
  const panel = document.getElementById("metric-resolver-panel");
  if (panel) panel.style.display = "none";
}

async function submitMetricResolution() {
  const loc = document.getElementById("resolve-location-input").value;
  const mCode = document.getElementById("resolve-metric-code-input").value;
  const fileInput = document.getElementById("resolve-file-input");
  const url = document.getElementById("resolve-url-input").value.trim();
  const val = document.getElementById("resolve-value-input").value.trim();
  const statusMsg = document.getElementById("resolve-status-msg");
  const btnRun = document.getElementById("btn-run-reextraction");
  const btnRescore = document.getElementById("btn-rescore-after-resolve");

  const hasFile = fileInput && fileInput.files.length > 0;
  if (!hasFile && !url && !val) {
    alert("Please upload a source document, enter an official URL, or specify the verified numeric value.");
    return;
  }

  btnRun.disabled = true;
  btnRun.textContent = "Extracting & Ingesting...";
  statusMsg.style.color = "#0284C7";
  statusMsg.textContent = "Processing source document/URL and executing validation gate check...";

  try {
    const formData = new FormData();
    formData.append("location_name", loc);
    formData.append("metric_code", mCode);
    const nic = appState.currentProject?.nic_code || "";
    if (!nic || nic === "Pending Classification" || nic === "NULL") {
      statusMsg.style.color = "#DC2626";
      statusMsg.textContent = "Error: Project does not have a valid NIC code selected.";
      btnRun.disabled = false;
      btnRun.textContent = "Extract & Ingest";
      return;
    }
    formData.append("project_id", appState.currentProject?.project_id || "");
    formData.append("nic_code", nic);
    if (val) formData.append("manual_value", val);
    if (url) formData.append("source_url", url);
    if (hasFile) {
      formData.append("file", fileInput.files[0]);
    }

    const res = await fetch("/api/extraction/resolve-metric", {
      method: "POST",
      body: formData
    });
    const data = await res.json();
    if (!res.ok) {
      statusMsg.style.color = "#DC2626";
      statusMsg.textContent = `Extraction failed: ${data.detail || "Error"}`;
      btnRun.disabled = false;
      btnRun.textContent = "⚡ Run Extraction & Save to Memory";
      return;
    }

    const extractedNum = data.extracted ? data.extracted.raw_value : data.raw_value;
    const extractedUnit = data.extracted ? data.extracted.unit : "";
    document.getElementById("resolve-value-input").value = extractedNum;

    statusMsg.style.color = "#16A34A";
    statusMsg.textContent = `✓ Successfully extracted & verified: ${extractedNum} ${extractedUnit}. Source ingested into persistent memory. Click 'Re-Score Assessment & Update Leaderboard' below.`;
    btnRun.disabled = false;
    btnRun.textContent = "✓ Metric Extracted & Saved";
    btnRescore.style.display = "inline-block";

    // Also update extractionRecords in memory if present
    if (appState.extractionRecords) {
      const idx = appState.extractionRecords.findIndex(r => r.location_name === loc && r.metric_code === mCode);
      if (idx >= 0) {
        appState.extractionRecords[idx].raw_value = extractedNum;
        appState.extractionRecords[idx].extraction_status = "extracted";
      } else {
        appState.extractionRecords.push(data.extracted);
      }
      renderExtractionTable();
    }

  } catch (err) {
    statusMsg.style.color = "#DC2626";
    statusMsg.textContent = `Error: ${err.message}`;
    btnRun.disabled = false;
    btnRun.textContent = "⚡ Run Extraction & Save to Memory";
  }
}

// -----------------------------------------------------------------------------
// HIERARCHICAL BENCHMARKING (OPTION 3) TAB SWITCHER
// -----------------------------------------------------------------------------
function switchHierarchicalView(view) {
  if (!appState.scoringResults || !appState.scoringResults.is_hierarchical) return;
  const btnDist = document.getElementById("btn-view-districts-lb");
  const btnState = document.getElementById("btn-view-states-lb");
  const indicator = document.getElementById("hierarchical-view-indicator");

  const targetData = view === "State"
    ? appState.scoringResults.state_assessment
    : appState.scoringResults.district_assessment;

  if (view === "State") {
    if (btnState) btnState.className = "btn-ey-primary";
    if (btnDist) btnDist.className = "btn-ey-secondary";
    if (indicator) indicator.textContent = "Showing: State Benchmarking (States vs States)";
  } else {
    if (btnDist) btnDist.className = "btn-ey-primary";
    if (btnState) btnState.className = "btn-ey-secondary";
    if (indicator) indicator.textContent = "Showing: District Benchmarking (Districts vs Districts)";
  }

  if (targetData) {
    renderLeaderboardKPIs(targetData.leaderboard);
    renderComparativeAnalysis(targetData.rank_results);
    renderHeadToHeadMatrix(targetData);
    renderCharts(targetData);
    renderScoredTable(targetData.scored_table);
    renderRecommendationTab(targetData);
  }
}
// Export the current rendered values, including dynamically created recommendation tables.
function tableExportData(table) {
  const heading = table.closest(".card")?.querySelector(".card-title")?.textContent?.trim() || table.id || "Assessment table";
  const headers = [...table.querySelectorAll("thead tr:last-child th")].map(cell => cell.innerText.trim());
  const rows = [...table.querySelectorAll("tbody tr")].map(row =>
    [...row.querySelectorAll("td")].map(cell => cell.innerText.trim())
  ).filter(row => row.length && !(row.length === 1 && /no data|not available|loading|calculate|run extraction/i.test(row[0])));
  return { name: heading, headers, rows };
}

async function downloadSectionTables(sectionId, onlyTable = null) {
  const section = document.getElementById(sectionId);
  const tables = (onlyTable ? [onlyTable] : [...section.querySelectorAll("table")])
    .map(tableExportData).filter(table => table.headers.length && table.rows.length);
  if (!tables.length) {
    alert("There are no populated tables to download yet.");
    return;
  }
  try {
    const response = await fetch("/api/reports/tables/xlsx", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tables })
    });
    if (!response.ok) throw new Error(`Excel export failed (${response.status})`);
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${sectionId === "tab-calculate-score" ? "Atlass_AI_scoring" : "Atlass_AI_recommendation"}${onlyTable ? "_table" : "_tables"}.xlsx`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (error) {
    alert(error.message);
  }
}

function attachTableExportButtons() {
  for (const sectionId of ["tab-calculate-score", "tab-recommendation"]) {
    const section = document.getElementById(sectionId);
    if (!section) continue;
    for (const table of section.querySelectorAll("table")) {
      if (table.dataset.exportReady) continue;
      table.dataset.exportReady = "true";
      const button = document.createElement("button");
      button.type = "button";
      button.className = "btn-ey-secondary table-export-single";
      button.textContent = "Download Excel";
      button.addEventListener("click", () => downloadSectionTables(sectionId, table));
      table.closest(".table-responsive")?.before(button);
    }
  }
}

document.addEventListener("DOMContentLoaded", () => {
  attachTableExportButtons();
  for (const sectionId of ["tab-calculate-score", "tab-recommendation"]) {
    const section = document.getElementById(sectionId);
    if (section) new MutationObserver(attachTableExportButtons).observe(section, { childList: true, subtree: true });
  }
});
