"""
debug_search.py — shows exactly what Gemini finds for a specific company.
Prints both Step 1 (raw search) and Step 2 (extracted JSON) so you can
see where the pipeline is working or breaking.

Usage:
    python debug_search.py "EY" CV3
    python debug_search.py "McKinsey" CV3
    python debug_search.py "ABB" CV1
"""

import sys
import os
import time
sys.path.insert(0, os.path.dirname(__file__))

from dotenv import load_dotenv
load_dotenv()

from google import genai
from google.genai import types
import config

client = genai.Client(api_key=config.GOOGLE_API_KEY)

company  = sys.argv[1] if len(sys.argv) > 1 else "EY Switzerland"
cv_track = sys.argv[2] if len(sys.argv) > 2 else "CV3"

track_hint = {
    "CV1": "project management, operations, production planning, process optimisation, industrial engineering",
    "CV2": "finance, risk, investment, financial analytics, asset management, controlling",
    "CV3": "consulting, audit, strategy, advisory, digital transformation, business analysis",
}.get(cv_track, "internship")

print(f"\n{'='*60}")
print(f"Company : {company}")
print(f"Track   : {cv_track}  ({track_hint})")
print(f"{'='*60}\n")

# ── Step 1: natural language search ──────────────────────────────────────────
search_prompt = f"""Search for currently open internship or Werkstudent positions at {company} in Switzerland.

Check their career page and also search: "{company} internship Switzerland 2026" and "{company} Praktikum Schweiz 2026"

Focus on roles related to: {track_hint}

Describe every open internship or student position you find. For each one include:
- The exact job title
- Location (city in Switzerland)
- The direct URL to that specific posting
- What the role involves and what skills are required
- Application deadline if mentioned
- What documents are required to apply

Be thorough — list everything you find even if it is only a partial match. If you find nothing say so clearly."""

print("STEP 1 — Gemini searching (natural language)...")
print("-"*60)
r1 = client.models.generate_content(
    model=config.GEMINI_MODEL,
    contents=search_prompt,
    config=types.GenerateContentConfig(
        tools=[types.Tool(google_search=types.GoogleSearch())],
        temperature=0.2,
    ),
)
print(r1.text)
print("-"*60)
print(f"Step 1 length: {len(r1.text)} chars\n")

time.sleep(2)

# ── Step 2: extract to JSON ───────────────────────────────────────────────────
extract_prompt = f"""Convert these job search results into a JSON array.
One object per position found. Structure:
[{{"title":"..","company":"{company}","location":"..","url":"..","description":"..","deadline":null,"required_documents":["CV","Cover Letter"],"source_portal":".."}}]

Rules:
- URL must be a real https:// link. Use the company careers page as fallback.
- Only Swiss-based internship / Praktikum / Werkstudent roles.
- If nothing found return [].
- Return ONLY the JSON array, no markdown.

Search results:
---
{r1.text}
---"""

print("STEP 2 — Extracting to JSON...")
print("-"*60)
r2 = client.models.generate_content(
    model=config.GEMINI_MODEL,
    contents=extract_prompt,
    config=types.GenerateContentConfig(temperature=0.0),
)
print(r2.text)
print("-"*60)
