"""The ONLY module that talks to Gemini (optional AI mode of text-to-chart).

ask_gemini(text, columns) returns a RAW spec dict, or None on ANY failure (no package, no internet,
timeout, bad answer). It never raises, so the router can always fall back to the rule-based parser.

What is sent: the user's sentence, the column names and the column types. Never the data rows.
What comes back is only JSON; it is never executed. The validator checks it like any other spec.
The key is read through backend/config.py only, and nothing here logs or returns it.
"""
import json
import logging
from concurrent.futures import ThreadPoolExecutor, TimeoutError as WaitTimeout

from backend.config import get_gemini_key, get_gemini_model
from backend.nl_chart.spec import ALLOWED_AGGS, ALLOWED_CHARTS, ALLOWED_OPS

TIMEOUT_S = 15                    # we stop waiting after this many seconds, whatever the SDK does
SDK_TIMEOUT_MS = TIMEOUT_S * 1000  # also told to the SDK (it is believed to use milliseconds: check your version)
MAX_RESPONSE_CHARS = 5000         # a chart spec is tiny; anything bigger is not one

_client = None
_pool = ThreadPoolExecutor(max_workers=2)   # a blocked call runs here, so waiting for it can be cut short


def _get_client():
    """Create the Gemini client once. The import is here so the app starts without the package."""
    global _client
    if _client is None:
        from google import genai
        from google.genai import types
        _client = genai.Client(api_key=get_gemini_key(),
                               http_options=types.HttpOptions(timeout=SDK_TIMEOUT_MS))
    return _client


def build_schema(columns):
    """JSON schema for the answer. Column names are an enum, so the model can only name real columns."""
    names = list(columns)
    return {
        "type": "object",
        "properties": {
            "chart": {"type": "string", "enum": ALLOWED_CHARTS},
            "category": {"type": "string", "enum": names},
            "value": {"type": "string", "enum": names},
            "aggregation": {"type": "string", "enum": ALLOWED_AGGS},
            "filters": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "column": {"type": "string", "enum": names},
                        "op": {"type": "string", "enum": ALLOWED_OPS},
                        "value": {"type": "string"},
                    },
                    "required": ["column", "op", "value"],
                },
            },
        },
        "required": ["chart"],
    }


def build_prompt(text, columns):
    """The instruction. Only the sentence, names and types go in: no values from the data."""
    return ("Convert the request into a chart spec. Use only the listed columns. "
            "For a scatter plot put the x column in category and the y column in value. "
            "Use filters only if the request asks for them. "
            f"Columns and types: {json.dumps(columns)}. Request: {text}")


def _call(text, columns):
    """The blocking call to Gemini. Returns the answer text."""
    response = _get_client().models.generate_content(
        model=get_gemini_model(),
        contents=build_prompt(text, columns),
        config={"response_mime_type": "application/json", "response_schema": build_schema(columns)},
    )
    return response.text


def ask_gemini(text, columns):
    """Return a raw spec dict, or None on ANY failure. columns = {name: type}."""
    if not isinstance(columns, dict) or not columns or not get_gemini_key():
        return None                    # an empty enum is invalid, and without a key there is nothing to call
    future = None
    try:
        future = _pool.submit(_call, text, columns)
        answer = future.result(timeout=TIMEOUT_S)
        if not isinstance(answer, str) or len(answer) > MAX_RESPONSE_CHARS:
            return None
        spec = json.loads(answer)
        return spec if isinstance(spec, dict) else None
    except WaitTimeout:
        logging.warning("Gemini call failed: Timeout")
        if future is not None:
            future.cancel()
        return None
    except Exception as err:
        # Log only the exception type: the message may contain request details.
        logging.warning("Gemini call failed: %s", type(err).__name__)
        return None
