"""
fit_checker.py — fit & critique agent.

Supports two backends, controlled by config.FIT_CHECKER_BACKEND:
  "gemini"    → uses Gemini 2.5 Flash (free tier, no card needed)
  "claude"    → uses Claude Sonnet/Haiku (requires Anthropic credits)

Switch backend in config.py. Default is "gemini" so the pipeline works
immediately with just a Google API key.

Returned assessment dict schema
────────────────────────────────
{
    "fit_score":          "Strong" | "Moderate" | "Weak",
    "cv_recommendation":  "CV1" | "CV2" | "CV3",
    "cv_reason":          str,
    "key_matches":        list[str],
    "gaps":               list[str],
    "red_flags":          list[str],
    "required_documents": list[str],
    "deadline":           str | None,
    "fit_notes":          str,
}
"""

import json
import logging
import re
import time

import config

logger = logging.getLogger(__name__)

# ── CV variant summaries (shared across both backends) ────────────────────────
CV_SUMMARIES = """
CV1 — Industrial / Operations / Engineering
  Target: Industrial engineering, operations management, project management,
          process optimisation, production planning, manufacturing.
  Headline: "Seeking mandatory internship in industrial engineering,
          operations, or process optimization."
  Coursework highlighted: Production & Operations Management, Econometrics,
          AI in Production Management, Operations Research, Corporate Sustainability.

CV2 — Finance / Risk / Investment
  Target: Finance analytics, risk management, investment, asset management,
          financial controlling, treasury.
  Headline: "Seeking mandatory internship in finance analytics,
          risk, or investment-related roles."
  Coursework highlighted: Finance, Econometrics, Markets & Games,
          Risk & Insurance Economics, Advanced Finance.

CV3 — Consulting / Audit / Advisory
  Target: Management consulting, strategy, audit, digital transformation,
          business analysis.
  Headline: "Seeking mandatory internship in consulting or audit."
  Coursework highlighted: Finance, Econometrics, AI in Production Management,
          Strategic Management, Corporate Sustainability.
"""

# ── Shared prompt builder ─────────────────────────────────────────────────────

def _build_prompt(posting: dict, profile: str) -> str:
    docs_hint = ", ".join(posting.get("required_documents", [])) or "Not specified"
    deadline  = posting.get("deadline") or "Not stated"

    return f"""You are evaluating internship-application fit for a specific candidate.

═══ CANDIDATE PROFILE ═══
{profile}

═══ CV VARIANTS AVAILABLE ═══
{CV_SUMMARIES}

═══ JOB POSTING ═══
Title:    {posting.get("title", "N/A")}
Company:  {posting.get("company", "N/A")}
Location: {posting.get("location", "N/A")}
Deadline: {deadline}
Documents listed: {docs_hint}

Description:
{posting.get("description", "No description provided.")}

═══ ASSESSMENT TASK ═══
1. Assess the overall fit between the candidate and this role.
2. Decide which CV variant to recommend (the one whose headline and
   coursework emphasis best matches what this role asks for).
3. Flag any red flags:
   - Role requires fluent German (candidate is currently A2, B1 soon)
   - Role is not in Switzerland
   - Role appears to require work authorisation the candidate likely lacks
   - Posting appears expired or undated
   - Role is clearly aimed at PhD / postdoc level
4. Extract required documents from the description.
5. Extract or infer the application deadline if mentioned.

Return ONLY this JSON object — no markdown, no explanation, no extra text:
{{
  "fit_score":          "Strong|Moderate|Weak",
  "cv_recommendation":  "CV1|CV2|CV3",
  "cv_reason":          "One sentence: which CV fits best and why.",
  "key_matches":        ["specific match 1", "specific match 2", "..."],
  "gaps":               ["gap or concern 1", "..."],
  "red_flags":          ["critical issue 1 (if any)", "..."],
  "required_documents": ["CV", "Cover Letter", "..."],
  "deadline":           "YYYY-MM-DD or descriptive string, or null",
  "fit_notes":          "2-3 sentence summary for the application tracker."
}}

Scoring:
  Strong   → clear keyword matches, ≥2 CV track alignment, few gaps.
  Moderate → partial overlap, some gaps, candidate could compete with effort.
  Weak     → major mismatch in field, level, language, or location.
"""


# ── JSON extractor (shared) ───────────────────────────────────────────────────

