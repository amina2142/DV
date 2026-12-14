// Data Cleaning page: quality summary, column table, "Prepare data" forms, change log.
import { api, query, h, count, noticeBox, emptyState, valueCell, TYPE_LABELS } from "./api.js";

const STRATEGIES = [
  { value: "fill:mean", label: "Fill: mean" },
  { value: "fill:median", label: "Fill: median" },
  { value: "fill:mode", label: "Fill: most frequent" },
  { value: "fill:constant", label: "Fill: constant value" },
  { value: "drop", label: "Drop rows" },
];

export async function renderCleaning({ navigate, refreshInfo, state }) {
  if (!state.info.loaded) return h("div", {}, pageHead(), emptyState(navigate));

  let view = "cleaned";                        // "original" or "cleaned"
  const root = h("div", { style: "display:flex;flex-direction:column;gap:24px" });
  const message = h("div");
  const content = h("div", { style: "display:flex;flex-direction:column;gap:24px" });
  const toggle = h("div", { class: "seg", role: "group", "aria-label": "Dataset version" });
  const exportBtn = h("button", { class: "btn primary" }, "Export cleaned CSV");

  function say(kind, text) { message.replaceChildren(text ? noticeBox(kind, text) : ""); }

  function drawHeader() {
    toggle.replaceChildren(...["original", "cleaned"].map((v) =>
      h("button", { class: view === v ? "on" : "", "aria-pressed": String(view === v),
                    onclick: () => { view = v; say("", ""); drawHeader(); load(); } },
        v === "original" ? "Original" : "Cleaned")));
    exportBtn.textContent = view === "original" ? "Export original CSV" : "Export cleaned CSV";
  }
  // The browser downloads the file itself (the server sets the file name).
  exportBtn.addEventListener("click", () => { window.location.href = "/api/data/export?" + query({ view }); });

  async function load() {
    const [profile, log, dups] = await Promise.all([
      api("/api/clean/profile?" + query({ view })), api("/api/clean/log"), api("/api/clean/duplicates")]);
    await refreshInfo();
    content.replaceChildren(summaryCards(profile.summary), h("div", { class: "cols-2" },
      qualityCard(profile.columns), preparePanel(profile.columns, dups)), logCard(log));
  }

  // ---- summary cards ----
  function summaryCards(s) {
    const cells = s.rows * s.columns;
    const card = (label, value, sub) => h("div", { class: "card kpi" }, h("small", {}, label), h("b", {}, count(value)),
      h("small", {}, sub || " "));
    return h("div", { class: "kpis" },
      card("Rows", s.rows), card("Columns", s.columns),
      card("Missing cells", s.missing_cells, cells ? `${(100 * s.missing_cells / cells).toFixed(1)}% of all cells` : ""),
      card("Duplicate rows", s.duplicate_rows, "exact matches"),
      card("Outlier cells", s.outlier_cells, "outside 1.5 × IQR"));
  }

  // ---- column quality table ----
  function qualityCard(cols) {
    const rows = cols.map((c) => h("tr", {},
      h("td", {}, c.name), h("td", {}, TYPE_LABELS[c.type]),
      h("td", {}, h("span", { class: "bar", "aria-hidden": "true" }, h("i", { style: `width:${Math.min(100, c.missing_pct)}%` })),
        c.missing ? `${count(c.missing)} (${c.missing_pct}%)` : "0"),
      h("td", {}, count(c.unique)),
      h("td", {}, c.warnings.length
        ? h("div", { class: "chips" }, c.warnings.map((w) => h("span", { class: "chip" }, w)))
        : h("span", { class: "muted" }, "None"))));
    return h("div", { class: "card" }, h("h2", {}, "Column quality"),
      h("div", { class: "table-wrap" }, h("table", { class: "q-table" },
        h("thead", {}, h("tr", {}, ...["Column", "Type", "Missing", "Unique values", "Warnings"].map((t) => h("th", {}, t)))),
        h("tbody", {}, rows))));
  }

  // ---- prepare data panel ----
  function preparePanel(cols, dups) {
    const names = cols.map((c) => c.name);
    const locked = view === "original";
    const lockTip = locked ? "Switch to Cleaned to change the data" : false;
    const select = (id, opts, label) => h("div", { class: "field" }, h("label", { for: id }, label),
      h("select", { id, class: "input", disabled: locked }, opts));
    const colOptions = (extra) => [...(extra ? [h("option", { value: "*" }, "All columns")] : []),
      ...names.map((n) => h("option", { value: n }, n))];

    async function run(op, params, okText) {
      try {
        const step = await api("/api/clean/apply", { method: "POST", body: { op, params } });
        await load();
        say("ok", okText || step.description);
      } catch (err) { say("error", err.message); }
    }

    // missing values
    const mvCol = select("mv-col", colOptions(false), "Column");
    const mvStrat = select("mv-strat", STRATEGIES.map((s) => h("option", { value: s.value }, s.label)), "Strategy");
    const mvConst = h("input", { id: "mv-const", class: "input", placeholder: "Value to fill with", hidden: true, "aria-label": "Constant value" });
    const impact = h("div", { class: "muted small", "aria-live": "polite" });
    const mvStratEl = mvStrat.querySelector("select"), mvColEl = mvCol.querySelector("select");
    const firstMissing = cols.find((c) => c.missing > 0);     // start on a column that needs work
    if (firstMissing) mvColEl.value = firstMissing.name;
    const mvParams = () => {
      const [kind, how] = mvStratEl.value.split(":");
      return kind === "drop" ? { op: "drop_missing", params: { column: mvColEl.value } }
                             : { op: "fill_missing", params: { column: mvColEl.value, strategy: how, value: mvConst.value } };
    };
    async function showImpact() {
      mvConst.hidden = mvStratEl.value !== "fill:constant";
      const dropping = mvStratEl.value === "drop";
      const current = mvColEl.value;
      // "All columns" is only valid for dropping rows
      const hasAll = mvColEl.querySelector('option[value="*"]');
      if (dropping && !hasAll) mvColEl.prepend(h("option", { value: "*" }, "All columns"));
      if (!dropping && hasAll) { hasAll.remove(); if (current === "*") mvColEl.value = names[0]; }
      if (locked) { impact.textContent = ""; return; }
      const { op, params } = mvParams();
      try {
        const r = await api("/api/clean/preview", { method: "POST", body: { op, params } });
        impact.textContent = "Impact: " + r.description + ".";
      } catch (err) { impact.textContent = err.message; }
    }
    [mvColEl, mvStratEl].forEach((el) => el.addEventListener("change", showImpact));
    mvConst.addEventListener("input", showImpact);
    showImpact();
    const missing = h("section", {}, h("h3", {}, "Missing values"),
      h("div", { class: "row" }, mvCol, mvStrat), mvConst, impact,
      h("div", { class: "btns" }, h("button", { class: "btn", disabled: locked, title: lockTip,
        onclick: () => { const { op, params } = mvParams(); run(op, params); } }, "Apply")));

    // duplicates
    const dupSample = h("div");
    const dupText = dups.count
      ? `${count(dups.count)} exact duplicate row${dups.count === 1 ? "" : "s"} found. Removing them leaves ${count(state.info.rows - dups.count)} rows.`
      : "No exact duplicate rows found.";
    const duplicates = h("section", {}, h("h3", {}, "Duplicate rows"), h("div", { class: "muted small" }, dupText),
      h("div", { class: "btns" },
        h("button", { class: "btn", disabled: !dups.count, onclick: () => {
          if (dupSample.firstChild) { dupSample.replaceChildren(); return; }
          const s = dups.sample;
          dupSample.append(h("div", { class: "table-wrap" }, h("table", {},
            h("thead", {}, h("tr", {}, ...s.columns.map((c) => h("th", {}, c.name)))),
            h("tbody", {}, s.rows.map((r) => h("tr", {}, ...r.map((v, i) => valueCell(v, s.columns[i].type))))))),
            h("div", { class: "muted small" }, `Showing ${s.rows.length} of ${dups.count}. The first copy of each row is kept.`));
        } }, "Preview rows"),
        h("button", { class: "btn", disabled: locked || !dups.count, title: lockTip,
          onclick: () => run("remove_duplicates", {}) }, "Remove duplicates")),
      dupSample);

    // convert type
    const cvCol = select("cv-col", colOptions(false), "Column");
    const cvTo = select("cv-to", Object.entries(TYPE_LABELS).map(([v, l]) => h("option", { value: v }, l)), "Convert to");
    const convert = h("section", {}, h("h3", {}, "Convert type"), h("div", { class: "row" }, cvCol, cvTo),
      h("div", { class: "muted small" }, "Values that cannot be converted are flagged, never dropped silently."),
      h("div", { class: "btns" }, h("button", { class: "btn", disabled: locked, title: lockTip, onclick: () =>
        run("convert_type", { column: cvCol.querySelector("select").value, to: cvTo.querySelector("select").value }) }, "Convert")));

    // rename
    const rnCol = select("rn-col", colOptions(false), "Column");
    const rnName = h("div", { class: "field" }, h("label", { for: "rn-name" }, "New name"),
      h("input", { id: "rn-name", class: "input", disabled: locked, placeholder: "New name" }));
    const rename = h("section", {}, h("h3", {}, "Rename column"), h("div", { class: "row" }, rnCol, rnName),
      h("div", { class: "btns" }, h("button", { class: "btn", disabled: locked, title: lockTip, onclick: () =>
        run("rename_column", { column: rnCol.querySelector("select").value, new_name: rnName.querySelector("input").value }) }, "Rename")));

    return h("div", { class: "card prep" }, h("h2", {}, "Prepare data"),
      locked ? h("div", { class: "muted small", style: "margin-bottom:12px" }, "You are viewing the original data, which is never changed.") : "",
      missing, duplicates, convert, rename);
  }

  // ---- change log ----
  function logCard(log) {
    const info = state.info;
    const items = log.length
      ? log.map((e, i) => h("div", { class: "log-item" }, h("span", { class: "n" }, i + 1),
          h("span", { class: "txt" }, e.description),
          h("button", { class: "btn link", "aria-label": `Undo step ${i + 1}`, onclick: async () => {
            try { await api(`/api/clean/steps/${e.id}`, { method: "DELETE" }); await load(); say("ok", "Step undone."); }
            catch (err) { say("error", err.message); }
          } }, "Undo")))
      : [h("div", { class: "muted" }, "No cleaning steps yet. Every step you apply is recorded here.")];
    return h("div", { class: "card" },
      h("div", { class: "preview-head" }, h("h2", {}, "Change log"),
        h("span", { class: "muted small" }, `Rows: ${count(info.original_rows)} to ${count(info.rows)} · every step is recorded`)),
      items);
  }

  root.append(pageHead(toggle, exportBtn), message, content);
  drawHeader();
  await load();
  return root;
}

function pageHead(...actions) {
  return h("div", { class: "page-head split" },
    h("div", {}, h("h1", {}, "Data Cleaning"),
      h("p", {}, "Check data quality, then prepare the data. The original dataset is never changed.")),
    h("div", { class: "head-actions" }, ...actions));
}
