// Helpers shared by the Visualization and Dashboard pages: drawing a Plotly figure,
// theme changes, small icon buttons, and the hand-over from "Edit" to the chart builder.
import { h, noticeBox } from "./api.js";

/** Hand-over from the Dashboard (or Report Builder) to the chart builder.
 *  spec: the chart to edit (null = start a new chart). index: its place in the report (null = new). */
export const draft = { spec: null, index: null };

/** The theme the server should draw charts for: "dark" or "light". */
export const theme = () => (document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark");

/** Call fn when the user switches theme (app.js fires "pybi-theme"). Stops once `el` has left the page. */
export function onThemeChange(el, fn) {
  const handler = () => {
    if (!el.isConnected) { document.removeEventListener("pybi-theme", handler); return; }
    fn();
  };
  document.addEventListener("pybi-theme", handler);
}

/** Wait until the element is on the page (Plotly cannot measure a detached element). Gives up after ~1 s. */
function whenConnected(el) {
  return new Promise((resolve) => {
    let frames = 0;
    const check = () => {
      if (el.isConnected || ++frames > 60) resolve(el.isConnected);
      else requestAnimationFrame(check);
    };
    check();
  });
}

/** Replace a chart area by a message (and free the chart that was in it). */
export function showMessage(div, node) {
  if (window.Plotly && div.data) window.Plotly.purge(div);
  div.replaceChildren(node);
}

/**
 * Draw the figure the server made (plain Plotly JSON) into div.
 * hideTitle: the card already shows the title, so the figure's own title is removed.
 */
export async function plotChart(div, figure, { hideTitle = false } = {}) {
  if (!window.Plotly) {
    showMessage(div, noticeBox("error", "The chart library could not be loaded. Check your internet connection and reload the page."));
    return;
  }
  if (!(await whenConnected(div))) return;
  if (!div.data) div.replaceChildren();                       // remove an earlier message
  let layout = figure.layout;
  if (hideTitle) layout = { ...layout, title: { text: "" }, margin: { ...layout.margin, t: 24 } };
  window.Plotly.react(div, figure.data, layout, { responsive: true, displaylogo: false });
}

const ICONS = {
  edit: '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/>',
  trash: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
};

/** 44 x 44 icon button with an accessible name. */
export function iconButton(name, label, onclick) {
  return h("button", { type: "button", class: "icon-btn", "aria-label": label, title: label, onclick,
    html: `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name]}</svg>` });
}
