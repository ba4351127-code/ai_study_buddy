import logging
import os
import time

import streamlit as st
from groq import Groq
from sklearn.feature_extraction.text import TfidfVectorizer

MODEL = "llama-3.3-70b-versatile"
logger = logging.getLogger(__name__)

# Maximum characters of user-supplied text sent in any single prompt.
_MAX_INPUT_CHARS = 12_000
# Retry configuration for transient API errors.
_MAX_RETRIES = 3


# ---------------------------------------------------------------------------
# Groq client
# ---------------------------------------------------------------------------
def get_client() -> Groq | None:
    # Prefer environment variable; fall back to sidebar session entry.
    api_key = os.environ.get("GROQ_API_KEY") or st.session_state.get("api_key")
    if not api_key:
        return None
    return Groq(api_key=api_key)


def sanitise_input(text: str) -> str:
    """Strip dangerous characters and cap length before injecting into prompts."""
    text = text.replace("\x00", "")          # remove null bytes
    text = text.strip()
    if len(text) > _MAX_INPUT_CHARS:
        text = text[:_MAX_INPUT_CHARS]
        logger.warning("Input truncated to %d characters.", _MAX_INPUT_CHARS)
    return text


def safe_json_parse(raw: str, context: str = "") -> dict:
    """Parse a JSON string from the LLM; raise a clean error on failure."""
    import json
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        logger.error("JSON parse failure [%s]: %s\nRaw: %.500s", context, exc, raw)
        raise ValueError(
            f"The AI returned an unexpected response for '{context}'. Please try again."
        ) from exc


def ask(prompt: str, json_mode: bool = False) -> str:
    """Send a prompt to Groq with automatic retry on transient errors."""
    client = get_client()
    if client is None:
        raise RuntimeError("Groq API key is not set. Add it in the sidebar.")
    kwargs: dict = {}
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}

    last_exc: Exception | None = None
    for attempt in range(_MAX_RETRIES):
        try:
            completion = client.chat.completions.create(
                model=MODEL,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.4,
                max_tokens=4096,
                **kwargs,
            )
            return completion.choices[0].message.content.strip()
        except Exception as exc:
            last_exc = exc
            # Only retry on rate-limit or server-side transient errors.
            exc_name = type(exc).__name__
            if "RateLimit" in exc_name or "APIStatus" in exc_name or "APIConnection" in exc_name:
                wait = 2 ** attempt
                logger.warning(
                    "Groq API error (%s), attempt %d/%d. Retrying in %ds.",
                    exc_name, attempt + 1, _MAX_RETRIES, wait,
                )
                time.sleep(wait)
            else:
                raise  # non-retryable — surface immediately

    raise RuntimeError(
        f"Groq API unavailable after {_MAX_RETRIES} attempts. Please try again shortly."
    ) from last_exc


# ---------------------------------------------------------------------------
# File upload -> plain text
# ---------------------------------------------------------------------------
def extract_text_from_file(uploaded_file) -> str:
    name = uploaded_file.name.lower()

    if name.endswith(".pdf"):
        from pypdf import PdfReader

        reader = PdfReader(uploaded_file)
        pages = [page.extract_text() or "" for page in reader.pages]
        return "\n".join(pages).strip()

    if name.endswith(".docx"):
        import docx

        document = docx.Document(uploaded_file)
        return "\n".join(p.text for p in document.paragraphs).strip()

    if name.endswith(".txt"):
        return uploaded_file.read().decode("utf-8", errors="ignore").strip()

    raise ValueError("Unsupported file type. Upload a PDF, DOCX, or TXT file.")


# ---------------------------------------------------------------------------
# Local ML feature: TF-IDF based key-topic extraction (no API call needed)
# ---------------------------------------------------------------------------
def extract_keywords(text: str, top_n: int = 10) -> list[str]:
    sentences = [s.strip() for s in text.replace("\n", ". ").split(".") if s.strip()]
    if len(sentences) < 2:
        sentences = [text]
    vectorizer = TfidfVectorizer(stop_words="english", max_features=200)
    matrix = vectorizer.fit_transform(sentences)
    scores = matrix.sum(axis=0).A1
    terms = vectorizer.get_feature_names_out()
    ranked = sorted(zip(terms, scores), key=lambda x: x[1], reverse=True)
    return [t for t, _ in ranked[:top_n]]