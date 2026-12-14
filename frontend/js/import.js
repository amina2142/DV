// Data Import page: upload, file summary, 6-row preview with a type dropdown per column.
import { api, query, h, icon, count, fmt, valueCell, noticeBox, TYPE_LABELS } from "./api.js";

const DELIMITER_NAMES = { ",": "comma", ";": "semicolon", "\t": "tab", "|": "pipe" };

function sizeText(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export async function renderImport({ navigate, refreshInfo, state }) {
  const root = h("div", { class: "page", style: "display:flex;flex-direction:column;gap:24px" });
  const messages = h("div");
  const details = h("div", { style: "display:flex;flex-direction:column;gap:24px" });
  const fileInput = h("input", { type: "file", accept: ".csv,.tsv,.txt,.xlsx", hidden: true });

  async function upload(file) {
    if (!file) return;
    messages.replaceChildren(noticeBox("ok", `Reading ${file.name}…`));
    const form = new FormData();
    form.append("file", file);
    try {
      await api("/api/data/upload", { method: "POST", form });
      messages.replaceChildren();
    } catch (err) {
      messages.replaceChildren(noticeBox("error", err.message));   // old dataset stays loaded
    }
    fileInput.value = "";
    await refreshInfo();
    await drawDetails();
  }

  const drop = h("div", { class: "drop" },
    h("div", { class: "icon-circle" }, icon("upload")),
    h("h2", {}, "Drop a CSV or Excel file here"),
    h("div", { class: "muted" }, "or choose a file from your computer. Supported: .csv, .xlsx"),
    h("button", { class: "btn primary", onclick: () => fileInput.click() }, "Choose file"));
  drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => {
    e.preventDefault();
    drop.classList.remove("over");
    upload(e.dataTransfer.files[0]);
  });
  fileInput.addEventListener("change", () => upload(fileInput.files[0]));

  async function changeType(column, to) {
    try {
      const r = await api("/api/data/types", { method: "PATCH", body: { column, to } });
      messages.replaceChildren(r.invalid
        ? noticeBox("warn", `${r.invalid} value${r.invalid === 1 ? "" : "s"} in '${column}' cannot be read as ${TYPE_LABELS[to]} and became missing.`)
        : (r.cleaning_reset ? noticeBox("ok", "Type changed. Your cleaning steps were reset because they may no longer fit.") : ""));
    } catch (err) {
      messages.replaceChildren(noticeBox("error", err.message));
    }
    await refreshInfo();
    await drawDetails();
  }

  async function drawDetails() {
    const info = state.info;
    if (!info.loaded) { details.replaceChildren(); return; }
    const preview = await api("/api/data/rows?" + query({ view: "original", page: 1, page_size: 6 }));
    const delim = info.delimiter ? `Delimiter: ${DELIMITER_NAMES[info.delimiter] || info.delimiter} (auto-detected)`
                                 : `Excel sheet: ${info.sheet}`;

    const fileCard = h("div", { class: "card file-card" },
      h("div", { class: "file-icon" }, icon("file")),
      h("div", { class: "grow" }, h("b", {}, info.name), h("small", { class: "muted" }, delim)),
      h("div", { class: "stat" }, h("small", {}, "Rows"), h("b", {}, count(info.original_rows))),
      h("div", { class: "stat" }, h("small", {}, "Columns"), h("b", {}, info.original_columns)),
      h("div", { class: "stat" }, h("small", {}, "Size"), h("b", {}, sizeText(info.size_bytes))),
      h("button", { class: "btn", onclick: () => fileInput.click() }, "Replace file"));

    const head = h("tr", {}, ...preview.columns.map((c) =>
      h("th", { class: c.type === "numeric" ? "num" : "" }, c.name)));
    const typeRow = h("tr", {}, ...preview.columns.map((c) =>
      h("td", { class: "type-cell" },
        h("select", { "aria-label": `Type of ${c.name}`, onchange: (e) => changeType(c.name, e.target.value) },
          ...Object.entries(TYPE_LABELS).map(([v, label]) => h("option", { value: v, selected: v === c.type }, label))))));
    const body = preview.rows.map((row) => h("tr", {}, ...row.map((v, i) => valueCell(v, preview.columns[i].type))));

    const previewCard = h("div", { class: "card" },
      h("div", { class: "preview-head" }, h("h2", {}, "Preview"),
        h("span", { class: "muted small" },
          `First ${preview.rows.length} of ${count(preview.total)} rows. Pick a type under each column name to correct it.`)),
      h("div", { class: "table-wrap" }, h("table", {}, h("thead", {}, head, typeRow), h("tbody", {}, body))),
      h("div", { class: "foot-row" },
        h("span", { class: "muted small", style: "max-width:520px" },
          "Changing a type or replacing the dataset resets any chart, filter, KPI or model setting that no longer fits the data."),
        h("button", { class: "btn primary", onclick: () => navigate("cleaning") }, "Continue to Data Cleaning")));

    details.replaceChildren(fileCard, previewCard);
  }

  root.append(
    h("div", { class: "page-head" }, h("div", {},
      h("h1", {}, "Data Import"),
      h("p", {}, "Load a CSV or Excel (.xlsx) file. Column types are detected and can be corrected."))),
    drop, fileInput, messages, details);
  await drawDetails();
  return root;
}
