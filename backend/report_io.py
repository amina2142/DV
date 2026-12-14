"""Report files and the HTML export (Session 5).

Two jobs, both independent of the web layer (routes_report.py only calls these functions):
  * the report JSON file: build_config (to save) and load_config (to reload and validate)
  * export_html: one standalone HTML page with the report's charts

The report file holds settings only: {"version": 1, "title": ..., "layout": {"columns": 1 or 2},
"charts": [<chart spec>, ...]}. It never holds the dataset, the theme or the Dashboard filters.
"""
import base64
import html
import json
import logging
import re
from datetime import date
from pathlib import Path

from backend.charts import THEMES
from backend.data_io import DataError

REPORT_VERSION = 1
DEFAULT_TITLE = "Report"
MAX_TITLE = 120
MAX_FILE_BYTES = 1_000_000          # a report file is a few KB; anything bigger is not one
PLOTLY_FILE = Path(__file__).resolve().parent.parent / "frontend" / "plotly.min.js"
FONT_DIR = Path(__file__).resolve().parent.parent / "frontend" / "fonts"
EXPORT_FONTS = [("Bebas Neue", 400, "BebasNeue-Regular"), ("Poppins", 400, "Poppins-Regular"),
                ("Poppins", 500, "Poppins-Medium"), ("Poppins", 600, "Poppins-SemiBold"),
                ("Gambetta", 600, "Gambetta-Semibold")]
PLOTLY_CDN = "https://cdn.plot.ly/plotly-2.35.2.min.js"
PAGE_COLORS = {   # same tokens as the CSS (page and line are not in charts.THEMES)
    "dark": {"page": "#111111", "line": "rgba(255,255,255,0.10)"},
    "light": {"page": "#EFEFEF", "line": "rgba(17,17,17,0.10)"},
}


# ---- small cleaners (a bad value becomes a default, never an error) -----------------
def clean_title(title):
    if isinstance(title, str) and title.strip():
        return title.strip()[:MAX_TITLE]
    return DEFAULT_TITLE


def clean_columns(value):
    """The layout has 1 or 2 columns; anything else becomes 2."""
    if isinstance(value, int) and not isinstance(value, bool) and value in (1, 2):
        return value
    return 2


def safe_filename(title, extension):
    """A file name that is safe in a download header: letters, digits, _ . - only."""
    base = re.sub(r"[^A-Za-z0-9_.-]+", "_", clean_title(title)).strip("._")[:60] or "report"
    return f"{base}.{extension}"


# ---- the report file ---------------------------------------------------------------
def build_config(title, columns, specs):
    """The dictionary that is saved as the report JSON file."""
    return {"version": REPORT_VERSION, "title": clean_title(title),
            "layout": {"columns": clean_columns(columns)}, "charts": list(specs)}


