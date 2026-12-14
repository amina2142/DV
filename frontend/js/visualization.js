// Visualization page: the "Describe a chart" card (text-to-chart, see describe.js) and the chart builder
// (type, columns, aggregation, color, title, filters) with a live preview and "Add to report".
import { api, h, count, noticeBox, emptyState, TYPE_LABELS } from "./api.js";
import { draft, theme, onThemeChange, plotChart, showMessage } from "./charts-ui.js";
import { buildDescribeCard } from "./describe.js";

const CHARTS = [["bar", "Bar"], ["line", "Line"], ["pie", "Pie"], ["scatter", "Scatter"],
  ["histogram", "Histogram"], ["box", "Box plot"], ["heatmap", "Heatmap"]];
const AGGS = [["sum", "Sum"], ["mean", "Average"], ["count", "Count"], ["min", "Minimum"], ["max", "Maximum"]];
const OPS = ["==", "!=", ">", "<", ">=", "<="];
const TEXT_OPS = ["==", "!="];                       // the only operators that make sense for text and true/false
const DEFAULT_COLOR = "#5E9BE0";
const ANY = null;                                    // "any column type"

// Which columns each chart accepts (same rules as the server's validator, so pickers only offer valid columns).
const ROLES = {
  bar:       { category: { label: "X (category)", types: ANY }, value: { label: "Y (value)", types: ["numeric"] }, agg: true },
  line:      { category: { label: "X (category or date)", types: ANY }, value: { label: "Y (value)", types: ["numeric"] }, agg: true },
  pie:       { category: { label: "Category", types: ["categorical", "boolean"] }, value: { label: "Value", types: ["numeric"] }, agg: true },
  scatter:   { category: { label: "X (number)", types: ["numeric"] }, value: { label: "Y (number)", types: ["numeric"] } },
  histogram: { value: { label: "Column", types: ["numeric"] } },
  box:       { value: { label: "Column", types: ["numeric"] },
               category: { label: "Group by (optional)", types: ["categorical", "boolean"], optional: true } },
  heatmap:   {},
};

