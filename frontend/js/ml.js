// Machine Learning Studio page: a setup panel (task, target, predictors, model, split) on the left
// and the results of the last run on the right. The server does all the modelling (backend/ml/);
// this page only sends the settings and shows the numbers, a confusion matrix and three charts.
import { api, h, count, noticeBox, emptyState, TYPE_LABELS } from "./api.js";
import { theme, onThemeChange, plotChart } from "./charts-ui.js";

const ACCENT = "#5E9BE0", ORANGE = "#FF9220";
const TEST_PCT = [10, 50];                          // allowed range of the test share, in percent
let saved = null;                                   // the setup survives leaving and coming back to the page

// ---- small helpers ---------------------------------------------------------------------------
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const rgba = (hex, a) => { const n = parseInt(hex.slice(1), 16); return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})`; };
const num = (v) => (v === null || v === undefined ? "–" : Number(v).toLocaleString("en-US", { maximumSignificantDigits: 4 }));
const pct = (v) => (v === null || v === undefined ? "–" : `${(v * 100).toFixed(1)}%`);

/** Layout for a Plotly chart in the current theme (same tokens as the CSS). */
function themeLayout(xTitle, yTitle, extra = {}) {
  const grid = rgba(css("--grid"), 0.35), muted = css("--muted");
  const axis = (t) => ({ title: { text: t, font: { color: muted } }, gridcolor: grid, zerolinecolor: grid, linecolor: grid, tickfont: { color: muted } });
  return { paper_bgcolor: css("--card"), plot_bgcolor: css("--card"), font: { family: "Poppins, system-ui, sans-serif", color: css("--text") },
    margin: { l: 64, r: 24, t: 24, b: 56 }, xaxis: axis(xTitle), yaxis: axis(yTitle), showlegend: false, ...extra };
}

async function downloadPredictions() {
  let res;
  try { res = await fetch("/api/ml/predictions"); }
  catch { throw new Error("Cannot reach the PyBI Studio server. Is it still running?"); }
  if (!res.ok) {
    let detail = null;
    try { detail = (await res.json()).detail; } catch { /* not JSON */ }
    throw new Error(typeof detail === "string" ? detail : "Something went wrong. Please try again.");
  }
  const name = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") || "");
  const url = URL.createObjectURL(await res.blob());
  const link = h("a", { href: url, download: name ? name[1] : "predictions.csv" });
  document.body.append(link); link.click(); link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function renderML({ navigate, state }) {
  const head = h("div", { class: "page-head" }, h("h1", {}, "Machine Learning Studio"),
    h("p", {}, "Train a simple model and understand its results."));
  const page = (...kids) => h("div", { style: "display:flex;flex-direction:column;gap:24px" }, head, ...kids);
  if (!state.info.loaded) return page(emptyState(navigate));

  const [options, ml, previous] = await Promise.all([api("/api/filters/options"), api("/api/ml/options"), api("/api/ml/result")]);
  const byName = Object.fromEntries(options.map((o) => [o.name, o]));
  const dates = options.filter((o) => o.type === "datetime");
  const { limits, setting_help: help, metric_help: metricHelp } = ml;

  // ---- the setup state (what the panel shows) ----
  const tooMany = (o) => o.type === "categorical" && o.unique > limits.max_category_values;      // looks like an ID
  const targetChoices = (task) => options.filter((o) => (task === "regression" ? o.type === "numeric" : o.type !== "datetime"));
  const modelsFor = (task) => ml.models.filter((m) => m.task === task);
  const positiveChoices = (target) => {                                    // the two values of the target, when known
    const o = byName[target];
    if (!o) return [];
    if (o.type === "boolean") return ["True", "False"];
    return o.type === "categorical" && o.unique === 2 ? o.values.map((v) => v.value) : [];
  };

  function fix(s) {                                                         // keep every choice valid for the data
    const targets = targetChoices(s.task);
    if (!targets.some((o) => o.name === s.target)) {
      s.target = (targets.find((o) => o.type === "boolean" || o.unique === 2) || targets[targets.length - 1] || {}).name || "";
    }
    if (!modelsFor(s.task).some((m) => m.id === s.model)) s.model = (modelsFor(s.task)[0] || {}).id || "";
    s.predictors = new Set([...s.predictors].filter((n) => n !== s.target && byName[n] && !tooMany(byName[n])));
    if (!positiveChoices(s.target).includes(s.positive)) s.positive = "";
    if (!dates.some((o) => o.name === s.timeColumn)) s.timeColumn = (dates[0] || {}).name || "";
    if (!s.timeColumn) s.split = "random";
    return s;
  }
  function fresh() {
    const s = { task: options.some((o) => o.type === "numeric") ? "regression" : "classification", target: "", positive: "",
      predictors: new Set(), model: "", testPct: Math.round(limits.default_test_size * 100), seed: limits.default_seed,
      split: "random", timeColumn: "" };
    fix(s);
    options.filter((o) => o.name !== s.target && o.type !== "datetime").slice(0, limits.max_predictors).forEach((o) => s.predictors.add(o.name));
    return fix(s);
  }
  function fromResult(r) {                                                  // coming back after a reload: show the run's settings
    const s = fresh(), c = r.settings;
    Object.assign(s, { task: r.model.task, target: c.target, model: r.model.id, predictors: new Set(c.predictors),
      testPct: Math.round(c.test_size * 100), seed: c.seed, split: c.split, timeColumn: c.time_column || "",
      positive: c.positive_class || "" });
    return fix(s);
  }
  const S = saved ? fix(saved) : previous.result ? fromResult(previous.result) : fresh();
  saved = S;

  // ================= setup panel =================
  const messages = h("div", { class: "stack msg-slot", role: "status" });
  const setupBox = h("div", { class: "stack" });
  let training = false;

  const field = (label, control, hint, id) => h("div", { class: "field" }, h("label", { for: id }, label), control, hint && h("span", { class: "small muted" }, hint));
  const select = (id, items, current, onchange) => h("select", { id, class: "input", onchange: (e) => onchange(e.target.value) },
    items.map(([value, label]) => h("option", { value, selected: value === current }, label)));

  /** The column that was the target may now be a predictor again. */
  function freeOldTarget(old) {
    const o = byName[old];
    if (o && old !== S.target && o.type !== "datetime" && !tooMany(o) && S.predictors.size < limits.max_predictors) S.predictors.add(old);
  }
  function changeTask(task) {
    const old = S.target;
    S.task = task;
    S.target = "";                       // pick a sensible target for the new task (fix does it)
    S.positive = "";
    fix(S);
    freeOldTarget(old);
    drawSetup();
  }
  function changeTarget(name) {
    const old = S.target;
    S.target = name;
    S.predictors.delete(name);
    S.positive = "";
    fix(S);
    freeOldTarget(old);
    drawSetup();
  }
  function togglePredictor(name) {
    if (S.predictors.has(name)) S.predictors.delete(name); else S.predictors.add(name);
    drawSetup();
  }
  const setAll = (on) => {
    S.predictors = new Set(on ? options.filter((o) => o.name !== S.target && !tooMany(o)).slice(0, limits.max_predictors).map((o) => o.name) : []);
    drawSetup();
  };

  function drawSetup() {
    const taskSeg = h("div", { class: "seg", role: "group", "aria-label": "Task" },
      [["regression", "Regression"], ["classification", "Classification"]].map(([id, label]) =>
        h("button", { type: "button", class: S.task === id ? "on" : "", "aria-pressed": String(S.task === id), onclick: () => changeTask(id) }, label)));
    const taskHint = S.task === "regression" ? "Predict a number (for example a grade or a price)."
      : "Predict one of two classes (for example pass / fail or yes / no).";

    const targets = targetChoices(S.task);
    const targetLabel = (o) => `${o.name} (${TYPE_LABELS[o.type]}${o.unique ? `, ${o.unique} values` : ""})`;
    const targetSel = select("ml-target", targets.map((o) => [o.name, targetLabel(o)]), S.target, changeTarget);
    const targetField = targets.length
      ? field("Target (what to predict)", targetSel, help.target, "ml-target")
      : h("p", { class: "small warn-text" }, S.task === "regression" ? "This dataset has no numeric column to predict." : "This dataset has no column that can be a class.");

    const choices = positiveChoices(S.target);
    const positiveField = S.task === "classification" && h("div", { class: "field" }, h("label", { for: "ml-positive" }, "Positive class"),
      select("ml-positive", [["", "Automatic (the last value alphabetically)"], ...choices.map((c) => [c, c])], S.positive, (v) => { S.positive = v; }),
      h("span", { class: "small muted" }, help.positive_class));

    const chips = options.map((o) => {
      const isTarget = o.name === S.target, blocked = tooMany(o);
      const why = isTarget ? "This is the target, so it cannot also be a predictor."
        : blocked ? `${count(o.unique)} different values: it looks like an ID or free text, so it cannot be used.` : "";
      return h("button", { type: "button", class: "chip-btn", disabled: isTarget || blocked, title: why || null,
        "aria-pressed": String(S.predictors.has(o.name)), onclick: () => togglePredictor(o.name) }, o.name);
    });
    const predictorField = h("div", { class: "field" },
      h("div", { class: "card-head" }, h("label", {}, `Predictors (${S.predictors.size} chosen)`),
        h("div", { class: "head-actions tight" },
          h("button", { type: "button", class: "btn link", onclick: () => setAll(true) }, "Select all"),
          h("button", { type: "button", class: "btn link", onclick: () => setAll(false) }, "Clear"))),
      h("div", { class: "chips", role: "group", "aria-label": "Predictors" }, chips),
      h("span", { class: "small muted" }, help.predictors));

    const models = modelsFor(S.task);
    const model = models.find((m) => m.id === S.model);
    const modelField = field("Model", select("ml-model", models.map((m) => [m.id, m.label]), S.model, (v) => { S.model = v; drawSetup(); }),
      model && model.about, "ml-model");

    const testInput = h("input", { id: "ml-test", class: "input", type: "number", min: TEST_PCT[0], max: TEST_PCT[1], step: 1, value: S.testPct,
      oninput: (e) => { S.testPct = e.target.value; } });
    const seedInput = h("input", { id: "ml-seed", class: "input", type: "number", min: 0, step: 1, value: S.seed, oninput: (e) => { S.seed = e.target.value; } });

    const splitBox = h("div", { class: "field" }, h("label", { for: "ml-split" }, "Split"),
      select("ml-split", [["random", "Random"], ["chronological", "By date (newest rows test)"]], S.split, (v) => { S.split = v; drawSetup(); }),
      h("span", { class: "small muted" }, dates.length ? help.split : "This dataset has no date column, so only a random split is possible."));
    splitBox.querySelector("option[value=chronological]").disabled = !dates.length;
    const timeField = S.split === "chronological" &&
      field("Date column", select("ml-time", dates.map((o) => [o.name, o.name]), S.timeColumn, (v) => { S.timeColumn = v; }), help.time_column, "ml-time");

    const trainBtn = h("button", { type: "button", class: "btn primary", id: "ml-train", disabled: training || !S.target || !S.predictors.size || !S.model,
      onclick: train }, training ? "Training…" : "Train model");
    const why = !S.target ? "" : !S.predictors.size ? "Choose at least one predictor." : "";

    setupBox.replaceChildren(
      h("div", { class: "field" }, h("label", {}, "Task"), taskSeg, h("span", { class: "small muted" }, taskHint)),
      ...[targetField, positiveField, predictorField, modelField,
        h("div", { class: "row" }, field("Test share (%)", testInput, help.test_size, "ml-test"), field("Random seed", seedInput, help.seed, "ml-seed")),
        splitBox, timeField, trainBtn, why && h("p", { class: "small muted" }, why)].filter(Boolean));   // (a false would print as text)
  }

  // ================= training =================
  const resultsBox = h("div", { class: "results-stack" });
  let lastResult = previous.result;

  async function train() {
    training = true; messages.replaceChildren(); drawSetup();
    const test = Number(S.testPct), seed = Number(S.seed);
    const config = { model: S.model, target: S.target, predictors: options.map((o) => o.name).filter((n) => S.predictors.has(n)),
      test_size: S.testPct === "" || Number.isNaN(test) ? null : test / 100, seed: S.seed !== "" && Number.isInteger(seed) ? seed : null,
      split: S.split };
    if (S.split === "chronological") config.time_column = S.timeColumn;
    if (S.task === "classification" && S.positive) config.positive_class = S.positive;
    try {
      lastResult = await api("/api/ml/train", { method: "POST", body: { config } });
      drawResults();
    } catch (err) {
      messages.replaceChildren(noticeBox("error", err.message));
    } finally {
      training = false; drawSetup();
    }
  }

  // ================= results =================
  const card = (title, ...kids) => h("div", { class: "card stack" }, title && h("h2", {}, title), ...kids);

  function metricCards(r) {
    const m = r.metrics, b = r.baseline;
    const kpi = (label, value, sub) => h("div", { class: "card kpi" }, h("small", {}, label), h("b", {}, value), sub && h("small", {}, sub));
    if (r.model.task === "regression") {
      return h("div", { class: "kpis" }, kpi("MAE", num(m.mae), `Baseline (always the average): ${num(b.mae)}`),
        kpi("RMSE", num(m.rmse), `Baseline: ${num(b.rmse)}`), kpi("R²", num(m.r2), "Baseline: 0"));
    }
    const cls = r.settings.positive_class;
    return h("div", { class: "kpis" }, kpi("Accuracy", pct(m.accuracy), `Baseline (always '${b.class}'): ${pct(b.accuracy)}`),
      kpi("Precision", pct(m.precision), `for class '${cls}'`), kpi("Recall", pct(m.recall), `for class '${cls}'`), kpi("F1", pct(m.f1), `for class '${cls}'`));
  }

  function compareTable(r) {
    const keys = r.model.task === "regression" ? [["mae", "MAE", num], ["rmse", "RMSE", num], ["r2", "R²", num]]
      : [["accuracy", "Accuracy", pct], ["precision", "Precision", pct], ["recall", "Recall", pct], ["f1", "F1", pct]];
    return h("div", { class: "table-wrap" }, h("table", {},
      h("thead", {}, h("tr", {}, h("th", {}, "Score"), h("th", { class: "num" }, "Held-out rows"), h("th", { class: "num" }, "Training rows"))),
      h("tbody", {}, keys.map(([k, label, f]) => h("tr", {}, h("td", {}, label), h("td", { class: "num" }, f(r.metrics[k])), h("td", { class: "num" }, f(r.train_metrics[k])))))));
  }

  function confusionMatrix(r) {
    const [neg, pos] = r.plots.labels, mat = r.plots.confusion, total = mat.flat().reduce((a, b) => a + b, 0) || 1;
    const cell = (v, good) => h("td", { class: "cm", style: `background:${rgba(ACCENT, 0.12 + 0.5 * (v / total))}` },
      h("b", {}, count(v)), h("small", {}, good ? "correct" : "wrong"));
    return h("div", { class: "table-wrap" }, h("table", { class: "confusion", "aria-label": "Confusion matrix" },
      h("thead", {}, h("tr", {}, h("th", {}), h("th", { class: "num" }, `Predicted '${neg}'`), h("th", { class: "num" }, `Predicted '${pos}'`))),
      h("tbody", {}, h("tr", {}, h("th", {}, `Actual '${neg}'`), cell(mat[0][0], true), cell(mat[0][1], false)),
        h("tr", {}, h("th", {}, `Actual '${pos}'`), cell(mat[1][0], false), cell(mat[1][1], true)))));
  }

  function importanceChart(r) {
    const items = r.importance, label = r.model.task === "regression" ? "Drop in R²" : "Drop in F1";
    if (!items.length || items.every((i) => !i.importance)) {
      return h("p", { class: "small muted" }, "Shuffling any single column did not change the score, so no column stands out. " +
        "This usually means the model found no pattern it could rely on.");
    }
    const div = h("div", { class: "plot", style: `height:${Math.max(220, 34 * items.length + 90)}px` });
    plotChart(div, { data: [{ type: "bar", orientation: "h", x: items.map((i) => i.importance), y: items.map((i) => i.feature),
      marker: { color: ACCENT }, hovertemplate: "%{y}: %{x:.4f}<extra></extra>" }],
      layout: themeLayout(label, "", { yaxis: { ...themeLayout("", "").yaxis, autorange: "reversed", automargin: true, title: { text: "" } } }) });
    return div;
  }

  function regressionPlots(r) {
    const p = r.plots, muted = css("--muted"), lo = Math.min(...p.actual, ...p.predicted), hi = Math.max(...p.actual, ...p.predicted);
    const legend = { showlegend: true, legend: { orientation: "h", y: -0.28, font: { color: muted } }, margin: { l: 64, r: 24, t: 24, b: 90 } };
    const dots = (x, y, name) => ({ type: "scatter", mode: "markers", x, y, name, marker: { color: ACCENT, size: 7, opacity: 0.75 } });
    const a = h("div", { class: "plot" }), b = h("div", { class: "plot" });
    plotChart(a, { data: [dots(p.actual, p.predicted, "Held-out rows"),
      { type: "scatter", mode: "lines", x: [lo, hi], y: [lo, hi], name: "Perfect prediction", line: { color: ORANGE, dash: "dash" }, hoverinfo: "skip" }],
      layout: themeLayout("Actual", "Predicted", legend) });
    plotChart(b, { data: [dots(p.predicted, p.residual, "Held-out rows"),
      { type: "scatter", mode: "lines", x: [Math.min(...p.predicted), Math.max(...p.predicted)], y: [0, 0], name: "No error", line: { color: ORANGE, dash: "dash" }, hoverinfo: "skip" }],
      layout: themeLayout("Predicted", "Residual (actual − predicted)", legend) });
    return [card("Actual vs predicted", a, h("p", { class: "small muted" }, "Dots close to the dashed line are good predictions.")),
      card("Residuals", b, h("p", { class: "small muted" }, "Errors should scatter around zero without a pattern.")),
      p.shown < p.total && h("p", { class: "small muted" }, `The charts show ${count(p.shown)} of ${count(p.total)} held-out rows.`)];
  }

  function drawResults() {
    const r = lastResult;
    if (!r) {
      resultsBox.replaceChildren(h("div", { class: "card empty" }, h("p", {}, "Train a model to see its results here.")));
      return;
    }
    const d = r.data, c = r.settings;
    const exportBtn = h("button", { type: "button", class: "btn", onclick: async () => {
      try { messages.replaceChildren(); await downloadPredictions(); } catch (err) { messages.replaceChildren(noticeBox("error", err.message)); } } }, "Export predictions (CSV)");
    const splitText = c.split === "chronological" ? `by date (${c.time_column})` : `random, seed ${c.seed}`;
    const classes = d.classes ? Object.entries(d.classes).map(([k, v]) => `'${k}': ${count(v)}`).join(" · ") : "";

    const parts = [
      card(null, h("div", { class: "card-head" },
        h("div", { style: "min-width:0" }, h("h2", {}, r.model.label), h("p", { class: "small muted" },
          `Predicting '${c.target}' from ${c.predictors.length} column${c.predictors.length === 1 ? "" : "s"}`
          + (c.positive_class ? ` · positive class '${c.positive_class}'` : ""))), exportBtn),
        h("p", { class: "small muted" }, `Trained on ${count(d.train_rows)} rows and tested on ${count(d.test_rows)} held-out rows the model never saw `
          + `(${splitText}, ${Math.round(c.test_size * 100)}% test).`
          + (d.dropped_missing_target ? ` ${count(d.dropped_missing_target)} rows without a target value were left out.` : "")
          + (classes ? ` Rows per class: ${classes}.` : ""))),
      ...r.notes.map((n) => h("div", { class: "notice warn", role: "status" }, n)),
      card("In plain words", ...r.summary.map((s) => h("p", { style: "margin:0" }, s))),
      metricCards(r),
      card("Held-out rows vs training rows", compareTable(r),
        h("p", { class: "small muted" }, "The result is the held-out column. A much better training score means the model memorises instead of learning.")),
    ];
    if (r.model.task === "classification") {
      parts.push(card("Confusion matrix", confusionMatrix(r),
        h("p", { class: "small muted" }, "Rows are the real class, columns are the model's prediction. The diagonal cells are correct.")));
    } else parts.push(...regressionPlots(r));
    parts.push(card("Which columns matter most", importanceChart(r), h("p", { class: "small muted" }, metricHelp.importance)));

    const shown = r.model.task === "regression" ? ["mae", "rmse", "r2"] : ["accuracy", "precision", "recall", "f1", "confusion"];
    parts.push(h("details", { class: "card help" }, h("summary", {}, "What do these numbers mean?"),
      h("dl", {}, [...shown, "baseline"].flatMap((k) => [h("dt", {}, { mae: "MAE", rmse: "RMSE", r2: "R²", accuracy: "Accuracy", precision: "Precision",
        recall: "Recall", f1: "F1", confusion: "Confusion matrix", baseline: "Baseline" }[k]), h("dd", {}, metricHelp[k])]))));
    resultsBox.replaceChildren(...parts.filter(Boolean));
  }

  drawSetup();
  drawResults();
  onThemeChange(resultsBox, () => { if (lastResult) drawResults(); });          // charts are drawn for one theme

  return page(h("div", { class: "builder" }, h("div", { class: "card stack" }, h("h2", {}, "Setup"), messages, setupBox), resultsBox));
}