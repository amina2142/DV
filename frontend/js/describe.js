// "Describe a chart" card (Visualization page): the user types a sentence, the server turns it into a
// validated chart spec (backend/nl_chart), and the chart is drawn here with the same /api/chart route
// the builder uses. The browser never builds a spec itself and never sees an API key.
import { api, h, noticeBox } from "./api.js";
import { theme, onThemeChange, plotChart, showMessage } from "./charts-ui.js";

const CHIP_TIP = "AI-assisted mode sends your request sentence, your column names and their types to an external service. Your data rows are never sent.";
const PRIVACY = {
  standard: "Standard mode runs on this computer. Nothing is sent anywhere.",
  ai: "AI-assisted mode sends your request sentence, column names and column types to an external service. Your data rows are never sent.",
};

/** A placeholder that works on THIS dataset (first number column by first category column). */
function placeholderFor(cols) {
  const num = cols.find((c) => c.type === "numeric");
  const cat = cols.find((c) => c.type === "categorical" || c.type === "boolean");
  return num && cat ? `Try: bar chart of average ${num.name} by ${cat.name}` : "Try: histogram of a numeric column";
}

/**
 * columns: [{name, type}] of the current dataset.
 * onEdit(spec): called by "Edit in builder" with the validated spec.
 */
export async function buildDescribeCard({ columns, onEdit }) {
  let engine = "standard";                                  // what the server will use (until a request says otherwise)
  try { engine = (await api("/api/health")).engine === "ai" ? "ai" : "standard"; } catch { /* keep standard */ }

  const chip = h("span", { class: "engine-chip", tabindex: "0", "data-tip": CHIP_TIP, "aria-label": "" });
  const privacy = h("p", { class: "small muted privacy-line" });
  const input = h("input", { class: "input", id: "d-text", type: "text", maxlength: 300, autocomplete: "off",
    "aria-label": "Describe a chart", placeholder: placeholderFor(columns) });
  const button = h("button", { type: "submit", class: "btn primary" }, "Create chart");
  const noticeSlot = h("div", { class: "msg-slot", role: "status" });     // AI-failed notice
  const resultSlot = h("div", { class: "msg-slot", role: "status" });     // "Understood as" line or an error
  const plot = h("div", { class: "plot", hidden: true });

  function showEngine(which) {
    engine = which;
    chip.className = `engine-chip ${which}`;
    chip.textContent = which === "ai" ? "AI-assisted" : "Standard";
    chip.setAttribute("aria-label", `${chip.textContent}. ${CHIP_TIP}`);
    privacy.textContent = PRIVACY[which];                                 // only the version for the current mode
  }
  showEngine(engine);

  // ---- drawing ----
  let seq = 0, lastSpec = null;

  async function draw(spec, mine) {
    try {
      const res = await api("/api/chart", { method: "POST", body: { spec, theme: theme() } });
      if (mine !== seq) return;
      plot.hidden = false;
      plotChart(plot, res.figure);
    } catch (err) {
      if (mine !== seq) return;
      plot.hidden = false;
      showMessage(plot, noticeBox("error", err.message));                  // e.g. "No rows match the filters"
    }
  }

  function understood(result) {
    return h("div", { class: "understood" },
      h("span", { class: "small muted" }, "Understood as"),
      h("b", {}, result.sentence),
      h("button", { type: "button", class: "btn", onclick: () => onEdit(result.spec) }, "Edit in builder"));
  }

  function failure(result, correctedText) {
    const parts = [noticeBox("error", result.message)];
    if (result.suggestion && correctedText) {                              // offered, never applied silently
      parts.push(h("button", { type: "button", class: "btn", onclick: () => { input.value = correctedText; input.focus(); } },
        `Use '${result.suggestion}'`));
    }
    return h("div", { class: "stack" }, ...parts);
  }

  // ---- submit ----
  async function submit(event) {
    event.preventDefault();
    const text = input.value.trim();
    const mine = ++seq;
    noticeSlot.replaceChildren();
    resultSlot.replaceChildren();
    lastSpec = null;
    if (window.Plotly && plot.data) showMessage(plot, document.createTextNode(""));
    plot.hidden = true;
    button.disabled = true;
    try {
      const res = await api("/api/text-to-chart", { method: "POST", body: { text } });
      if (mine !== seq) return;
      showEngine(res.engine === "ai" ? "ai" : "standard");
      if (res.ai_failed) {
        noticeSlot.replaceChildren(h("div", { class: "notice warn" },
          "The AI service could not be used for this request, so standard rules were applied."));
      }
      if (res.result.ok) {
        lastSpec = res.result.spec;
        resultSlot.replaceChildren(understood(res.result));
        await draw(lastSpec, mine);
      } else {
        resultSlot.replaceChildren(failure(res.result, res.corrected_text));
      }
    } catch (err) {                                                        // e.g. no dataset, or the server is down
      if (mine === seq) resultSlot.replaceChildren(noticeBox("error", err.message));
    } finally {
      if (mine === seq) button.disabled = false;
    }
  }

  onThemeChange(plot, () => { if (lastSpec && !plot.hidden) draw(lastSpec, seq); });   // charts are drawn for one theme

  return h("form", { class: "card stack", onsubmit: submit, novalidate: true },
    h("div", { class: "card-head" }, h("h2", {}, "Describe a chart"), chip),
    h("div", { class: "row" },
      h("div", { class: "field", style: "flex:3 1 280px" }, input),
      button),
    privacy, noticeSlot, resultSlot, plot);
}
