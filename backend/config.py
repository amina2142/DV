"""Settings read from environment variables. This is the ONLY module that
reads the Gemini key. Nothing here returns the key to a caller that logs it,
and nothing prints it."""
import os

try:
    from dotenv import load_dotenv
    load_dotenv()  # reads .env if present, otherwise does nothing
except ImportError:  # python-dotenv is optional (requirements-ai.txt)
    pass


def get_gemini_key() -> str | None:
    key = os.getenv("GEMINI_API_KEY", "").strip()
    return key or None


def get_gemini_model() -> str:
    # Tested with a real key on 2026-12-07. "gemini-2.5-flash" answered 404 ("no longer
    # available to new users"), so it is not the default. Set GEMINI_MODEL to use another model.
    return os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()


def llm_available() -> bool:
    """True when a key is set. Never exposes the key itself."""
    return get_gemini_key() is not None