# agent/verifier.py
import logging
import urllib.parse
import urllib.request

logger = logging.getLogger(__name__)

def verify_posting(posting: dict) -> bool:
    url = (posting.get("url") or "").strip()
    title = (posting.get("title") or "").strip().lower()

    # Google search fallback = no real URL was found
    if not url or "google.com/search" in url:
        logger.warning("    ⚠ No real URL: %s", posting.get("title"))
        return False

    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; job-search-bot/1.0)"}
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            if resp.status == 404:
                logger.warning("    ⚠ 404 not found: %s", url)
                return False
            # Any other 2xx or 3xx — page exists, accept it
            logger.info("    ✓ URL live (status %d): %s", resp.status, posting.get("title"))
            return True
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            logger.warning("    ⚠ 404: %s", url)
            return False
        # 403, 429, 5xx etc. = site exists but blocks bots → allow through
        logger.info("    ✓ Site exists (blocked scraping, status %d): %s",
                    exc.code, posting.get("title"))
        return True
    except Exception as exc:
        # URLError, SSL, timeout = can't reach site but it may be real
        # Allow through with warning rather than silently dropping
        logger.warning("    ⚠ Can't reach URL (%s) — allowing through: %s",
                       type(exc).__name__, posting.get("title"))
        return True