def parse_report_file(content):
    """The bytes of an uploaded file as parsed JSON. Anything unreadable is 'not a report'."""
    if len(content) > MAX_FILE_BYTES:
        raise DataError("This file is too large to be a PyBI Studio report.")
    try:
        return json.loads(content.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise DataError("This file is not a PyBI Studio report.")


def _label(spec):
    if isinstance(spec, dict):
        title, chart = spec.get("title"), spec.get("chart")
        if isinstance(title, str) and title.strip():
            return title.strip()
        return f"{chart} chart" if isinstance(chart, str) else "Chart"
    return "Chart"


def load_config(raw, report, types):
    """Replace the report by the charts of a loaded file.

    raw    : the parsed JSON (anything: it is checked here)
    report : the ReportStore (uses clear, add and list)
    types  : {column: type} of the current dataset

    Every chart goes through report.add, the same check as the chart builder, so a chart
    that uses a missing column is skipped and listed. Returns
    {"title", "columns", "loaded": n, "skipped": [{"position", "label", "message"}]}.
    A file that is not a PyBI Studio report raises DataError BEFORE anything is changed,
    so the current report is kept.
    """
    version = raw.get("version") if isinstance(raw, dict) else None
    if (not isinstance(raw, dict) or isinstance(version, bool) or version != REPORT_VERSION
            or not isinstance(raw.get("charts"), list)):
        raise DataError("This file is not a PyBI Studio report.")
    layout = raw.get("layout")
    columns = clean_columns(layout.get("columns") if isinstance(layout, dict) else None)
    title = clean_title(raw.get("title"))

    report.clear()
    skipped = []
    for position, spec in enumerate(raw["charts"], start=1):
        try:
            report.add(spec, types)
        except DataError as err:
            skipped.append({"position": position, "label": _label(spec), "message": str(err)})
        except Exception as err:      # a strange chart entry must not break the whole load
            logging.warning("load_config failed: %s", type(err).__name__)
            skipped.append({"position": position, "label": _label(spec), "message": "This chart could not be read."})
    return {"title": title, "columns": columns, "loaded": len(report.list()), "skipped": skipped}


# ---- HTML export ---------------------------------------------------------------------
def read_plotly_js(path=PLOTLY_FILE):
    """The local Plotly.js file as text, or None if it has not been saved yet."""
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError:
        return None


def font_face_css(font_dir=FONT_DIR):
    """@font-face rules with the font files embedded (base64), so an exported report looks right offline.
    A font file that is missing is skipped: the page then uses the fallback fonts."""
    rules = []
    for family, weight, base in EXPORT_FONTS:
        for ext, mime, fmt in (("woff2", "font/woff2", "woff2"), ("ttf", "font/ttf", "truetype")):
            try:
                data = base64.b64encode((Path(font_dir) / f"{base}.{ext}").read_bytes()).decode("ascii")
            except OSError:
                continue
            rules.append(f'@font-face{{font-family:"{family}";font-weight:{weight};font-style:normal;'
                         f'src:url(data:{mime};base64,{data}) format("{fmt}")}}')
            break
    return "".join(rules)


_CSS = """
body{margin:0;padding:32px;background:__PAGE__;color:__TEXT__;font-family:Poppins,system-ui,sans-serif;font-size:14px;line-height:1.5}
h1{font-family:"Bebas Neue",Impact,"Arial Narrow",sans-serif;font-weight:400;font-size:42px;letter-spacing:.03em;line-height:1.15;margin:0;overflow-wrap:anywhere}
.meta{color:__MUTED__;margin:4px 0 24px}
.grid{display:grid;grid-template-columns:repeat(__COLS__,minmax(0,1fr));gap:24px}
.card{background:__CARD__;border:1px solid __LINE__;border-radius:14px;padding:20px;min-width:0}
.card h2{font-family:Gambetta,Georgia,serif;font-size:18px;margin:0;overflow-wrap:anywhere}
.sub,.note{color:__MUTED__;font-size:12px;margin:2px 0}
.plot{height:340px;margin-top:12px}
.error{color:#F95A64;margin:12px 0 0}
@media(max-width:800px){body{padding:16px}.grid{grid-template-columns:minmax(0,1fr)}}
"""

_SCRIPT = """
var figures = __FIGURES__;
if (!window.Plotly) {
  document.querySelectorAll(".plot").forEach(function (d) { d.textContent = "The chart library could not be loaded."; });
} else {
  figures.forEach(function (f, i) {
    var layout = Object.assign({}, f.layout, {title: {text: ""}});
    layout.margin = Object.assign({}, f.layout.margin, {t: 24});
    Plotly.newPlot("plot-" + i, f.data, layout, {responsive: true, displaylogo: false});
  });
}
"""


def export_html(title, columns, results, theme="dark", dataset_name="", plotly_js=None, font_css=None):
    """One standalone HTML page. results = dashboard.render_report(...).

    Plotly.js is embedded when plotly_js is given (the page then works offline); otherwise the
    page loads it from the CDN. Text from the user is escaped, and data placed inside the
    script cannot close it.
    """
    theme = theme if theme in THEMES else "dark"
    c, p = THEMES[theme], PAGE_COLORS[theme]
    title, cols, esc = clean_title(title), clean_columns(columns), html.escape

    cards, figures = [], []
    for r in results:
        if r["ok"]:
            chart = r["chart"]
            n = len(figures)
            figures.append(chart["figure"])
            sub = f'{chart["sentence"]} · ' if chart["title"] != chart["sentence"] else ""
            sub += f'{chart["rows_used"]:,} rows'
            notes = "".join(f'<p class="note">{esc(t)}</p>' for t in chart["notes"])
            cards.append(f'<section class="card"><h2>{esc(chart["title"])}</h2><p class="sub">{esc(sub)}</p>'
                         f'<div class="plot" id="plot-{n}"></div>{notes}</section>')
        else:
            cards.append(f'<section class="card"><h2>{esc(_label(r.get("spec")))}</h2>'
                         f'<p class="error">{esc(r["message"])}</p></section>')
    body = "".join(cards) or '<p class="sub">This report has no charts.</p>'

    css = _CSS
    for token, value in {"__PAGE__": p["page"], "__LINE__": p["line"], "__TEXT__": c["text"],
                         "__MUTED__": c["muted"], "__CARD__": c["card"], "__COLS__": str(cols)}.items():
        css = css.replace(token, value)
    css = (font_face_css() if font_css is None else font_css) + css
    # "<" can only appear inside JSON strings, where < means the same: no "</script>" or "<!--" survives
    figures_json = json.dumps(figures).replace("<", "\\u003c")
    script = _SCRIPT.replace("__FIGURES__", figures_json)
    if plotly_js:
        plotly_tag = "<script>" + plotly_js.replace("</script", "<\\/script") + "</script>"
    else:
        plotly_tag = f'<script src="{PLOTLY_CDN}"></script>'

    meta = (f"Dataset: {esc(dataset_name)} · " if dataset_name else "") + f"Created {date.today().isoformat()} with PyBI Studio"
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>{esc(title)}</title><style>{css}</style></head><body>"
            f'<h1>{esc(title)}</h1><p class="meta">{meta}</p><div class="grid">{body}</div>'
            f"{plotly_tag}<script>{script}</script></body></html>")