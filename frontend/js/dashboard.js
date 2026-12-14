// Dashboard & KPIs page: filter bar, six key indicators for one numeric column,
// and the report charts (drawn from the filtered rows).
import { api, query, h, count, stat, noticeBox, emptyState, TYPE_LABELS } from "./api.js";
import { draft, theme, onThemeChange, plotChart, iconButton } from "./charts-ui.js";
import { saveReport, exportHtml } from "./report-actions.js";

const KPI_LABELS = [["count", "Count", "Values that are not missing"], ["sum", "Sum"], ["mean", "Mean"],
  ["min", "Minimum"], ["max", "Maximum"], ["std", "Standard deviation"]];

export async function renderDashboard({ navigate, state }) {
  /** Run a download; show its error message on the page instead of throwing. */
  async function guard(fn) {
    try { errorBox.replaceChildren(); await fn(); }
    catch (err) { errorBox.replaceChildren(noticeBox("error", err.message)); }
  }

  const head = h("div", { class: "page-head split" },
    h("div", {}, h("h1", {}, "Dashboard & KPIs"),
      h("p", {}, "Filter the data and see key indicators and charts together.")),
    h("div", { class: "head-actions" },
      h("button", { type: "button", class: "btn", disabled: !state.info.loaded, onclick: () => guard(saveReport) }, "Save report (JSON)"),
      h("button", { type: "button", class: "btn", disabled: !state.info.loaded, onclick: () => guard(() => exportHtml(apiFilters())) }, "Export dashboard (HTML)")));
  const page = (...kids) => h("div", { style: "display:flex;flex-direction:column;gap:24px" }, head, ...kids);
  if (!state.info.loaded) return page(emptyState(navigate));

  const options = await api("/api/filters/options");
  const byName = Object.fromEntries(options.map((o) => [o.name, o]));
  const numeric = options.filter((o) => o.type === "numeric");

  // ---- filter state: one entry per filter control on screen ----
  const active = [];                                 // {column, values:Set, min:"", max:""}
  const addFilter = (name) => { if (!active.some((f) => f.column === name)) active.push({ column: name, values: new Set(), min: "", max: "" }); };

  // Start with up to three useful controls (one category, one number, one date) so the bar is not empty.
  const firstCat = options.find((o) => o.type === "categorical" && o.unique >= 2 && o.unique <= 12) || options.find((o) => o.type === "boolean");
  const firstNum = numeric.find((o) => o.min !== null && o.min < o.max);
  const firstDate = options.find((o) => o.type === "datetime" && o.min && o.min < o.max);
  [firstCat, firstNum, firstDate].filter(Boolean).forEach((o) => addFilter(o.name));

  /** The filters in the form the server understands (analytics.apply_filters). Unset controls send nothing. */
  function apiFilters() {
    const out = [];
    for (const f of active) {
      const type = byName[f.column].type;
      if (type === "categorical" || type === "boolean") {
        if (f.values.size) out.push({ column: f.column, values: [...f.values] });
      } else {
        const rule = { column: f.column };
        if (f.min !== "") rule.min = f.min;
        if (f.max !== "") rule.max = f.max;
        if (rule.min !== undefined || rule.max !== undefined) out.push(rule);
      }
    }
    return out;
  }

  // ---- filter bar ----
  const controlsBox = h("div", { class: "filter-controls" });
  const countText = h("span", { class: "muted" }, "");
  const exportLink = h("a", { class: "btn", href: "#", download: "" }, "Export filtered CSV");
  const addSelect = h("select", { class: "input", id: "add-filter", "aria-label": "Add a filter",
    onchange: (e) => { if (e.target.value) { addFilter(e.target.value); drawControls(); refresh(0); } e.target.value = ""; } });

  function drawAddSelect() {
    const free = options.filter((o) => !active.some((f) => f.column === o.name));
    addSelect.replaceChildren(h("option", { value: "" }, "Add filter…"),
      ...free.map((o) => h("option", { value: o.name }, `${o.name} (${TYPE_LABELS[o.type]})`)));
    addSelect.disabled = !free.length;
  }

  function control(f) {
    const o = byName[f.column];
    const title = h("div", { class: "filter-title" }, h("b", {}, f.column), h("span", { class: "small muted" }, TYPE_LABELS[o.type]),
      h("button", { type: "button", class: "btn link", "aria-label": `Remove the ${f.column} filter`,
        onclick: () => { active.splice(active.indexOf(f), 1); drawControls(); refresh(0); } }, "Remove"));
    let body;
    if (o.type === "categorical" || o.type === "boolean") {
      const list = o.values.map((v) => ({ value: v.value, label: v.label || v.value }));
      body = [h("div", { class: "chips", role: "group", "aria-label": `${f.column} values` },
        list.map((v) => h("button", { type: "button", class: "chip-btn", "aria-pressed": String(f.values.has(v.value)),
          onclick: (e) => {
            if (f.values.has(v.value)) f.values.delete(v.value); else f.values.add(v.value);
            e.currentTarget.setAttribute("aria-pressed", String(f.values.has(v.value)));
            refresh();
          } }, v.label)))];
      if (o.unique && o.unique > list.length) body.push(h("p", { class: "small muted" }, `Showing the ${list.length} most frequent of ${count(o.unique)} values.`));
      if (!list.length) body = [h("p", { class: "small muted" }, "This column has no values to choose from.")];
    } else {
      const isDate = o.type === "datetime";
      const input = (key, label) => h("div", { class: "field" }, h("label", {}, label),
        h("input", { class: "input", type: isDate ? "date" : "number", step: isDate ? null : "any", value: f[key],
          min: isDate ? o.min : null, max: isDate ? o.max : null,
          placeholder: isDate ? null : String(key === "min" ? stat(o.min) : stat(o.max)),
          "aria-label": `${f.column} ${label.toLowerCase()}`, oninput: (e) => { f[key] = e.target.value; refresh(); } }));
      body = [h("div", { class: "row" }, input("min", isDate ? "From" : "Minimum"), input("max", isDate ? "To" : "Maximum"))];
    }
    return h("div", { class: "filter-block" }, title, ...body);
  }

  function drawControls() {
    controlsBox.replaceChildren(...active.map(control));
    drawAddSelect();
  }

  function resetFilters() {
    active.forEach((f) => { f.values.clear(); f.min = ""; f.max = ""; });
    drawControls();
    refresh(0);
  }

  const filterCard = h("div", { class: "card stack" },
    h("div", { class: "card-head" }, h("h2", {}, "Filters"),
      h("div", { class: "head-actions" }, countText, h("button", { type: "button", class: "btn", onclick: resetFilters }, "Reset filters"), exportLink)),
    controlsBox, h("div", { class: "filter-add" }, addSelect));

  // ---- KPIs ----
  let kpiColumn = numeric.length ? numeric[0].name : "";
  const kpiBox = h("div", { class: "kpis" });
  const kpiSelect = h("select", { class: "input", id: "kpi-col", "aria-label": "Column for the indicators", onchange: (e) => { kpiColumn = e.target.value; refresh(0); } },
    numeric.map((o) => h("option", { value: o.name, selected: o.name === kpiColumn }, o.name)));
  const kpiCard = h("div", { class: "stack" },
    h("div", { class: "card-head" }, h("h2", {}, "Key indicators"),
      numeric.length ? h("div", { class: "field inline" }, h("label", { for: "kpi-col" }, "Column"), kpiSelect) : null),
    kpiBox);

  function drawKpis(k) {
    if (!numeric.length) {
      kpiBox.replaceChildren(h("div", { class: "card kpi" }, h("small", {}, "Records"), h("b", {}, count(k.records)),
        h("small", {}, "This dataset has no numeric column, so there are no other indicators.")));
      return;
    }
    kpiBox.replaceChildren(...KPI_LABELS.map(([key, label, sub]) =>
      h("div", { class: "card kpi" }, h("small", {}, label), h("b", {}, k[key] === null ? "–" : (key === "count" ? count(k[key]) : stat(k[key]))),
        sub ? h("small", {}, sub) : null)));
  }

  // ---- report charts ----
  const errorBox = h("div", { role: "status" });
  const grid = h("div", { class: "chart-grid" });

  function newChart() { draft.spec = null; draft.index = null; navigate("visualization"); }
  function editChart(item) { draft.spec = item.spec; draft.index = item.index; navigate("visualization"); }
  async function removeChart(item) {
    try { await api(`/api/report/charts/${item.index}`, { method: "DELETE" }); refresh(0); }
    catch (err) { errorBox.replaceChildren(noticeBox("error", err.message)); }
  }

  function chartCard(item) {
    const label = item.ok ? item.chart.title : (item.spec.title || `${item.spec.chart || "Chart"} chart`);
    const sub = item.ok
      ? (item.chart.title !== item.chart.sentence ? `${item.chart.sentence} · ` : "") + `${count(item.chart.rows_used)} rows`
      : "";
    const card = h("div", { class: "card chart-card" },
      h("div", { class: "card-head" },
        h("div", { style: "min-width:0" }, h("h3", {}, label), sub && h("p", { class: "small muted" }, sub)),
        h("div", { class: "head-actions tight" }, iconButton("edit", `Edit ${label}`, () => editChart(item)),
          iconButton("trash", `Remove ${label}`, () => removeChart(item)))));
    if (!item.ok) { card.append(noticeBox("error", item.message)); return { card }; }
    const plot = h("div", { class: "plot" });
    card.append(plot);
    if (item.chart.notes.length) card.append(h("div", { class: "notes small muted" }, item.chart.notes.map((n) => h("div", {}, n))));
    return { card, plot, figure: item.chart.figure };
  }

  function drawCharts(items) {
    if (!items.length) {
      grid.replaceChildren(h("div", { class: "card empty chart-empty" }, h("p", {}, "No charts in the report yet."),
        h("button", { type: "button", class: "btn primary", onclick: newChart }, "Add chart")));
      return;
    }
    const cards = items.map(chartCard);
    grid.replaceChildren(...cards.map((c) => c.card));
    cards.forEach((c) => { if (c.plot) plotChart(c.plot, c.figure, { hideTitle: true }); });
  }

  // ---- loading ----
  let seq = 0, timer;
  function refresh(delay = 250) { clearTimeout(timer); timer = setTimeout(load, delay); }

  async function load() {
    const mine = ++seq;
    const filters = apiFilters();
    exportLink.setAttribute("href", "/api/filtered/export?" + query({ filters: JSON.stringify(filters) }));
    try {
      const [k, r] = await Promise.all([
        api("/api/kpis", { method: "POST", body: { column: kpiColumn || null, filters } }),
        api("/api/report/render", { method: "POST", body: { theme: theme(), filters } }),
      ]);
      if (mine !== seq) return;
      errorBox.replaceChildren();
      countText.textContent = `${count(k.records)} of ${count(k.total_records)} records`;
      drawKpis(k);
      drawCharts(r.charts);
    } catch (err) {
      if (mine !== seq) return;
      errorBox.replaceChildren(noticeBox("error", err.message));
    }
  }

  drawControls();
  onThemeChange(grid, () => refresh(0));
  grid.append(h("p", { class: "muted" }, "Loading charts…"));
  load();

  return page(filterCard, errorBox, kpiCard,
    h("div", { class: "stack" },
      h("div", { class: "card-head" }, h("h2", {}, "Report"),
        h("button", { type: "button", class: "btn primary", onclick: newChart }, "Add chart")),
      grid));
}
