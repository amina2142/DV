// PyBI Studio: app shell (navigation + theme). Page content is added in later sessions.
// Each page registers itself in PAGES; the shell only draws the nav and swaps pages.
// A page with a `render` function is drawn by it; the others show a placeholder.
import { api, count } from "./api.js";
import { renderImport } from "./import.js";
import { renderCleaning } from "./cleaning.js";
import { renderExplorer } from "./explorer.js";
import { renderVisualization } from "./visualization.js";
import { renderDashboard } from "./dashboard.js";
import { renderReport } from "./report.js";
import { renderML } from "./ml.js";

const PAGES = [
  { id: "import", render: renderImport,        label: "Data Import",             subtitle: "Load a CSV or Excel (.xlsx) file. Column types are detected and can be corrected.",
    icon: '<path d="M12 16V4M7 9l5-5 5 5M4 20h16"/>' },
  { id: "cleaning", render: renderCleaning,      label: "Data Cleaning",           subtitle: "Check data quality and prepare the data for analysis.",
    icon: '<path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/>' },
  { id: "explorer", render: renderExplorer,      label: "Data Explorer",           subtitle: "Browse the table and see statistics for each column.",
    icon: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18M9 10v10"/>' },
  { id: "visualization", render: renderVisualization, label: "Visualization",     subtitle: "Describe a chart in words or build one step by step.",
    icon: '<path d="M6 20V11M12 20V5M18 20v-6"/>' },
  { id: "dashboard", render: renderDashboard,   label: "Dashboard & KPIs",        subtitle: "Filter the data and see key indicators and charts together.",
    icon: '<rect x="3" y="3" width="7" height="9" rx="1"/><rect x="14" y="3" width="7" height="5" rx="1"/><rect x="14" y="12" width="7" height="9" rx="1"/><rect x="3" y="16" width="7" height="5" rx="1"/>' },
  { id: "report", render: renderReport,         label: "Report Builder",          subtitle: "Arrange charts into a report you can save, reload and export.",
    icon: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h6"/>' },
  { id: "ml", render: renderML,         label: "Machine Learning Studio", subtitle: "Train a simple model and understand its results.",
    icon: '<circle cx="6" cy="6" r="2"/><circle cx="18" cy="6" r="2"/><circle cx="12" cy="18" r="2"/><path d="M6 8c0 5 6 4 6 8M18 8c0 5-6 4-6 8"/>' },
];

// ---- theme (remembered in the browser; storage can fail, so wrap in try/catch) ----
function setTheme(theme) {
  document.documentElement.setAttribute("data-theme", theme);
  document.getElementById("theme-dark").setAttribute("aria-pressed", String(theme === "dark"));
  document.getElementById("theme-light").setAttribute("aria-pressed", String(theme === "light"));
  try { localStorage.setItem("pybi-theme", theme); } catch (e) { /* ignore */ }
  document.dispatchEvent(new Event("pybi-theme"));   // charts are drawn for one theme, so they redraw
}

function initTheme() {
  let saved = "dark";
  try { saved = localStorage.getItem("pybi-theme") || "dark"; } catch (e) { /* ignore */ }
  setTheme(saved === "light" ? "light" : "dark");
  document.getElementById("theme-dark").addEventListener("click", () => setTheme("dark"));
  document.getElementById("theme-light").addEventListener("click", () => setTheme("light"));
}

// ---- navigation ----
function drawNav(activeId) {
  const nav = document.getElementById("nav");
  nav.innerHTML = PAGES.map(p => `
    <a href="#${p.id}" class="${p.id === activeId ? "active" : ""}" ${p.id === activeId ? 'aria-current="page"' : ""}>
      <svg viewBox="0 0 24 24" aria-hidden="true">${p.icon}</svg><span>${p.label}</span>
    </a>`).join("");
}

// ---- dataset info (shared by the pages) ----
const state = { info: { loaded: false } };

function navigate(id) { location.hash = id; }

/** Ask the server which dataset is loaded and update the "Current dataset" box. */
async function refreshInfo() {
  try { state.info = await api("/api/data/info"); } catch (e) { state.info = { loaded: false }; }
  const i = state.info;
  document.getElementById("ds-name").textContent = i.loaded ? i.name : "No dataset loaded";
  document.getElementById("ds-size").textContent = i.loaded ? `${count(i.rows)} rows · ${i.columns} columns` : "Load a file to begin";
  return i;
}

let drawing = 0;   // lets a newer page request cancel an older one that is still loading
async function showPage(id) {
  const page = PAGES.find(p => p.id === id) || PAGES[0];   // unknown hash -> Data Import
  const mine = ++drawing;
  drawNav(page.id);
  document.title = page.label + " · PyBI Studio";
  const main = document.getElementById("main");
  if (!page.render) {
    main.innerHTML = `
      <div class="page-head"><h1>${page.label}</h1><p>${page.subtitle}</p></div>
      <div class="placeholder">This page is built in a later session.</div>`;
    refreshInfo();
    return;
  }
  await refreshInfo();
  try {
    const content = await page.render({ navigate, refreshInfo, state });
    if (mine === drawing) main.replaceChildren(content);
  } catch (err) {
    if (mine !== drawing) return;
    main.innerHTML = '<div class="card" role="alert"></div>';
    main.firstChild.textContent = err.message;
  }
}

window.addEventListener("hashchange", () => showPage(location.hash.slice(1)));
document.addEventListener("DOMContentLoaded", () => {
  initTheme();
  showPage(location.hash.slice(1));   // app opens on Data Import (first page)
});
