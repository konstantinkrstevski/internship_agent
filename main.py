"""
main.py — internship search agent orchestrator.

Pipeline per seed-list entry:
  1. Skip if crawled recently (dedup.should_crawl)
  2. Gemini discovery  → list of job postings
  3. Dedup filter      → drop postings seen in previous runs
  4. Claude fit check  → structured assessment per posting
  5. Threshold filter  → skip "Weak" matches
  6. Output writer     → append to opportunities.html
  7. Update DB         → mark job as added / skipped

Usage:
  python main.py                         # default batch (MAX_ENTRIES_PER_RUN)
  python main.py --batch 4               # process 4 companies
  python main.py --track CV1             # only industrial track
  python main.py --track CV2             # only finance track
  python main.py --track CV3             # only consulting/audit track
  python main.py --source company        # skip job boards
  python main.py --source job_board      # job boards only
  python main.py --dry-run               # discover & assess but don't write output
  python main.py --reset-crawl           # clear crawl timestamps (re-crawl all)
"""

import argparse
import logging
import sqlite3
import sys
from pathlib import Path

import pandas as pd

import config
from agent import dedup, discovery, fit_checker, output_writer, verifier


# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(config.DATA_DIR / "agent.log", encoding="utf-8"),
    ],
)
logger = logging.getLogger(__name__)


# ── Helpers ───────────────────────────────────────────────────────────────────

def load_profile() -> str:
    path = config.PROFILE_PATH
    if not path.exists():
        logger.error("Candidate profile not found at %s", path)
        sys.exit(1)
    return path.read_text(encoding="utf-8")


def load_seed_list(track_filter: str | None,
                   source_filter: str | None) -> pd.DataFrame:
    path = config.SEED_LIST_PATH
    if not path.exists():
        logger.error("Seed list not found at %s", path)
        sys.exit(1)

    df = pd.read_csv(path)

    if track_filter:
        df = df[df["cv_track"].str.contains(track_filter, na=False)]

    if source_filter == "company":
        df = df[df["source_list"] != "job_board"]
    elif source_filter == "job_board":
        df = df[df["source_list"] == "job_board"]

    logger.info("Seed list loaded: %d entries after filters", len(df))
    return df


def pre_filter_posting(posting: dict) -> bool:
    """
    Cheap keyword pre-filter before spending an API call on fit checking.
    Returns False (skip) if the posting is obviously irrelevant.
    """
    title    = (posting.get("title")       or "").lower()
    location = (posting.get("location")    or "").lower()
    desc     = (posting.get("description") or "").lower()

    swiss_hint = any(kw in location + desc for kw in [
        "switzerland", "schweiz", "zürich", "zurich", "basel", "bern",
        "geneva", "genf", "zug", "winterthur", "lausanne", "st. gallen",
        "lugano", "lucerne", "luzern", "aarau", "schaffhausen",
    ])
    if not swiss_hint:
        return False

    if any(kw in title + desc for kw in ["phd", "doctorate", "postdoc", "professor"]):
        return False

    return True


# ── Main pipeline ─────────────────────────────────────────────────────────────