def _extract_json(text: str) -> dict | None:
    text = re.sub(r"```(?:json)?", "", text).strip()
    start = text.find("{")
    if start == -1:
        return None
    depth = 0
    for i, ch in enumerate(text[start:], start=start):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(text[start : i + 1])
                except json.JSONDecodeError as exc:
                    logger.warning("JSON parse failed: %s", exc)
                    return None
    return None


def _fallback(posting: dict) -> dict:
    return {
        "fit_score":          "Moderate",
        "cv_recommendation":  "CV1",
        "cv_reason":          "Fallback — fit check failed, review manually.",
        "key_matches":        [],
        "gaps":               ["Fit check error — review posting manually"],
        "red_flags":          [],
        "required_documents": posting.get("required_documents", ["CV", "Cover Letter"]),
        "deadline":           posting.get("deadline"),
        "fit_notes":          "Fit check failed due to API error. Please review this posting manually.",
    }


# ── Gemini backend ────────────────────────────────────────────────────────────

_gemini_client = None

def _gemini_assess(posting: dict, profile: str) -> dict:
    global _gemini_client
    from google import genai
    from google.genai import types
    import re

    if _gemini_client is None:
        if not config.GOOGLE_API_KEY:
            raise ValueError("GOOGLE_API_KEY not set.")
        _gemini_client = genai.Client(api_key=config.GOOGLE_API_KEY)

    prompt = _build_prompt(posting, profile)
    models_to_try = [config.GEMINI_MODEL, "gemini-3.1-flash-lite"]

    for model in models_to_try:
        for attempt in range(3):
            try:
                from google.genai import types as gtypes
                response = _gemini_client.models.generate_content(
                    model=model,
                    contents=prompt,
                    config=gtypes.GenerateContentConfig(temperature=0.1),
                )
                result = _extract_json(response.text)
                return result if result else _fallback(posting)
            except Exception as exc:
                exc_str = str(exc)
                is_retryable = "503" in exc_str or "429" in exc_str or "UNAVAILABLE" in exc_str or "EXHAUSTED" in exc_str
                if is_retryable and attempt < 2:
                    delay = 10.0 * (2 ** attempt)
                    retry_match = re.search(r"retry[^\d]*(\d+\.?\d*)\s*s", exc_str, re.I)
                    if retry_match:
                        delay = float(retry_match.group(1)) + 2.0
                    logger.warning("Fit-check rate limited — waiting %.0fs...", delay)
                    time.sleep(delay)
                else:
                    logger.warning("Model %s fit-check failed: %s", model, exc_str[:100])
                    break

    logger.error("All models failed for fit check — using fallback")
    return _fallback(posting)


# ── Claude backend ────────────────────────────────────────────────────────────

_claude_client = None

def _claude_assess(posting: dict, profile: str) -> dict:
    global _claude_client
    import anthropic

    if _claude_client is None:
        if not config.ANTHROPIC_API_KEY:
            raise ValueError("ANTHROPIC_API_KEY not set.")
        _claude_client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)

    prompt = _build_prompt(posting, profile)
    try:
        response = _claude_client.messages.create(
            model=config.CLAUDE_MODEL,
            max_tokens=1000,
            messages=[{"role": "user", "content": prompt}],
        )
        result = _extract_json(response.content[0].text)
        return result if result else _fallback(posting)
    except Exception as exc:
        logger.error("Claude fit-check error: %s", exc)
        return _fallback(posting)


# ── Public API ────────────────────────────────────────────────────────────────

def assess_fit(posting: dict, profile: str) -> dict:
    """
    Run fit assessment on a single posting.
    Backend is selected by config.FIT_CHECKER_BACKEND ("gemini" or "claude").
    """
    logger.info(
        "🧠  Assessing fit [%s]: %s @ %s",
        config.FIT_CHECKER_BACKEND.upper(),
        posting.get("title", "?"),
        posting.get("company", "?"),
    )

    if config.FIT_CHECKER_BACKEND == "claude":
        assessment = _claude_assess(posting, profile)
    else:
        assessment = _gemini_assess(posting, profile)

    logger.info(
        "    → Fit: %s | CV: %s | Red flags: %d",
        assessment.get("fit_score"),
        assessment.get("cv_recommendation"),
        len(assessment.get("red_flags", [])),
    )

    time.sleep(config.RATE_LIMIT_DELAY)
    return assessment
