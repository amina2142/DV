"""Text-to-chart router: picks the interpreter, validates the result, never raises.

interpret(text, columns) returns
    {"result": {ok, spec, sentence, message, suggestion},   # the validator's answer
     "engine": "ai" | "standard",                           # who produced the spec
     "ai_failed": bool,                                     # True: AI was tried but could not be used
     "corrected_text": str | None}                          # the sentence with a typo fixed ("Did you mean")

Order: AI (only if a key is set AND llm_client.py exists) -> if it fails or its spec is invalid,
the rule-based parser -> plain error. Both interpreters give the same raw spec, and the same
validator checks it, so the AI can never get past the rules.
"""
import difflib
import logging
import re

from backend.config import llm_available
from backend.nl_chart.rules import rule_based_parse
from backend.nl_chart.validator import validate_spec

try:                                    # llm_client.py is built in Session 9; until then only rules are used
    from backend.nl_chart.llm_client import ask_gemini
except ImportError:
    ask_gemini = None

MAX_TEXT = 300                          # a chart request is a short sentence; longer text is cut


def example_sentence(columns):
    """A sentence that works on THIS dataset (never made-up column names)."""
    numeric = [c for c, t in columns.items() if t == "numeric"]
    groups = [c for c, t in columns.items() if t in ("categorical", "boolean")]
    if numeric and groups:
        return f"Try: bar chart of average {numeric[0]} by {groups[0]}."
    if numeric:
        return f"Try: histogram of {numeric[0]}."
    if columns:
        return f"Try: bar chart of number of rows by {next(iter(columns))}."
    return "Try: bar chart of average Sales by Region."


def _error(message, columns, ai_failed=False):
    result = {"ok": False, "spec": None, "sentence": None, "message": message, "suggestion": None}
    return {"result": result, "engine": "standard", "ai_failed": ai_failed, "corrected_text": None}


def _close(name, columns):
    """The column the validator would suggest for a mistyped name (same rule as validator.py)."""
    close = difflib.get_close_matches(name, list(columns), n=1, cutoff=0.6)
    if not close:
        close = [c for c in columns if c.lower() == name.lower()][:1]
    return close[0] if close else None


def _corrected_text(text, raw, suggestion, columns):
    """The user's sentence with the mistyped column replaced by the suggestion (only offered, never applied)."""
    if not suggestion or not isinstance(raw, dict):
        return None
    names = [raw.get("category"), raw.get("value")]
    names += [f.get("column") for f in (raw.get("filters") or []) if isinstance(f, dict)]
    for bad in names:
        if isinstance(bad, str) and bad and bad not in columns and _close(bad, columns) == suggestion:
            fixed = re.sub(r"(?<!\w)" + re.escape(bad) + r"(?!\w)", lambda _m: suggestion, text, count=1, flags=re.I)
            if fixed != text:
                return fixed
    return None


def interpret(text, columns):
    """Turn a sentence into a validated chart spec. Never raises."""
    if not isinstance(columns, dict):
        columns = {}
    text = text.strip()[:MAX_TEXT] if isinstance(text, str) else ""
    if not text:
        return _error("Type a request. " + example_sentence(columns), columns)
    try:
        engine, ai_failed, checked, raw = "standard", False, None, None

        if llm_available() and ask_gemini is not None:
            ai_raw = ask_gemini(text, columns)
            if ai_raw is not None:
                ai_checked = validate_spec(ai_raw, columns)
                if ai_checked["ok"]:
                    engine, checked, raw = "ai", ai_checked, ai_raw
                else:
                    ai_failed = True        # unusable AI answer: fall back to the rules
            else:
                ai_failed = True

        if checked is None:                 # standard path: no key, AI failed, or AI answer invalid
            raw = rule_based_parse(text, columns)
            if raw is None:
                return _error("I could not understand that request. " + example_sentence(columns),
                              columns, ai_failed)
            checked = validate_spec(raw, columns)

        return {"result": checked, "engine": engine, "ai_failed": ai_failed,
                "corrected_text": None if checked["ok"] else _corrected_text(text, raw, checked["suggestion"], columns)}
    except Exception as err:                # a strange sentence must never become a server error
        logging.warning("interpret failed: %s", type(err).__name__)
        return _error("This request could not be interpreted. " + example_sentence(columns), columns)
