"""
discovery.py — Gemini discovery agent (two-step approach).

Step 1 — SEARCH (with Google Search grounding):
  Gemini searches freely in natural language. No JSON constraint here,
  which avoids the tension that caused it to return [].

Step 2 — EXTRACT (no grounding, structured output):
  A second Gemini call converts the natural language findings into
  a clean JSON array.

This separation reliably produces results vs. the single-step approach.
"""

import json
import logging
import re
import time
from urllib.parse import urlparse

from google import genai
from google.genai import types

import config

logger = logging.getLogger(__name__)

_client: genai.Client | None = None

def _get_client() -> genai.Client:
    global _client
    if _client is None:
        if not config.GOOGLE_API_KEY:
            raise ValueError("GOOGLE_API_KEY not set in .env")
        _client = genai.Client(api_key=config.GOOGLE_API_KEY)
    return _client


# ── Step 1 prompts: natural language search ───────────────────────────────────

def _search_prompt_company(company: str, careers_url: str, cv_track: str) -> str:
    track_hint = {
        "CV1": "project management, operations, production planning, process optimisation, industrial engineering",
        "CV2": "finance, risk, investment, financial analytics, asset management, controlling",
        "CV3": "consulting, audit, strategy, advisory, digital transformation",
    }.get(cv_track, "internship or student work")
    if "+" in cv_track:
        track_hint = "project management, operations, finance, consulting, audit, or strategy"

    return f"""Search for currently open internship or Werkstudent positions at {company} in Switzerland.

Check their career page: {careers_url}
Also search: "{company} internship Switzerland 2026" and "{company} Praktikum Schweiz 2026"

Focus on roles related to: {track_hint}

Describe every open internship or student position you find. For each one include:
- The exact job title
- Location (city in Switzerland)  
- The direct URL to that specific posting
- What the role involves and what skills are required
- Application deadline if mentioned
- What documents are required to apply

Be thorough — list everything you find. If you find nothing relevant, say so clearly."""


def _search_prompt_job_board(board_name: str, board_url: str,
                              cv_track: str, notes: str) -> str:
    track_map = {
        "CV1": "project management intern, operations intern, production planning intern, Praktikum Projektmanagement, Praktikum Operations",
        "CV2": "finance intern, risk analyst intern, investment intern, Praktikum Finance, Praktikum Controlling",
        "CV3": "consulting intern, audit intern, strategy intern, Praktikum Consulting, Praktikum Beratung",
    }
    if "+" in cv_track:
        search_terms = "internship Switzerland OR Praktikum Schweiz project management OR operations OR finance OR consulting"
    else:
        search_terms = track_map.get(cv_track, "internship Switzerland")

    return f"""Search {board_name} ({board_url}) for internship positions in Switzerland.

Search for: {search_terms}
{f'Tip: {notes}' if notes else ''}

The candidate is an ETH Zürich MSc student (Management, Technology & Economics) 
with a BSc in Electrical Engineering, looking for a mandatory academic internship 
starting as soon as possible anywhere in Switzerland.

List every relevant internship or Werkstudent/Praktikum position you find. For each:
- Exact job title
- Company offering the role
- Location in Switzerland
- Direct link to the posting on {board_name}
- Brief description of responsibilities
- Deadline if stated
- Documents required

List up to 8 of the most relevant results. If nothing found, say so."""


# ── Step 2 prompt: extract to JSON ───────────────────────────────────────────

EXTRACT_PROMPT = """Convert the job search results below into a JSON array.
One object per position found. Use exactly this structure:

[
  {{
    "title": "Exact job title",
    "company": "Company name",
    "location": "City, Switzerland",
    "url": "Direct URL to the specific posting",
    "description": "Summary of role and requirements (max 200 words)",
    "deadline": "Deadline if stated, else null",
    "required_documents": ["CV", "Cover Letter"],
    "source_portal": "website domain where posting was found"
  }}
]

Rules:
- Include only Swiss-based internship / Praktikum / Werkstudent / trainee roles.
- If the search found nothing, return exactly: []
- URL must always be a real https:// link.
- Return ONLY the JSON array — no markdown fences, no explanation.

Search results to convert:
---
{search_text}
---"""


# ── JSON extractor ────────────────────────────────────────────────────────────