export async function renderVisualization({ navigate, state }) {
  const head = h("div", { class: "page-head" }, h("h1", {}, "Visualization"),
    h("p", {}, "Describe a chart in words or build one step by step."));
  if (!state.info.loaded) return h("div", { style: "display:flex;flex-direction:column;gap:24px" }, head, emptyState(navigate));

  const options = await api("/api/filters/options");           // [{name, type, values?, min?, max?}]
  const cols = options.map((o) => ({ name: o.name, type: o.type }));
  const typeOf = Object.fromEntries(cols.map((c) => [c.name, c.type]));
  const valuesOf = Object.fromEntries(options.map((o) => [o.name, o.values || []]));

  // ---- builder state ----
  const s = { chart: "bar", category: "", value: "", aggregation: "sum",
    colorMode: "default", colorHex: DEFAULT_COLOR, colorColumn: "", title: "", filters: [] };
  let editIndex = null;                                         // set when a report chart is being edited

  const ok = (role, chart = s.chart) => {                       // columns allowed for a role
    const r = ROLES[chart][role];
    if (!r) return [];
    const wanted = role === "value" && ROLES[chart].agg && s.aggregation === "count" ? ANY : r.types;
    return cols.filter((c) => !wanted || wanted.includes(c.type));
  };
  const first = (list, prefer, exclude) => {
    const free = list.filter((c) => c.name !== exclude);
    return (free.find((c) => prefer && prefer.includes(c.type)) || free[0] || {}).name || "";
  };

  /** Make sure the chosen columns fit the chart type; pick sensible defaults for empty ones. */
  function fixRoles() {
    const roles = ROLES[s.chart];
    if (roles.category && !ok("category").some((c) => c.name === s.category)) {
      s.category = roles.category.optional ? ""
        : first(ok("category"), s.chart === "line" ? ["datetime"] : ["categorical", "boolean"]);
    }
    if (!roles.category) s.category = "";
    if (roles.value && !ok("value").some((c) => c.name === s.value)) {
      const countRows = roles.agg && s.aggregation === "count";
      s.value = countRows ? "" : first(ok("value"), ["numeric"], s.chart === "scatter" ? s.category : null);
    }
    if (!roles.value) s.value = "";
    if (s.chart === "scatter" && s.value && s.value === s.category) {      // x and y should differ when possible
      s.value = first(ok("value"), ["numeric"], s.category) || s.value;
    }
    if (s.colorMode === "column" && !colorColumns().some((c) => c.name === s.colorColumn)) {
      s.colorMode = "default"; s.colorColumn = "";
    }
    if (!colorAllowed()) s.colorMode = "default";
  }

  const colorAllowed = () => !["pie", "heatmap"].includes(s.chart);
  const colorColumns = () => (["bar", "line", "scatter"].includes(s.chart)
    ? cols.filter((c) => ["categorical", "boolean"].includes(c.type) && c.name !== s.category && c.name !== s.value) : []);

  /** The chart spec the server understands (see nl_chart/spec.py). Unfinished filter rows are left out. */
  function buildSpec() {
    const roles = ROLES[s.chart];
    const spec = { chart: s.chart };
    if (roles.category && s.category) spec.category = s.category;
    if (roles.value && s.value) spec.value = s.value;
    if (roles.agg) spec.aggregation = s.aggregation;
    spec.filters = s.filters.filter(rowComplete).map((f) => ({ column: f.column, op: f.op, value: String(f.value).trim() }));
    if (s.title.trim()) spec.title = s.title.trim();
    if (colorAllowed()) {
      if (s.colorMode === "custom") spec.color = s.colorHex;
      if (s.colorMode === "column" && s.colorColumn) spec.color = s.colorColumn;
    }
    return spec;
  }
  const rowComplete = (f) => f.column && f.op && String(f.value).trim() !== "";

  /** Fill the builder from a spec (when a report chart is edited). */
  function loadSpec(spec) {
    s.chart = spec.chart in ROLES ? spec.chart : "bar";
    s.aggregation = spec.aggregation || "sum";
    s.category = spec.category || ""; s.value = spec.value || "";
    s.title = spec.title || "";
    s.filters = (spec.filters || []).map((f) => ({ column: f.column, op: f.op, value: String(f.value ?? "") }));
    if (/^#[0-9A-Fa-f]{6}$/.test(spec.color || "")) { s.colorMode = "custom"; s.colorHex = spec.color; }
    else if (spec.color) { s.colorMode = "column"; s.colorColumn = spec.color; }
    const keepCategory = s.category, keepValue = s.value;
    fixRoles();
    if (ok("category").some((c) => c.name === keepCategory)) s.category = keepCategory;
    if (ok("value").some((c) => c.name === keepValue)) s.value = keepValue;
  }

  // ---- small UI helpers ----
  let uid = 0;
  const field = (label, control, hint) => {
    const id = control.id || (control.id = `b-${++uid}`);
    return h("div", { class: "field" }, h("label", { for: id }, label), control, hint && h("span", { class: "small muted" }, hint));
  };
  const select = (id, items, current, onchange, { blank } = {}) =>
    h("select", { id, class: "input", onchange: (e) => onchange(e.target.value) },
      blank !== undefined && h("option", { value: "", selected: current === "" }, blank),
      items.map(([value, label]) => h("option", { value, selected: value === current }, label)));
  const colOptions = (list) => list.map((c) => [c.name, `${c.name} (${TYPE_LABELS[c.type]})`]);

  // ---- controls ----
  const rolesBox = h("div", { class: "stack" });
  const colorBox = h("div", { class: "stack" });
  const filterBox = h("div", { class: "stack" });

  function drawRoles(focusId) {
    const roles = ROLES[s.chart];
    const parts = [];
    for (const role of ["category", "value"]) {
      const r = roles[role];
      if (!r) continue;
      const list = ok(role);
      const blank = role === "category" && r.optional ? "None (all rows together)"
        : role === "value" && roles.agg && s.aggregation === "count" ? "None (count rows)" : undefined;
      parts.push(field(r.label, select(`b-${role}`, colOptions(list), s[role], (v) => { s[role] = v; drawColor(); changed(); }, { blank }),
        list.length || blank !== undefined ? null : "This dataset has no column that fits."));
    }
    if (roles.agg) {
      parts.push(field("Aggregation", select("b-agg", AGGS, s.aggregation, (v) => {
        s.aggregation = v; fixRoles(); drawRoles("b-agg"); drawColor(); changed();
      })));
    }
    if (s.chart === "heatmap") parts.push(h("p", { class: "small muted" }, "The correlation heatmap uses all numeric columns. It needs at least two."));
    if (s.chart === "scatter" || s.chart === "histogram") parts.push(h("p", { class: "small muted" }, "No aggregation: every row is drawn."));
    rolesBox.replaceChildren(...parts);
    if (focusId) document.getElementById(focusId)?.focus();
  }

  function drawColor() {
    if (!colorAllowed()) { colorBox.replaceChildren(h("p", { class: "small muted" }, "Colors for this chart type are set automatically.")); return; }
    const byColumn = colorColumns();
    const items = [["default", "Default"], ["custom", "One color of my choice"],
      ...byColumn.map((c) => [`col:${c.name}`, `Color by ${c.name}`])];
    const current = s.colorMode === "column" ? `col:${s.colorColumn}` : s.colorMode;
    const sel = select("b-color", items, current, (v) => {
      if (v.startsWith("col:")) { s.colorMode = "column"; s.colorColumn = v.slice(4); }
      else { s.colorMode = v; s.colorColumn = ""; }
      drawColor(); changed();
    });
    const picker = s.colorMode === "custom" && h("input", { type: "color", class: "color-input", value: s.colorHex,
      "aria-label": "Chart color", oninput: (e) => { s.colorHex = e.target.value.toUpperCase(); changed(); } });
    colorBox.replaceChildren(h("div", { class: "color-row" }, field("Color (optional)", sel), picker));
  }

  function drawFilters() {
    const rows = s.filters.map((f, i) => {
      const msg = h("p", { class: "small warn-text", role: "status" });
      const check = () => {
        const partial = f.column || String(f.value).trim();
        msg.textContent = !rowComplete(f) && partial ? "Choose a column and enter a value. This filter is skipped until then." : "";
      };
      const type = typeOf[f.column];
      const ops = type === "categorical" || type === "boolean" ? TEXT_OPS : OPS;
      const colSel = h("select", { class: "input", "aria-label": `Filter ${i + 1} column`, onchange: (e) => {
        f.column = e.target.value; f.value = "";
        if (!(["categorical", "boolean"].includes(typeOf[f.column]) ? TEXT_OPS : OPS).includes(f.op)) f.op = "==";
        drawFilters(); changed();
      } }, h("option", { value: "", selected: !f.column }, "Column"),
        colOptions(cols).map(([v, label]) => h("option", { value: v, selected: v === f.column }, label)));
      const opSel = h("select", { class: "input", "aria-label": `Filter ${i + 1} operator`,
        onchange: (e) => { f.op = e.target.value; changed(); } },
        ops.map((o) => h("option", { value: o, selected: o === f.op }, o)));
      const onValue = (e) => { f.value = e.target.value; check(); changed(); };
      let value;
      if (type === "boolean") {
        value = h("select", { class: "input", "aria-label": `Filter ${i + 1} value`, onchange: onValue },
          h("option", { value: "", selected: !f.value }, "Value"),
          ["true", "false"].map((v) => h("option", { value: v, selected: v === f.value }, v === "true" ? "True" : "False")));
      } else {
        const listId = `fl-${i}`;
        value = h("div", { class: "grow" },
          h("input", { class: "input", "aria-label": `Filter ${i + 1} value`, placeholder: "Value", value: f.value,
            type: type === "numeric" ? "number" : type === "datetime" ? "date" : "text", step: type === "numeric" ? "any" : null,
            list: type === "categorical" ? listId : null, oninput: onValue }),
          type === "categorical" && h("datalist", { id: listId }, (valuesOf[f.column] || []).map((v) => h("option", { value: v.value }))));
      }
      check();
      return h("div", { class: "filter-row-wrap" },
        h("div", { class: "filter-row" }, colSel, opSel, value,
          h("button", { type: "button", class: "icon-btn", "aria-label": `Remove filter ${i + 1}`, title: "Remove filter",
            onclick: () => { s.filters.splice(i, 1); drawFilters(); changed(); }, html:
              '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>' })),
        msg);
    });
    filterBox.replaceChildren(h("div", { class: "field" }, h("label", {}, "Filters (optional)")), ...rows,
      h("div", {}, h("button", { type: "button", class: "btn", disabled: s.filters.length >= 10,
        onclick: () => { s.filters.push({ column: "", op: "==", value: "" }); drawFilters(); } }, "Add filter")),
      s.filters.length >= 10 && h("p", { class: "small muted" }, "At most 10 filters."));
  }

  const titleInput = h("input", { id: "b-title", class: "input", maxlength: 120, value: s.title,
    placeholder: "Leave empty for an automatic title", oninput: (e) => { s.title = e.target.value; changed(); } });
  const chartSel = select("b-chart", CHARTS, s.chart, (v) => { s.chart = v; fixRoles(); drawRoles(); drawColor(); changed(); });

  // ---- preview ----
  const plot = h("div", { class: "plot plot-lg" });
  const sentence = h("p", { class: "muted small" });
  const notesBox = h("div", { class: "notes small muted" });
  const status = h("div", { role: "status" });
  const addBtn = h("button", { type: "button", class: "btn primary", disabled: true, onclick: save }, "Add to report");
  let seq = 0, timer, lastOk = false;

  function changed() { clearTimeout(timer); timer = setTimeout(preview, 250); }

  async function preview() {
    const mine = ++seq;
    const spec = buildSpec();
    try {
      const res = await api("/api/chart", { method: "POST", body: { spec, theme: theme() } });
      if (mine !== seq) return;
      lastOk = true; addBtn.disabled = false;
      sentence.textContent = `${res.sentence} · ${count(res.rows_used)} rows used`;
      notesBox.replaceChildren(...res.notes.map((n) => h("div", {}, n)));
      plotChart(plot, res.figure);
    } catch (err) {
      if (mine !== seq) return;
      lastOk = false; addBtn.disabled = true;
      sentence.textContent = ""; notesBox.replaceChildren();
      showMessage(plot, noticeBox("error", err.message));
    }
  }

  async function save() {
    status.replaceChildren();
    try {
      if (editIndex !== null) {
        await api(`/api/report/charts/${editIndex}`, { method: "PUT", body: { spec: buildSpec() } });
        draft.spec = null; draft.index = null;
        navigate("dashboard");
        return;
      }
      const res = await api("/api/report/charts", { method: "POST", body: { spec: buildSpec() } });
      status.replaceChildren(h("div", { class: "notice ok" },
        h("span", {}, `Added. The report now has ${res.count} chart${res.count === 1 ? "" : "s"}.`),
        h("button", { type: "button", class: "btn link", onclick: () => navigate("dashboard") }, "Open Dashboard")));
    } catch (err) {
      status.replaceChildren(noticeBox("error", err.message));
    }
  }

  // ---- open from the Dashboard? ----
  if (draft.spec) { editIndex = draft.index; loadSpec(draft.spec); titleInput.value = s.title; chartSel.value = s.chart; }
  else fixRoles();
  draft.spec = null; draft.index = null;
  if (editIndex !== null) addBtn.textContent = "Save changes";
  drawRoles(); drawColor(); drawFilters();
  onThemeChange(plot, preview);
  changed();

  /** "Edit in builder" from the Describe card: fill the builder from a validated spec. */
  function openInBuilder(spec) {
    editIndex = null; addBtn.textContent = "Add to report";
    s.colorMode = "default"; s.colorColumn = "";             // loadSpec only sets color when the spec has one
    loadSpec(spec); titleInput.value = s.title; chartSel.value = s.chart;
    drawRoles(); drawColor(); drawFilters(); changed();
    controls.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  // ---- page ----
  const describe = await buildDescribeCard({ columns: cols, onEdit: openInBuilder });

  const controls = h("div", { class: "card stack" },
    h("h2", {}, editIndex !== null ? "Edit chart" : "Chart builder"),
    field("Chart type", chartSel), rolesBox, colorBox, field("Title (optional)", titleInput), filterBox,
    editIndex !== null && h("button", { type: "button", class: "btn", onclick: () => navigate("dashboard") }, "Cancel"));
  const preCard = h("div", { class: "card stack" },
    h("div", { class: "card-head" }, h("h2", {}, "Preview"), addBtn), status, sentence, plot, notesBox);

  return h("div", { style: "display:flex;flex-direction:column;gap:24px" }, head, describe, h("div", { class: "builder" }, controls, preCard));
}