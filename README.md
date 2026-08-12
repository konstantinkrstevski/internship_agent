# Internship Search Agent

An agentic pipeline that systematically discovers, evaluates, and logs
internship opportunities in Switzerland. Gemini (with Google Search grounding)
handles discovery; Claude handles fit assessment and CV recommendation.

---

## Project structure

```
internship_agent/
├── main.py                  ← entry point / orchestrator
├── config.py                ← all settings in one place
├── requirements.txt
├── .env.example             ← copy to .env and add your keys
├── agent/
│   ├── discovery.py         ← Gemini search agent
│   ├── fit_checker.py       ← Claude fit & critique agent
│   ├── dedup.py             ← SQLite state tracker
│   └── output_writer.py     ← Excel writer
└── data/
    ├── candidate_profile.md          ← your structured profile
    ├── master_seed_list.csv          ← 137 companies + job boards
    ├── Internship_Applications_v2.xlsx  ← your tracking template
    ├── seen_jobs.db                  ← auto-created on first run
    └── agent.log                     ← auto-created on first run
```

---

## Setup

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Add your API keys

```bash
cp .env.example .env
# then edit .env and paste your keys
```

- **Google Gemini key**: https://aistudio.google.com/app/apikey
  - Make sure "Generative Language API" is enabled in your Google Cloud project.
  - The `gemini-2.0-flash` model with Google Search grounding is used — this
    falls under the free tier for moderate usage.

- **Anthropic key**: https://console.anthropic.com/
  - Uses `claude-sonnet-4-6`. Each fit check costs ~$0.003–0.005.
  - A full run of 30 companies discovering 3 postings each ≈ $0.30–0.45.

### 3. Place your data files

Copy into the `data/` directory:
- `candidate_profile.md`          (already prepared)
- `master_seed_list.csv`          (already prepared)
- `Internship_Applications_v2.xlsx` (the v2 template with agent columns)

---

## Running the agent

### Standard run (recommended for daily use)

```bash
python main.py
```

Processes up to 30 seed-list entries (configurable via `MAX_ENTRIES_PER_RUN`
in `config.py`). Companies crawled within the last 7 days are skipped
automatically — run daily and the full list rotates through in ~5 days.

### Common options

```bash
# Process more companies in one go
python main.py --batch 60

# Industrial track only (CV1)
python main.py --track CV1

# Finance/risk track only (CV2)
python main.py --track CV2

# Job boards only (ETH Career Center, jobs.ch, etc.)
python main.py --source job_board

# Test run: discover and assess but DON'T write to Excel
python main.py --dry-run

# Force re-crawl all companies (ignores the 7-day cooldown)
python main.py --reset-crawl

# Combine: dry-run of CV3 consulting companies
python main.py --track CV3 --dry-run
```

---

## Output

New rows are appended to `Internship_Applications_v2.xlsx` with:

| Column | Content |
|--------|---------|
| B | Job title |
| C | Company |
| E | Direct URL to posting |
| F | Job description summary |
| G | `To Apply  [DD.MM.YYYY]` |
| J | CV track recommendation (CV1/CV2/CV3) |
| K | Fit score (Strong / Moderate / Weak) |
| L | Application deadline |
| M | Required documents |
| N | Source portal where posting was found |
| O | Fit notes with key matches and gap flags |

Rows are colour-coded:
- 🟢 Green  → Strong fit
- 🟡 Amber  → Moderate fit
- (Weak matches are not written to Excel)

---

## Cost & rate limits

| Component | Cost estimate |
|-----------|--------------|
| Gemini 2.0 Flash (search grounding) | ~free tier / very cheap |
| Claude claude-sonnet-4-6 per fit check | ~$0.003–0.005 |
| Full run of 30 companies, avg 3 postings each | ~$0.30–0.45 |

The `RATE_LIMIT_DELAY` in `config.py` (default 2 s) prevents hammering the APIs.

---

## Adjusting settings

All key parameters live in `config.py`:

| Setting | Default | What it controls |
|---------|---------|-----------------|
| `MAX_ENTRIES_PER_RUN` | 30 | Companies per run |
| `RECRAWL_AFTER_DAYS` | 7 | How long before re-checking a company |
| `RATE_LIMIT_DELAY` | 2.0 s | Pause between API calls |
| `INCLUDE_FIT_SCORES` | Strong, Moderate | Which scores get written to Excel |
| `GEMINI_MODEL` | gemini-2.0-flash | Swap for gemini-1.5-pro etc. |
| `CLAUDE_MODEL` | claude-sonnet-4-6 | Swap for claude-haiku-4-5 to cut costs |

---

## Keeping the data files fresh

- **master_seed_list.csv**: add new companies anytime — they'll be picked up on
  the next run once you run `dedup.upsert_crawl_log` (or just delete `seen_jobs.db`
  to start fresh).
- **candidate_profile.md**: update whenever your courses, skills or preferences change.
  Claude's fit assessment uses this file directly on every run.

---

## Troubleshooting

**"GOOGLE_API_KEY not set"** → check your `.env` file exists and is in the
project root (same folder as `main.py`).

**Gemini returns empty results** → the career page may be JavaScript-rendered,
making it invisible to Google Search. Consider adding the company to a manual
list and checking their site directly.

**Excel file locked** → close the file in Excel before running the agent.

**JSON parse errors in logs** → usually harmless; the agent falls back to an
empty list or a default assessment. If frequent, bump `temperature` down in
`discovery.py`.