def _extract_json(text: str) -> list[dict]:
    text = re.sub(r"```(?:json)?", "", text).strip()
    start = text.find("[")
    if start == -1:
        return []
    depth = 0
    for i, ch in enumerate(text[start:], start=start):
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(text[start : i + 1])
                except json.JSONDecodeError as exc:
                    logger.warning("JSON parse error: %s", exc)
                    return []
    return []


# ── Retry wrapper ─────────────────────────────────────────────────────────────

def _call_gemini(contents, use_search: bool = False,
                 max_retries: int = 4, base_delay: float = 8.0):
    """
    Call Gemini with exponential backoff on 503 / rate-limit errors.
    Respects the retry delay hint in 429 responses.
    Falls back to gemini-1.5-flash if primary model stays unavailable.
    """
    client = _get_client()
    tool_config = types.GenerateContentConfig(
        tools=[types.Tool(google_search=types.GoogleSearch())] if use_search else [],
        temperature=0.2 if use_search else 0.0,
    )

    models_to_try = [config.GEMINI_MODEL, "gemini-3.1-flash-lite"]

    for model in models_to_try:
        for attempt in range(max_retries):
            try:
                response = client.models.generate_content(
                    model=model,
                    contents=contents,
                    config=tool_config,
                )
                if model != config.GEMINI_MODEL:
                    logger.info("    (used fallback model: %s)", model)
                return response.text
            except Exception as exc:
                exc_str = str(exc)
                is_503 = "503" in exc_str or "UNAVAILABLE" in exc_str
                is_429 = "429" in exc_str or "RESOURCE_EXHAUSTED" in exc_str

                if (is_503 or is_429) and attempt < max_retries - 1:
                    # Respect the retry delay hint from 429 if present
                    delay = base_delay * (2 ** attempt)
                    retry_match = re.search(r"retry[^\d]*(\d+\.?\d*)\s*s", exc_str, re.I)
                    if retry_match:
                        delay = float(retry_match.group(1)) + 2.0
                    logger.warning(
                        "    Gemini %s (attempt %d/%d) — waiting %.0fs...",
                        "rate-limited" if is_429 else "overloaded",
                        attempt + 1, max_retries, delay,
                    )
                    time.sleep(delay)
                else:
                    logger.warning("    Model %s failed: %s", model, exc_str[:120])
                    break

    logger.error("All Gemini models failed — skipping this entry")
    return None


# ── Core two-step pipeline ────────────────────────────────────────────────────

def _search_and_extract(search_prompt: str) -> list[dict]:

    # ── Step 1: search with grounding (natural language response) ─────────────
    search_text = _call_gemini(search_prompt, use_search=True)
    if not search_text:
        return []

    logger.debug("Search output (%d chars): %s...", len(search_text), search_text[:300])
    time.sleep(1.5)

    # ── Step 2: extract to JSON (no grounding) ────────────────────────────────
    extract_prompt = EXTRACT_PROMPT.format(search_text=search_text)
    extract_text = _call_gemini(extract_prompt, use_search=False)
    if not extract_text:
        return []

    time.sleep(config.RATE_LIMIT_DELAY)
    return _extract_json(extract_text)


# ── Public API ────────────────────────────────────────────────────────────────

def search_company(row: dict) -> list[dict]:
    company     = row["Company"]
    careers_url = row.get("careers_url", "")
    cv_track    = row.get("cv_track", "CV1+CV2+CV3")

    logger.info("🔍  Searching company: %s  [%s]", company, cv_track)
    prompt   = _search_prompt_company(company, careers_url, cv_track)
    postings = _search_and_extract(prompt)

    # Ensure company field is always set correctly
    for p in postings:
        if not p.get("company"):
            p["company"] = company

    logger.info("    → %d posting(s) found", len(postings))
    return postings


def search_job_board(row: dict) -> list[dict]:
    board_name = row["Company"]
    board_url  = row.get("careers_url", "")
    cv_track   = row.get("cv_track", "CV1+CV2+CV3")
    notes      = row.get("notes", "")

    logger.info("🌐  Searching job board: %s  [%s]", board_name, cv_track)
    prompt   = _search_prompt_job_board(board_name, board_url, cv_track, notes)
    postings = _search_and_extract(prompt)

    logger.info("    → %d posting(s) found", len(postings))
    return postings


def search_entry(row: dict) -> list[dict]:
    if row.get("source_list") == "job_board":
        return search_job_board(row)
    return search_company(row)
