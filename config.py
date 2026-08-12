import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# ── API Keys ──────────────────────────────────────────────────────────────────
GOOGLE_API_KEY    = os.getenv("GOOGLE_API_KEY")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")

# ── Paths ─────────────────────────────────────────────────────────────────────
BASE_DIR        = Path(__file__).parent
DATA_DIR        = BASE_DIR / "data"
EXCEL_PATH      = DATA_DIR / "Internship_Applications_v2.xlsx"
SEED_LIST_PATH  = DATA_DIR / "master_seed_list.csv"
PROFILE_PATH    = DATA_DIR / "candidate_profile.md"
DB_PATH         = DATA_DIR / "seen_jobs.db"

TXT_PATH        = BASE_DIR / "opportunities.txt"

# ── Models ────────────────────────────────────────────────────────────────────
GEMINI_MODEL = "gemini-2.5-flash"   # 1,500 req/day free tier (vs 20 for 2.5-flash)
CLAUDE_MODEL = "claude-sonnet-4-6"

# ── Fit checker backend ───────────────────────────────────────────────────────
# "gemini" → free, uses Google API key only (recommended to start)
# "claude" → better nuance, requires Anthropic credits
FIT_CHECKER_BACKEND = "gemini"

# ── Run settings ──────────────────────────────────────────────────────────────
# How many seed-list entries to process in one run.
# Full list is 137 entries; run in batches to control cost.
MAX_ENTRIES_PER_RUN = 30

# Minimum seconds between consecutive API calls (rate limiting).
RATE_LIMIT_DELAY = 2.0

# Fit scores that get written to the tracker. "Weak" matches are skipped.
INCLUDE_FIT_SCORES = {"Strong", "Moderate"}

# How many days before re-crawling a company already checked (0 = always re-crawl).
RECRAWL_AFTER_DAYS = 7

# Target country shown to both agents in prompts.
TARGET_COUNTRY = "Switzerland"
CURRENT_YEAR   = 2026

# ── Excel column mapping (1-indexed, matching the v2 template) ────────────────
COL_JOB_TITLE   = 2   # B
COL_COMPANY     = 3   # C
COL_DATE_SENT   = 4   # D  (left blank until you apply)
COL_URL         = 5   # E
COL_DESCRIPTION = 6   # F
COL_STATUS      = 7   # G
COL_INTERVIEW   = 8   # H  (blank)
COL_FOLLOW_UP   = 9   # I  (blank)
COL_CV_TRACK    = 10  # J
COL_FIT_SCORE   = 11  # K
COL_DEADLINE    = 12  # L
COL_DOCUMENTS   = 13  # M
COL_SOURCE      = 14  # N
COL_FIT_NOTES   = 15  # O