def run(args: argparse.Namespace) -> None:
    logger.info("=" * 60)
    logger.info("Internship Agent — starting run")
    logger.info("  Batch size : %d", args.batch)
    logger.info("  Track      : %s", args.track or "all")
    logger.info("  Source     : %s", args.source or "all")
    logger.info("  Dry run    : %s", args.dry_run)
    logger.info("=" * 60)

    # ── Setup ─────────────────────────────────────────────────────────────────
    config.DATA_DIR.mkdir(exist_ok=True)
    dedup.init_db(config.DB_PATH)
    profile = load_profile()
    seed_df = load_seed_list(args.track, args.source)

    # Sync every company in the filtered seed list into crawl_log
    for _, row in seed_df.iterrows():
        dedup.upsert_crawl_log(
            config.DB_PATH,
            company     = row["Company"],
            source_list = row["source_list"],
            careers_url = row.get("careers_url", ""),
        )

    if args.reset_crawl:
        logger.info("--reset-crawl: clearing all crawl timestamps")
        with sqlite3.connect(config.DB_PATH) as conn:
            conn.execute("UPDATE crawl_log SET last_crawled = NULL")

    # Build lookup dict: company name → seed row data
    seed_lookup = {row["Company"]: row.to_dict() for _, row in seed_df.iterrows()}

    # ── Pick which entries to process this run ────────────────────────────────
    # Get ALL pending entries from DB (no limit), then filter to current
    # track/source, then take the batch limit.
    # This prevents industrial companies (registered first) from always
    # blocking CV2/CV3 companies when a track filter is active.
    due_all = dedup.get_pending_companies(
        config.DB_PATH,
        recrawl_after_days = config.RECRAWL_AFTER_DAYS,
        limit              = 9999,
    )
    valid_companies = set(seed_lookup.keys())
    due = [e for e in due_all if e["company"] in valid_companies][:args.batch]

    logger.info("%d entries due for crawling this run", len(due))

    # ── Counters ──────────────────────────────────────────────────────────────
    stats = {
        "companies_crawled": 0,
        "postings_found":    0,
        "postings_new":      0,
        "fit_strong":        0,
        "fit_moderate":      0,
        "fit_weak":          0,
        "rows_written":      0,
        "errors":            0,
    }

    # ── Per-entry pipeline ────────────────────────────────────────────────────
    for entry in due:
        company  = entry["company"]
        row_data = seed_lookup.get(company)
        if row_data is None:
            continue

        # ── Step 1: Discover postings ──────────────────────────────────────────
        try:
            postings = discovery.search_entry(row_data)
        except Exception as exc:
            logger.error("Discovery error for %s: %s", company, exc)
            dedup.update_crawl_log(config.DB_PATH, company, "error", 0)
            stats["errors"] += 1
            continue

        stats["companies_crawled"] += 1
        stats["postings_found"]    += len(postings)

        if not postings:
            dedup.update_crawl_log(config.DB_PATH, company, "no_openings", 0)
            continue

        new_count = 0

        for posting in postings:
            if not posting.get("company"):
                posting["company"] = company

            # ── Step 2: Pre-filter (cheap keyword check) ───────────────────────
            if not pre_filter_posting(posting):
                logger.debug("Pre-filter rejected: %s", posting.get("title"))
                continue

            # ── Step 3: Dedup check ────────────────────────────────────────
            job_hash = dedup.make_job_hash(
                posting.get("company", ""),
                posting.get("title",   ""),
                posting.get("location",""),
            )
            if dedup.is_seen(config.DB_PATH, job_hash):
                continue

            # ── Step 3b: URL verification ──────────────────────────────────
            if not verifier.verify_posting(posting):
                logger.info("    ⏭  Skipping unverified posting: %s", posting.get("title"))
                dedup.mark_seen(
                    config.DB_PATH, job_hash,
                    company   = posting.get("company", company),
                    title     = posting.get("title",   ""),
                    location  = posting.get("location",""),
                    url       = posting.get("url",     ""),
                    fit_score = "unverified",
                    cv_track  = "",
                    status    = "unverified",
                )
                continue    

            new_count             += 1
            stats["postings_new"] += 1

            # ── Step 4: Fit assessment ─────────────────────────────────────────
            try:
                assessment = fit_checker.assess_fit(posting, profile)
            except Exception as exc:
                logger.error("Fit check error for '%s': %s", posting.get("title"), exc)
                stats["errors"] += 1
                continue

            fit_score = assessment.get("fit_score", "Weak")
            stats[f"fit_{fit_score.lower()}"] += 1

            # ── Step 5: Threshold filter ───────────────────────────────────────
            if fit_score not in config.INCLUDE_FIT_SCORES:
                logger.info(
                    "    ⏭  Skipping weak match: %s @ %s",
                    posting.get("title"), company,
                )
                dedup.mark_seen(
                    config.DB_PATH, job_hash,
                    company   = posting.get("company", company),
                    title     = posting.get("title",   ""),
                    location  = posting.get("location",""),
                    url       = posting.get("url",     ""),
                    fit_score = fit_score,
                    cv_track  = assessment.get("cv_recommendation", ""),
                    status    = "skipped_weak",
                )
                continue

            # ── Step 6: Write output ───────────────────────────────────────────
            if not args.dry_run:
                success = output_writer.append_opportunity(posting, assessment)
                if success:
                    stats["rows_written"] += 1
                    dedup.mark_seen(
                        config.DB_PATH, job_hash,
                        company   = posting.get("company", company),
                        title     = posting.get("title",   ""),
                        location  = posting.get("location",""),
                        url       = posting.get("url",     ""),
                        fit_score = fit_score,
                        cv_track  = assessment.get("cv_recommendation", ""),
                        status    = "added",
                    )
                else:
                    stats["errors"] += 1
            else:
                logger.info(
                    "    [DRY RUN] Would add: %s @ %s — %s / %s",
                    posting.get("title"),
                    posting.get("company"),
                    fit_score,
                    assessment.get("cv_recommendation"),
                )
                dedup.mark_seen(
                    config.DB_PATH, job_hash,
                    company   = posting.get("company", company),
                    title     = posting.get("title",   ""),
                    location  = posting.get("location",""),
                    url       = posting.get("url",     ""),
                    fit_score = fit_score,
                    cv_track  = assessment.get("cv_recommendation", ""),
                    status    = "added",
                )
                stats["rows_written"] += 1

        dedup.update_crawl_log(
            config.DB_PATH, company,
            status         = "ok",
            postings_found = new_count,
        )

    # ── Summary ───────────────────────────────────────────────────────────────
    logger.info("")
    logger.info("=" * 60)
    logger.info("Run complete")
    logger.info("  Companies crawled  : %d", stats["companies_crawled"])
    logger.info("  Postings found     : %d", stats["postings_found"])
    logger.info("  New (not seen)     : %d", stats["postings_new"])
    logger.info("  Fit — Strong       : %d", stats["fit_strong"])
    logger.info("  Fit — Moderate     : %d", stats["fit_moderate"])
    logger.info("  Fit — Weak (skip)  : %d", stats["fit_weak"])
    logger.info("  Rows written       : %d", stats["rows_written"])
    logger.info("  Errors             : %d", stats["errors"])
    if not args.dry_run:
        to_apply = output_writer.count_to_apply()
        logger.info("  'To Apply' total   : %d", to_apply)
    logger.info("=" * 60)


# ── CLI ───────────────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Internship search agent — discovers, scores, and logs opportunities."
    )
    parser.add_argument(
        "--batch", type=int, default=config.MAX_ENTRIES_PER_RUN,
        help=f"Companies to process this run (default: {config.MAX_ENTRIES_PER_RUN})"
    )
    parser.add_argument(
        "--track", type=str, default=None,
        choices=["CV1", "CV2", "CV3"],
        help="Restrict to a single CV track (default: all tracks)"
    )
    parser.add_argument(
        "--source", type=str, default=None,
        choices=["company", "job_board"],
        help="Restrict to a source type (default: both)"
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Discover and assess but do NOT write output files"
    )
    parser.add_argument(
        "--reset-crawl", action="store_true",
        help="Clear crawl timestamps so all companies are re-crawled"
    )
    return parser.parse_args()


if __name__ == "__main__":
    run(parse_args())