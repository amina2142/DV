# PyBI Studio

A Power BI-style web app in Python for exploring any dataset: import, data quality, cleaning,
charts, dashboards, reports and an introductory machine learning studio. One engine, one
interface; nothing depends on specific column names.

Stack: FastAPI backend, plain HTML/CSS/JavaScript frontend, Plotly.js for charts.

Requires Python 3.10 or newer (tested with Python 3.11).

## Install (Windows PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

If PowerShell blocks the activation script, run once:
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`

macOS / Linux: `python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`

`requirements.txt` contains everything the app and its tests need. No API key and no
Gemini package are required.

## Run

From the project folder, with the virtual environment activated:

```
python -m uvicorn backend.main:app
```

Open http://127.0.0.1:8000 in a browser. (Add `--reload` while developing; note that a reload
loses the loaded dataset, because it is kept in memory.)

Plotly.js is bundled in `frontend/plotly.min.js`, so charts and exported HTML reports work
offline. Only the fonts (Poppins, Gambetta) load from the internet; without a connection the
app falls back to system fonts.

## Test

```
python -m pytest -q
```

No API key or internet connection is needed for the tests (the AI service is always mocked).

## Pages

| Page | What it does |
|---|---|
| Data Import | Load a CSV or Excel (.xlsx) file, preview it, correct column types |
| Data Cleaning | Missing values, duplicates, outliers, type conversion, rename, change log with undo, export cleaned CSV |
| Data Explorer | Search, sort and page through the data; statistics per column |
| Visualization | Describe a chart in words, or build one step by step (7 chart types, filters, colors, titles) |
| Dashboard & KPIs | Filters, 6 KPI cards, the report's charts, export filtered CSV |
| Report Builder | Order, edit and remove charts; save and load the report as JSON; export a standalone HTML file |
| Machine Learning Studio | Regression or binary classification with 4 models, held-out metrics, baseline, importance, export predictions |

## Sample data

`data/education_students.csv` and `data/business_sales.csv` are loaded through the normal
Data Import page. Re-create them with `python data/make_samples.py`. `data/sample_data.csv`
is a small file with deliberate problems (missing values, duplicates, an outlier) for the cleaning page.

## Describe a chart (text-to-chart)

On the Visualization page, type a request in plain words and the app draws the chart. This works
fully offline ("Standard" mode) with the sentence patterns below; use your own column names
(upper or lower case, and spaces or `_` in names, do not matter).

| Sentence | Chart |
|---|---|
| `bar chart of average <number> by <category>` | bar, average per group |
| `pie chart of total <number> by <category>` | pie, sum per group |
| `line chart of max <number> by <date>` | line, maximum per date |
| `bar chart of number of rows by <category>` | bar, count of rows per group |
| `histogram of <number>` | histogram |
| `scatter of <y> vs <x>` | scatter plot |
| `box plot of <number> by <category>` | one box per group (`by` is optional) |
| `correlation heatmap` | heatmap of all numeric columns |

Aggregation words: total / sum, average / mean / avg, count / number of, min / minimum / lowest,
max / maximum / highest (sum if none is given).

- The line "Understood as ..." shows how the sentence was read, with an "Edit in builder" button.
- A misspelled column gives "Did you mean ...?" and a button that fills in the corrected sentence. It is never applied silently.
- In Standard mode a `where ...` part is ignored, and the "Understood as" line shows no filter.
- A request that cannot be understood gives a plain message with an example built from your columns, never an error page.

## Optional: AI-assisted text-to-chart

The app works fully without any API key or extra package. Without them, text-to-chart uses the
built-in rules above. With a Gemini key, the sentence is interpreted by the AI instead, which
understands freer wording and filters. If the AI cannot be used, the rules are applied and a
notice says so. The small chip next to "Describe a chart" shows which mode answered
("Standard" or "AI-assisted").

To enable AI-assisted interpretation:

1. Install the optional packages: `pip install -r requirements-ai.txt`
2. Create an API key in Google AI Studio.
3. Set it as an environment variable, then restart the terminal and the app.
   - Windows (PowerShell, permanent): `setx GEMINI_API_KEY "your_key_here"`
   - Windows (current session only): `$env:GEMINI_API_KEY="your_key_here"`
   - macOS / Linux: `export GEMINI_API_KEY="your_key_here"`
4. Alternatively copy `.env.example` to `.env` and fill in the key (this needs `python-dotenv`
   from step 1). Never commit `.env`.
5. Launch the app as described above. It listens on `127.0.0.1` only (this computer).

Optional: `GEMINI_MODEL` selects the model (default `gemini-3.5-flash-lite`).

Troubleshooting: if the chip shows "Standard" with the yellow notice although the key is valid,
the usual causes are a retired model name (set `GEMINI_MODEL` to a current model from Google AI
Studio), no internet, or the optional packages not installed. To see the real error, run (with
the key set):

```
python -c "from backend.nl_chart import llm_client as c; print(c._call('bar chart of average A by B', {'A':'numeric','B':'categorical'}))"
```

Privacy: in AI-assisted mode only your request sentence, the column names and the column types
are sent. Dataset values are never sent. The AI only translates the sentence into a chart
specification, which the app checks before drawing; nothing the AI returns is executed. Do not
use this mode if column names or your sentences are confidential. Free-tier usage may be used
by the provider to improve its products; check the current terms before use.

## Project layout

```
backend/    main.py, config.py, data and analytics modules, charts.py, dashboard.py, report_*.py,
            routes_*.py, ml/ (machine learning), nl_chart/ (chart spec, validator, rules, router, llm_client)
frontend/   index.html, plotly.min.js, css/, js/ (one file per page, plus describe.js for text-to-chart)
data/       sample datasets
tests/      pytest suite
```

## Known limits

- One dataset, one report and one model result are kept in memory for one user; restarting the server (including `--reload`) loses them.
- Excel files: first sheet only. Maximum file size 50 MB.
- Machine learning: binary classification only, at least 30 rows.
- AI mode needs internet access and a Gemini API key; availability of the Gemini API depends on your country.