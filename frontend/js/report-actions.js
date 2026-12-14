// Shared by the Report Builder and the Dashboard: the report's title and layout, and the two
// downloads (JSON file, HTML page). The chart list itself lives on the server (report_store.py).
import { theme } from "./charts-ui.js";

/** Title and number of columns of the report. Kept in the browser until the page is reloaded. */
export const reportMeta = { title: "Report", columns: 2 };

/** POST to the server and save the file it answers with. Throws an Error with a message to show. */
export async function downloadPost(path, body, fallbackName) {
  let res;
  try {
    res = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  } catch {
    throw new Error("Cannot reach the PyBI Studio server. Is it still running?");
  }
  if (!res.ok) {
    let detail = null;
    try { detail = (await res.json()).detail; } catch { /* not JSON */ }
    throw new Error(typeof detail === "string" ? detail : "Something went wrong. Please try again.");
  }
  const name = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") || "");
  const url = URL.createObjectURL(await res.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = name ? name[1] : fallbackName;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Download the report as a JSON file (settings only, no data). */
export const saveReport = () =>
  downloadPost("/api/report/save", { title: reportMeta.title, columns: reportMeta.columns }, "report.json");

/** Download the report as one standalone HTML page. filters = Dashboard filters (none from the Report Builder). */
export const exportHtml = (filters = []) =>
  downloadPost("/api/report/export",
    { title: reportMeta.title, columns: reportMeta.columns, theme: theme(), filters }, "report.html");
