// Report Builder page: the report is an ordered list of charts. Here the user sets the title and
// layout, reorders / edits / removes charts, saves the report as JSON, loads one back, and
// exports a standalone HTML page. The chart list and the drawing are done by the server.
import { api, h, count, noticeBox, emptyState } from "./api.js";
import { draft, theme, onThemeChange, plotChart, iconButton } from "./charts-ui.js";
import { reportMeta, saveReport, exportHtml } from "./report-actions.js";

const ARROWS = { up: '<path d="M12 19V5M6 11l6-6 6 6"/>', down: '<path d="M12 5v14M6 13l6 6 6-6"/>' };

function arrowButton(name, label, onclick, disabled) {
  return h("button", { type: "button", class: "icon-btn", "aria-label": label, title: label, disabled, onclick,
    html: `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ARROWS[name]}</svg>` });
}

const plural = (n, word) => `${count(n)} ${word}${n === 1 ? "" : "s"}`;

export async function renderReport({ navigate, state }) {
  const loaded = state.info.loaded;
  const messages = h("div", { class: "stack" });                  // errors and the result of loading a file
  const grid = h("div", { class: `chart-grid layout-${reportMeta.columns}` });
  const countText = h("span", { class: "muted" }, "");

  /** Run an action; show its error message instead of throwing. */
  async function guard(fn) {
    try { messages.replaceChildren(); await fn(); }
    catch (err) { messages.replaceChildren(noticeBox("error", err.message)); }
  }

  // ---- header buttons ----
  const fileInput = h("input", { type: "file", accept: ".json,application/json", hidden: true, onchange: onFile });
  const saveBtn = h("button", { type: "button", class: "btn", disabled: true, onclick: () => guard(saveReport) }, "Save report (JSON)");
  const exportBtn = h("button", { type: "button", class: "btn primary", disabled: true, onclick: () => guard(() => exportHtml([])) }, "Export report (HTML)");
  const loadBtn = h("button", { type: "button", class: "btn", disabled: !loaded, onclick: () => fileInput.click() }, "Load report (JSON)");

  const head = h("div", { class: "page-head split" },
    h("div", {}, h("h1", {}, "Report Builder"),
      h("p", {}, "Arrange charts into a report you can save, reload and export.")),
    h("div", { class: "head-actions" }, loadBtn, saveBtn, exportBtn, fileInput));
  const page = (...kids) => h("div", { style: "display:flex;flex-direction:column;gap:24px" }, head, ...kids);
  if (!loaded) return page(emptyState(navigate));

  // ---- title and layout ----
  const titleInput = h("input", { id: "r-title", class: "input", maxlength: 120, value: reportMeta.title, placeholder: "Report",
    oninput: (e) => { reportMeta.title = e.target.value; } });
  const layoutSelect = h("select", { id: "r-layout", class: "input", onchange: (e) => {
      reportMeta.columns = e.target.value === "1" ? 1 : 2;
      grid.className = `chart-grid layout-${reportMeta.columns}`;
      requestAnimationFrame(() => grid.querySelectorAll(".plot").forEach((d) => {   // charts adapt to the new width
        try { window.Plotly.Plots.resize(d); } catch { /* chart not drawn */ }
      }));
    } },
    h("option", { value: "1", selected: reportMeta.columns === 1 }, "1 column"),
    h("option", { value: "2", selected: reportMeta.columns !== 1 }, "2 columns"));
  const settings = h("div", { class: "card stack" },
    h("h2", {}, "Report settings"),
    h("div", { class: "report-settings" },
      h("div", { class: "field" }, h("label", { for: "r-title" }, "Title"), titleInput),
      h("div", { class: "field" }, h("label", { for: "r-layout" }, "Layout"), layoutSelect)),
    h("p", { class: "small muted" }, "The title and layout are saved in the report file and used in the HTML export. " +
      "The file holds settings only, never the data. The export shows all rows: to export a filtered view, use the Dashboard."));

  // ---- loading a saved report ----
  async function onFile(e) {
    const file = e.target.files[0];
    e.target.value = "";                                          // lets the same file be chosen again
    if (!file) return;
    await guard(async () => {
      const form = new FormData();
      form.append("file", file);
      const res = await api("/api/report/load", { method: "POST", form });
      reportMeta.title = res.title;
      reportMeta.columns = res.columns;
      titleInput.value = res.title;
      layoutSelect.value = String(res.columns);
      grid.className = `chart-grid layout-${res.columns}`;
      const notes = [h("div", { class: "notice ok", role: "status" }, `Loaded ${plural(res.loaded, "chart")} from ${file.name}.`)];
      if (res.skipped.length) {
        notes.push(h("div", { class: "notice warn", role: "alert" }, h("div", {},
          h("b", {}, `${plural(res.skipped.length, "chart")} could not be loaded because ${res.skipped.length === 1 ? "it does" : "they do"} not fit the current dataset:`),
          h("ul", {}, res.skipped.map((s) => h("li", {}, `#${s.position} ${s.label}: ${s.message}`))))));
      }
      messages.replaceChildren(...notes);
      await load();
    });
  }

  // ---- the chart list ----
  async function change(fn) {                                     // an action on the list, then redraw
    try { await fn(); await load(); }
    catch (err) { messages.replaceChildren(noticeBox("error", err.message)); }
  }
  const move = (item, direction) => change(() => api(`/api/report/charts/${item.index}/move`, { method: "POST", body: { direction } }));
  const remove = (item) => change(() => api(`/api/report/charts/${item.index}`, { method: "DELETE" }));
  const edit = (item) => { draft.spec = item.spec; draft.index = item.index; navigate("visualization"); };
  const addChart = () => { draft.spec = null; draft.index = null; navigate("visualization"); };

  function chartCard(item, total) {
    const label = item.ok ? item.chart.title : (item.spec.title || `${item.spec.chart || "Chart"} chart`);
    const sub = item.ok
      ? (item.chart.title !== item.chart.sentence ? `${item.chart.sentence} · ` : "") + `${count(item.chart.rows_used)} rows`
      : "";
    const card = h("div", { class: "card chart-card" },
      h("div", { class: "card-head" },
        h("div", { class: "order-title" }, h("span", { class: "order-badge", "aria-label": `Chart ${item.index + 1}` }, String(item.index + 1)),
          h("div", { style: "min-width:0" }, h("h3", {}, label), sub && h("p", { class: "small muted" }, sub))),
        h("div", { class: "head-actions tight" },
          arrowButton("up", `Move ${label} up`, () => move(item, "up"), item.index === 0),
          arrowButton("down", `Move ${label} down`, () => move(item, "down"), item.index === total - 1),
          iconButton("edit", `Edit ${label}`, () => edit(item)),
          iconButton("trash", `Remove ${label}`, () => remove(item)))));
    if (!item.ok) { card.append(noticeBox("error", item.message)); return { card }; }
    const plot = h("div", { class: "plot" });
    card.append(plot);
    if (item.chart.notes.length) card.append(h("div", { class: "notes small muted" }, item.chart.notes.map((n) => h("div", {}, n))));
    return { card, plot, figure: item.chart.figure };
  }

  function drawCharts(items) {
    saveBtn.disabled = exportBtn.disabled = !items.length;
    countText.textContent = plural(items.length, "chart");
    if (!items.length) {
      grid.replaceChildren(h("div", { class: "card empty chart-empty" }, h("p", {}, "No charts in the report yet."),
        h("div", { class: "head-actions", style: "justify-content:center" },
          h("button", { type: "button", class: "btn primary", onclick: addChart }, "Add chart"),
          h("button", { type: "button", class: "btn", onclick: () => fileInput.click() }, "Load report (JSON)"))));
      return;
    }
    const cards = items.map((item) => chartCard(item, items.length));
    grid.replaceChildren(...cards.map((c) => c.card));
    cards.forEach((c) => { if (c.plot) plotChart(c.plot, c.figure, { hideTitle: true }); });
  }

  let seq = 0;
  async function load() {
    const mine = ++seq;
    try {
      const res = await api("/api/report/render", { method: "POST", body: { theme: theme(), filters: [] } });
      if (mine === seq) drawCharts(res.charts);
    } catch (err) {
      if (mine === seq) messages.replaceChildren(noticeBox("error", err.message));
    }
  }

  onThemeChange(grid, load);
  grid.append(h("p", { class: "muted" }, "Loading charts…"));
  load();

  return page(settings, messages,
    h("div", { class: "stack" },
      h("div", { class: "card-head" }, h("h2", {}, "Charts"),
        h("div", { class: "head-actions" }, countText, h("button", { type: "button", class: "btn", onclick: addChart }, "Add chart"))),
      grid));
}
