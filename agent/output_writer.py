"""
output_writer.py — writes opportunities as linked HTML files.

Structure:
  internship_agent/
    opportunities.html          ← main index, one line per opportunity
    internships/
      abb_project_mgmt_intern_20260807.html
      hitachi_energy_sales_ops_20260807.html
      ...
"""

import logging
import re
import urllib.parse
from datetime import datetime
from pathlib import Path

import config

logger = logging.getLogger(__name__)

# ── Helpers ───────────────────────────────────────────────────────────────────

def _safe(value) -> str:
    if not value:
        return "—"
    return str(value).strip()

def _safe_list(value) -> list:
    if not value:
        return []
    if isinstance(value, list):
        return [str(v) for v in value if v]
    return [str(value)]

def _slugify(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[\s_-]+", "_", text)
    return text[:60]

def _fit_colour(fit: str) -> str:
    return {"Strong": "#2d6a4f", "Moderate": "#b5770d", "Weak": "#c0392b"}.get(fit, "#555")

def _fit_bg(fit: str) -> str:
    return {"Strong": "#d8f3dc", "Moderate": "#fff3cd", "Weak": "#fde8e8"}.get(fit, "#f5f5f5")

def _detail_filename(company: str, title: str) -> str:
    date_str = datetime.now().strftime("%Y%m%d")
    slug = f"{_slugify(company)}_{_slugify(title)}_{date_str}"
    return f"{slug}.html"

def _resolve_url(posting: dict) -> tuple[str, str]:
    """
    Return (url, button_label).
    Falls back to a Google search if no real URL was captured.
    """
    url = (posting.get("url") or "").strip()
    if url and url != "—" and url.startswith("http"):
        return url, "Apply / View posting ↗"
    # Fallback: pre-filled Google search
    query = urllib.parse.quote(
        f'{posting.get("title", "")} {posting.get("company", "")} internship Switzerland'
    )
    return f"https://www.google.com/search?q={query}", "🔍 Search for posting ↗"


# ── Detail page ───────────────────────────────────────────────────────────────

def _render_detail(posting: dict, assessment: dict) -> str:
    fit       = _safe(assessment.get("fit_score"))
    cv        = _safe(assessment.get("cv_recommendation"))
    cv_reason = _safe(assessment.get("cv_reason"))
    matches   = _safe_list(assessment.get("key_matches"))
    gaps      = _safe_list(assessment.get("gaps"))
    flags     = _safe_list(assessment.get("red_flags"))
    docs      = _safe_list(assessment.get("required_documents"))
    deadline  = _safe(assessment.get("deadline"))
    fit_notes = _safe(assessment.get("fit_notes"))
    today     = datetime.now().strftime("%d.%m.%Y %H:%M")

    url, btn_label = _resolve_url(posting)

    def li_items(items):
        if not items:
            return "<li>None identified</li>"
        return "".join(f"<li>{i}</li>" for i in items)

    flags_section = f"""
    <div class="section flags">
      <h3>⚠ Red Flags</h3>
      <ul>{li_items(flags)}</ul>
    </div>""" if flags else ""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>{posting.get("title","?")} — {posting.get("company","?")}</title>
<style>
  body {{ font-family: system-ui, sans-serif; max-width: 760px; margin: 40px auto;
         padding: 0 24px; color: #222; background: #fafafa; }}
  a {{ color: #1a5276; }}
  h1 {{ font-size: 1.4em; margin-bottom: 4px; }}
  .meta {{ color: #666; font-size: 0.9em; margin-bottom: 24px; }}
  .badge {{ display: inline-block; padding: 3px 10px; border-radius: 12px;
            font-weight: 600; font-size: 0.85em;
            color: {_fit_colour(fit)}; background: {_fit_bg(fit)}; }}
  .section {{ margin: 20px 0; padding: 16px; background: #fff;
              border: 1px solid #e0e0e0; border-radius: 6px; }}
  .section h3 {{ margin: 0 0 10px; font-size: 0.95em; color: #444;
                 text-transform: uppercase; letter-spacing: .04em; }}
  ul {{ margin: 0; padding-left: 18px; line-height: 1.7; }}
  .apply-btn {{ display: inline-block; margin: 4px 0 20px;
                padding: 8px 18px; background: #1a5276; color: #fff;
                border-radius: 5px; text-decoration: none; font-size: 0.9em; }}
  .apply-btn:hover {{ background: #154360; }}
  .back {{ font-size: 0.85em; margin-bottom: 20px; display: block; }}
  .flags {{ border-color: #e74c3c; background: #fef9f9; }}
</style>
</head>
<body>

<a class="back" href="../opportunities.html">← Back to all opportunities</a>

<h1>{posting.get("title","?")}</h1>
<div class="meta">
  {posting.get("company","?")} &nbsp;·&nbsp; {posting.get("location","?")}
  &nbsp;·&nbsp; Found {today}
  &nbsp;·&nbsp; <span class="badge">{fit} fit</span>
  &nbsp;·&nbsp; Use <strong>{cv}</strong>
</div>

<a class="apply-btn" href="{url}" target="_blank">{btn_label}</a>

<div class="section">
  <h3>Deadline</h3>
  <p style="margin:0">{deadline}</p>
</div>

<div class="section">
  <h3>Required Documents</h3>
  <ul>{li_items(docs)}</ul>
</div>

<div class="section">
  <h3>Role Description</h3>
  <p style="margin:0; line-height:1.7">{_safe(posting.get("description"))}</p>
</div>

<div class="section">
  <h3>Fit Assessment</h3>
  <p style="margin:0 0 10px; line-height:1.7">{fit_notes}</p>
  <p style="margin:0; color:#555; font-style:italic">{cv_reason}</p>
</div>

<div class="section">
  <h3>✓ Key Matches</h3>
  <ul>{li_items(matches)}</ul>
</div>

<div class="section">
  <h3>⚡ Gaps</h3>
  <ul>{li_items(gaps)}</ul>
</div>

{flags_section}

<div class="section">
  <h3>Source</h3>
  <p style="margin:0">{_safe(posting.get("source_portal"))}</p>
</div>

</body>
</html>"""


# ── Index page ────────────────────────────────────────────────────────────────

def _init_index(index_path: Path) -> None:
    if index_path.exists():
        return
    index_path.write_text("""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Internship Opportunities</title>
<style>
  body { font-family: system-ui, sans-serif; max-width: 820px; margin: 40px auto;
         padding: 0 24px; color: #222; background: #fafafa; }
  h1 { font-size: 1.5em; border-bottom: 2px solid #1a5276; padding-bottom: 8px; }
  table { width: 100%; border-collapse: collapse; margin-top: 16px; }
  th { text-align: left; padding: 8px 12px; background: #1a5276; color: #fff;
       font-size: 0.85em; }
  td { padding: 9px 12px; border-bottom: 1px solid #e8e8e8;
       font-size: 0.9em; vertical-align: top; }
  tr:hover td { background: #f0f4f8; }
  a { color: #1a5276; text-decoration: none; font-weight: 500; }
  a:hover { text-decoration: underline; }
  .badge { display: inline-block; padding: 2px 8px; border-radius: 10px;
           font-size: 0.8em; font-weight: 600; }
  .strong   { color: #2d6a4f; background: #d8f3dc; }
  .moderate { color: #b5770d; background: #fff3cd; }
  .status { color: #888; font-size: 0.82em; }
</style>
</head>
<body>
<h1>🔍 Internship Opportunities</h1>
<table>
<thead>
  <tr>
    <th>Role</th>
    <th>Company</th>
    <th>Fit</th>
    <th>CV</th>
    <th>Deadline</th>
    <th>Found</th>
  </tr>
</thead>
<tbody id="entries">
</tbody>
</table>
</body>
</html>""", encoding="utf-8")


def _append_index_row(index_path: Path, detail_filename: str,
                      posting: dict, assessment: dict) -> None:
    fit       = _safe(assessment.get("fit_score"))
    cv        = _safe(assessment.get("cv_recommendation"))
    deadline  = _safe(assessment.get("deadline"))
    today     = datetime.now().strftime("%d.%m.%Y")
    badge_cls = fit.lower()

    row = (
        f'<tr>'
        f'<td><a href="internships/{detail_filename}">'
        f'{posting.get("title","?")}</a></td>'
        f'<td>{posting.get("company","?")}</td>'
        f'<td><span class="badge {badge_cls}">{fit}</span></td>'
        f'<td>{cv}</td>'
        f'<td>{deadline}</td>'
        f'<td class="status">{today}</td>'
        f'</tr>\n'
    )

    content = index_path.read_text(encoding="utf-8")
    content = content.replace("</tbody>", row + "</tbody>")
    index_path.write_text(content, encoding="utf-8")


# ── Public API ────────────────────────────────────────────────────────────────

def append_opportunity(posting: dict, assessment: dict,
                       txt_path: Path = None) -> bool:
    index_path      = config.BASE_DIR / "opportunities.html"
    internships_dir = config.BASE_DIR / "internships"
    internships_dir.mkdir(parents=True, exist_ok=True)

    _init_index(index_path)

    filename    = _detail_filename(posting.get("company", ""), posting.get("title", ""))
    detail_path = internships_dir / filename
    try:
        detail_path.write_text(
            _render_detail(posting, assessment),
            encoding="utf-8"
        )
    except Exception as exc:
        logger.error("Failed to write detail file: %s", exc)
        return False

    try:
        _append_index_row(index_path, filename, posting, assessment)
    except Exception as exc:
        logger.error("Failed to update index: %s", exc)
        return False

    logger.info(
        "✅  Written: %s @ %s [%s]",
        posting.get("title", "?"),
        posting.get("company", "?"),
        assessment.get("fit_score", "?"),
    )
    return True


def count_to_apply(txt_path: Path = None) -> int:
    index_path = config.BASE_DIR / "opportunities.html"
    try:
        if not index_path.exists():
            return 0
        return index_path.read_text(encoding="utf-8").count("<tr>") - 1
    except Exception:
        return 0