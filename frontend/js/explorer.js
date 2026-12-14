// Data Explorer page: searchable, sortable, paged table plus statistics for one column.
import { api, query, h, count, stat, valueCell, emptyState, TYPE_LABELS } from "./api.js";

const SVG = "http://www.w3.org/2000/svg";
function svg(tag, attrs = {}, ...kids) {
  const el = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  kids.forEach((k) => el.append(k));
  return el;
}

export async function renderExplorer({ navigate, state }) {
  const head = h("div", { class: "page-head" }, h("div", {}, h("h1", {}, "Data Explorer"),
    h("p", {}, "Browse the cleaned data and look at one column at a time.")));
  if (!state.info.loaded) return h("div", {}, head, emptyState(navigate));

  const q = { page: 1, page_size: 10, sort: "", desc: false, search: "", view: "cleaned" };
  let hidden = new Set();                        // columns hidden with the Columns menu
  let columns = [];
  let statColumn = "";

  const tableBox = h("div", { class: "table-wrap" });
  const footer = h("div", { class: "foot-row" });
  const colMenu = h("div", { class: "colmenu", hidden: true });
  const statsBox = h("div");

  // ---- table ----
  async function loadRows() {
    const data = await api("/api/data/rows?" + query(q));
    columns = data.columns;
    q.page = data.page;
    const visible = columns.map((c, i) => ({ ...c, i })).filter((c) => !hidden.has(c.name));
    const arrow = (c) => (q.sort === c.name ? (q.desc ? " ↓" : " ↑") : "");
    const nextSort = (name) => {                 // click cycle: ascending, descending, none
      if (q.sort !== name) { q.sort = name; q.desc = false; }
      else if (!q.desc) q.desc = true;
      else { q.sort = ""; q.desc = false; }
      q.page = 1;
      loadRows();
    };
    tableBox.replaceChildren(h("table", {},
      h("thead", {}, h("tr", {}, visible.map((c) => h("th", { class: "sortable" + (c.type === "numeric" ? " num" : ""),
        tabindex: 0, role: "button", "aria-label": `Sort by ${c.name}`,
        onclick: () => nextSort(c.name), onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); nextSort(c.name); } } },
        c.name + arrow(c))))),
      h("tbody", {}, data.rows.length
        ? data.rows.map((row) => h("tr", {}, visible.map((c) => valueCell(row[c.i], c.type))))
        : h("tr", {}, h("td", { colspan: Math.max(1, visible.length), class: "muted" }, "No rows match your search.")))));

    const from = data.total ? (data.page - 1) * data.page_size + 1 : 0;
    const to = Math.min(data.total, data.page * data.page_size);
    footer.replaceChildren(
      h("span", { class: "muted small" }, `Showing ${count(from)} to ${count(to)} of ${count(data.total)} rows`),
      h("div", { class: "head-actions" },
        h("button", { class: "btn", disabled: data.page <= 1, onclick: () => { q.page--; loadRows(); } }, "Previous"),
        h("button", { class: "btn", disabled: data.page >= data.pages, onclick: () => { q.page++; loadRows(); } }, "Next")));
    if (!colMenu.childNodes.length) drawColMenu();
    if (!statColumn) { statColumn = columns[0].name; drawStatsShell(); loadStats(); }
  }

  function drawColMenu() {
    colMenu.replaceChildren(...columns.map((c) => h("label", {},
      h("input", { type: "checkbox", checked: !hidden.has(c.name), onchange: (e) => {
        if (e.target.checked) hidden.delete(c.name);
        else if (hidden.size < columns.length - 1) hidden.add(c.name);    // keep at least one column
        else e.target.checked = true;
        loadRows();
      } }), c.name)));
  }

  // ---- statistics panel ----
  function drawStatsShell() {
    const sel = h("select", { id: "stat-col", class: "input", onchange: (e) => { statColumn = e.target.value; loadStats(); } },
      columns.map((c) => h("option", { value: c.name, selected: c.name === statColumn }, `${c.name} (${TYPE_LABELS[c.type]})`)));
    statsBox.replaceChildren(h("h2", {}, "Column statistics"),
      h("div", { class: "field", style: "margin-top:14px" }, h("label", { for: "stat-col" }, "Column"), sel),
      h("div", { id: "stat-body" }));
  }

  async function loadStats() {
    const body = statsBox.querySelector("#stat-body");
    let s;
    try { s = await api("/api/data/column?" + query({ name: statColumn, view: q.view })); }
    catch (err) { body.replaceChildren(h("div", { class: "notice error" }, err.message)); return; }
    const row = (k, v) => h("div", { class: "stat-row" }, h("span", { class: "muted" }, k), h("b", {}, v));
    const rows = [row("Count", count(s.count)), row("Missing", count(s.missing))];

    if (s.type === "numeric" && s.histogram) {
      rows.push(row("Mean", stat(s.mean)), row("Std", stat(s.std)), row("Min", stat(s.min)), row("25%", stat(s.q1)),
        row("Median", stat(s.median)), row("75%", stat(s.q3)), row("Max", stat(s.max)));
      body.replaceChildren(h("div", { style: "margin-top:12px" }, rows),
        h("div", { class: "chart-label" }, "Distribution"), histogram(s.histogram),
        h("div", { class: "chart-label" }, "Box plot"), boxPlot(s.box));
    } else if (s.type === "datetime") {
      rows.push(row("Earliest", s.min || "–"), row("Latest", s.max || "–"));
      body.replaceChildren(h("div", { style: "margin-top:12px" }, rows));
    } else if (s.type === "boolean") {
      rows.push(row("True", count(s.true)), row("False", count(s.false)));
      body.replaceChildren(h("div", { style: "margin-top:12px" }, rows));
    } else if (s.type === "categorical") {
      rows.push(row("Unique values", count(s.unique || 0)));
      const max = Math.max(1, ...(s.top || []).map((t) => t.count));
      body.replaceChildren(h("div", { style: "margin-top:12px" }, rows),
        h("div", { class: "chart-label" }, "Most frequent values"),
        (s.top || []).map((t) => h("div", { class: "top-row" }, h("span", {}, t.value), h("b", {}, count(t.count)),
          h("div", { class: "t" }, h("i", { style: `width:${(100 * t.count) / max}%` })))));
    } else {
      body.replaceChildren(h("div", { style: "margin-top:12px" }, rows));
    }
  }

  // Small charts drawn as SVG, so the page needs no chart library.
  function histogram({ edges, counts }) {
    const W = 300, H = 140, top = 6, bottom = 20, max = Math.max(...counts, 1);
    const bw = W / counts.length;
    const el = svg("svg", { viewBox: `0 0 ${W} ${H}`, width: "100%", role: "img",
      "aria-label": "Histogram of the selected column" });
    counts.forEach((c, i) => {
      const bh = ((H - top - bottom) * c) / max;
      const bar = svg("rect", { x: i * bw + 1, y: H - bottom - bh, width: Math.max(1, bw - 2), height: bh, fill: "#5E9BE0", rx: 2 });
      bar.append(svg("title", {}, `${stat(edges[i])} to ${stat(edges[i + 1])}: ${c}`));
      el.append(bar);
    });
    const label = (x, anchor, v) => { const t = svg("text", { x, y: H - 4, "text-anchor": anchor }); t.textContent = stat(v); el.append(t); };
    label(0, "start", edges[0]); label(W / 2, "middle", (edges[0] + edges[edges.length - 1]) / 2); label(W, "end", edges[edges.length - 1]);
    return el;
  }

  function boxPlot(b) {
    const W = 300, H = 70, pad = 8, span = b.max - b.min || 1;
    const x = (v) => pad + ((v - b.min) / span) * (W - 2 * pad);
    const el = svg("svg", { viewBox: `0 0 ${W} ${H}`, width: "100%", role: "img",
      "aria-label": `Box plot: median ${stat(b.median)}, ${b.outliers} outliers` });
    const line = (x1, x2, y1, y2, w = 1.5) => svg("line", { x1, x2, y1, y2, stroke: "#979797", "stroke-width": w });
    el.append(line(x(b.low), x(b.q1), 25, 25), line(x(b.q3), x(b.high), 25, 25),
      line(x(b.low), x(b.low), 17, 33), line(x(b.high), x(b.high), 17, 33),
      svg("rect", { x: x(b.q1), y: 12, width: Math.max(2, x(b.q3) - x(b.q1)), height: 26, rx: 3,
        fill: "rgba(94,155,224,.35)", stroke: "#5E9BE0", "stroke-width": 1.5 }),
      line(x(b.median), x(b.median), 12, 38, 2.5));
    el.lastChild.setAttribute("stroke", "#5E9BE0");
    if (b.outliers) {            // outliers lie outside the whiskers: show them as end marks with a count
      el.append(svg("circle", { cx: x(b.min), cy: 25, r: 3, fill: "none", stroke: "#F95A64" }),
        svg("circle", { cx: x(b.max), cy: 25, r: 3, fill: "none", stroke: "#F95A64" }));
    }
    const t = (xx, anchor, v) => { const e = svg("text", { x: xx, y: 62, "text-anchor": anchor }); e.textContent = v; el.append(e); };
    t(pad, "start", stat(b.min)); t(W / 2, "middle", stat(b.median)); t(W - pad, "end", stat(b.max));
    return el;
  }

  // ---- toolbar ----
  let timer;
  const search = h("input", { class: "input search", type: "search", placeholder: "Search rows", "aria-label": "Search rows",
    oninput: (e) => { clearTimeout(timer); timer = setTimeout(() => { q.search = e.target.value; q.page = 1; loadRows(); }, 250); } });
  const size = h("select", { class: "input", "aria-label": "Rows per page", onchange: (e) => { q.page_size = +e.target.value; q.page = 1; loadRows(); } },
    [10, 25, 50, 100].map((n) => h("option", { value: n }, `${n} rows per page`)));
  const colBtn = h("button", { class: "btn", "aria-haspopup": "true", onclick: () => { colMenu.hidden = !colMenu.hidden; } }, "Columns");
  document.addEventListener("click", (e) => { if (!colMenu.hidden && !colMenu.contains(e.target) && e.target !== colBtn) colMenu.hidden = true; });

  const tableCard = h("div", { class: "card" }, h("div", { class: "toolbar" }, search, size, colBtn, colMenu), tableBox, footer);
  const statsCard = h("div", { class: "card" }, statsBox);
  await loadRows();
  return h("div", { style: "display:flex;flex-direction:column;gap:24px" }, head, h("div", { class: "explorer" }, tableCard, statsCard));
}
