// Small helpers shared by all pages: calling the backend and building HTML safely.

/** Call the backend. Throws an Error whose message can be shown to the user. */
export async function api(path, { method = "GET", body, form } = {}) {
  const opts = { method, headers: {} };
  if (form) opts.body = form;
  else if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch(path, opts);
  } catch {
    throw new Error("Cannot reach the PyBI Studio server. Is it still running?");
  }
  let data = null;
  try { data = await res.json(); } catch { /* not JSON */ }
  if (!res.ok) {
    const d = data && data.detail;
    throw new Error(typeof d === "string" ? d : "Something went wrong. Please try again.");
  }
  return data;
}

export const query = (obj) => new URLSearchParams(obj).toString();

/**
 * Build an element: h("div", {class: "card"}, "text", childElement, ...).
 * Text is always inserted as text (never as HTML), so file contents cannot inject markup.
 */
export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === false || v === null || v === undefined) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "value") el.value = v;
    else if (k === "html") el.innerHTML = v;          // only used for our own static icons
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c.nodeType ? c : document.createTextNode(String(c)));
  }
  return el;
}

export const TYPE_LABELS = { numeric: "Numeric", categorical: "Categorical", boolean: "Boolean", datetime: "Date/time" };

/** A cell value as text. Numbers are rounded to 4 decimals; nothing gets thousands separators. */
export function fmt(v) {
  if (v === null || v === undefined) return null;
  if (typeof v === "number") return String(Number.isInteger(v) ? v : Number(v.toFixed(4)));
  return String(v);
}

/** Number with thousands separators, for counts and statistics. */
export const count = (n) => Number(n).toLocaleString("en-US");
export const stat = (n) => (n === null || n === undefined ? "–" : Number(n).toLocaleString("en-US", { maximumFractionDigits: 2 }));

export function noticeBox(kind, text) {
  return h("div", { class: `notice ${kind}`, role: kind === "error" ? "alert" : "status" }, text);
}

/** Table cell for a value: muted "missing" for null, right-aligned for numbers. */
export function valueCell(v, type) {
  const text = fmt(v);
  const td = h("td", { class: type === "numeric" ? "num" : "" });
  if (text === null) td.append(h("span", { class: "missing" }, "missing"));
  else td.append(text);
  return td;
}

/** Ask the user to go to Data Import when no dataset is loaded. */
export function emptyState(navigate) {
  return h("div", { class: "card empty" },
    h("p", {}, "No dataset loaded yet."),
    h("button", { class: "btn primary", onclick: () => navigate("import") }, "Go to Data Import"));
}

export function icon(name) {
  const paths = {
    upload: '<path d="M12 16V4m0 0L7 9m5-5 5 5M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/>',
    sliders: '<path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/>',
    table: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18M9 10v10"/>',
    chart: '<path d="M6 20V10M12 20V4M18 20v-7"/>',
    grid: '<rect x="3" y="3" width="7" height="9" rx="1"/><rect x="14" y="3" width="7" height="5" rx="1"/><rect x="14" y="12" width="7" height="9" rx="1"/><rect x="3" y="16" width="7" height="5" rx="1"/>',
    doc: '<path d="M7 3h7l5 5v13H7z"/><path d="M14 3v5h5M10 13h6M10 17h6"/>',
    ml: '<circle cx="6" cy="6" r="2"/><circle cx="18" cy="6" r="2"/><circle cx="12" cy="18" r="2"/><path d="M6 8c0 5 6 4 6 8M18 8c0 5-6 4-6 8"/>',
    file: '<path d="M7 3h7l5 5v13H7z"/><path d="M14 3v5h5"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5 19 19M5 19l1.5-1.5M17.5 6.5 19 5"/>',
    moon: '<path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z"/>',
  };
  return h("span", { class: "icon", "aria-hidden": "true",
    html: `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${paths[name]}</svg>` });
}
