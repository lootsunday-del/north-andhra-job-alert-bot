"""Safe HTML formatting for Telegram posts."""
from __future__ import annotations

import html
from urllib.parse import urlparse


def _safe(value: object, fallback: str = "Not specified") -> str:
    text = str(value or "").strip()
    return html.escape(text, quote=True) if text else fallback


def format_job(job: dict, sponsor_footer: str = "") -> str:
    title = _safe(job.get("title"), "Job opportunity")
    company = _safe(job.get("company"))
    location = _safe(job.get("location"))
    qualifications = job.get("qualifications") or []
    qualifications_text = _safe(", ".join(qualifications), "Check the details")
    details = _safe(job.get("details"), "See the official notice for full details.")
    date_venue = _safe(job.get("date_venue"))
    url = str(job.get("url") or "").strip()
    safe_link = ""
    if url:
        parsed = urlparse(url)
        if parsed.scheme in {"http", "https"} and parsed.netloc:
            safe_link = f'<a href="{html.escape(url, quote=True)}">Open official notice / apply</a>'
    hashtags = list(job.get("hashtags") or ["#VizagJobs", "#SrikakulamJobs", "#VizianagaramJobs"])
    if job.get("walk_in"):
        hashtags.append("#WalkInDrive")
    hashtags_text = " ".join(html.escape(tag if str(tag).startswith("#") else f"#{tag}") for tag in hashtags)
    footer = f"\n\n{html.escape(sponsor_footer, quote=True)}" if sponsor_footer else ""
    return (
        f"<b>📢 {title}</b>\n\n"
        f"🏢 <b>Organization:</b> {company}\n"
        f"📍 <b>Location:</b> {location}\n"
        f"🎓 <b>Qualification:</b> {qualifications_text}\n"
        f"🗓 <b>Date / Venue:</b> {date_venue}\n\n"
        f"{details}\n\n"
        f"{safe_link + chr(10) if safe_link else ''}"
        f"{hashtags_text}{footer}"
    )
