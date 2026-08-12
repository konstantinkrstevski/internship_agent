"""
debug_discovery.py — shows the raw output of both search steps.
Run: python debug_discovery.py
"""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
from dotenv import load_dotenv
load_dotenv()

from google import genai
from google.genai import types
import config

client = genai.Client(api_key=config.GOOGLE_API_KEY)

# ── Step 1: natural language search ──────────────────────────────────────────
search_prompt = """Search jobs.ch for internship positions in Switzerland.
Search for: internship Switzerland project management OR operations OR finance OR consulting

The candidate is an ETH Zürich MSc student looking for a mandatory academic internship
starting as soon as possible anywhere in Switzerland.

List every relevant internship or Praktikum position you find. For each include:
- Exact job title, company, location, direct URL, brief description, deadline."""

print("STEP 1 — Searching jobs.ch (natural language)...")
print("-" * 60)
r1 = client.models.generate_content(
    model=config.GEMINI_MODEL,
    contents=search_prompt,
    config=types.GenerateContentConfig(
        tools=[types.Tool(google_search=types.GoogleSearch())],
        temperature=0.2,
    ),
)
print(r1.text)
print("-" * 60)

# ── Step 2: extract to JSON ───────────────────────────────────────────────────
import time; time.sleep(2)

extract_prompt = f"""Convert these job search results into a JSON array.
One object per position. Structure:
[{{"title":"..","company":"..","location":"..","url":"..","description":"..","deadline":null,"required_documents":["CV"],"source_portal":"jobs.ch"}}]

If nothing found return []. Return ONLY the JSON array.

Search results:
---
{r1.text}
---"""

print("\nSTEP 2 — Extracting to JSON...")
print("-" * 60)
r2 = client.models.generate_content(
    model=config.GEMINI_MODEL,
    contents=extract_prompt,
    config=types.GenerateContentConfig(temperature=0.0),
)
print(r2.text)
print("-" * 60)
