"""Application settings and configurable public job information sources."""
from __future__ import annotations

import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()

LOCATION_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Srikakulam": ("srikakulam", "etcherla", "pydibhimavaram", "palasa", "tekkali", "rajam"),
    "Visakhapatnam": ("visakhapatnam", "vizag", "gajuwaka", "bheemili", "anakapalli", "atchutapuram", "parawada", "pudimadaka"),
    "Vizianagaram": ("vizianagaram", "parvathipuram", "bobbili", "salur", "cheepurupalli"),
}

QUALIFICATION_TAGS: dict[str, tuple[str, ...]] = {
    "10th": ("10th", "ssc", "tenth class", "class x"),
    "Inter": ("intermediate", "inter pass", "12th", "10+2", "plus two"),
    "ITI": ("iti", "industrial training institute"),
    "Diploma": ("diploma", "polytechnic"),
    "Degree": ("any degree", "degree", "graduate", "graduation", "bachelor"),
    "B.Tech": ("b.tech", "btech", "engineering", "be/b.tech", "b.e."),
    "Pharmacy": ("b.pharm", "bpharm", "m.pharm", "pharmacy", "pharmacist"),
    "Any Qualification": ("any qualification", "any graduate", "all qualifications", "experienced and freshers"),
    "PG": ("post graduate", "postgraduate", "m.tech", "mba", "m.sc", "mca", "pg"),
}

# Public RSS endpoints; deployments can add or remove sources here without code changes.
RSS_SOURCES: tuple[tuple[str, str], ...] = (
    ("Google News – APSSDC North Andhra", "https://news.google.com/rss/search?q=APSSDC+job+mela+OR+job+drive+Andhra+Pradesh&hl=en-IN&gl=IN&ceid=IN:en"),
    ("Google News – Visakhapatnam jobs", "https://news.google.com/rss/search?q=Visakhapatnam+Vizag+walk-in+drive+jobs&hl=en-IN&gl=IN&ceid=IN:en"),
    ("Google News – Srikakulam jobs", "https://news.google.com/rss/search?q=Srikakulam+job+mela+recruitment+jobs&hl=en-IN&gl=IN&ceid=IN:en"),
    ("Google News – Vizianagaram jobs", "https://news.google.com/rss/search?q=Vizianagaram+Parvathipuram+jobs+recruitment&hl=en-IN&gl=IN&ceid=IN:en"),
    ("Google News – AP walk-in and pharma drives", "https://news.google.com/rss/search?q=Andhra+Pradesh+walk-in+drive+pharma+industrial+jobs&hl=en-IN&gl=IN&ceid=IN:en"),
)

# RSS/Atom or HTML pages can be added by operators. HTML sources are parsed as links
# and still pass the same location relevance filter as RSS items.
WEB_SOURCES: tuple[tuple[str, str], ...] = (
    ("APSSDC", "https://www.apssdc.in/"),
    ("District Srikakulam", "https://srikakulam.ap.gov.in/"),
    ("District Visakhapatnam", "https://visakhapatnam.ap.gov.in/"),
    ("District Vizianagaram", "https://vizianagaram.ap.gov.in/"),
)

@dataclass(frozen=True)
class Settings:
    bot_token: str
    channel_id: str
    admin_id: int
    check_interval_minutes: int = 30
    database_path: str = "jobs.sqlite3"
    channel_link: str = ""
    sponsor_footer: str = ""

    @classmethod
    def from_env(cls) -> "Settings":
        token = os.getenv("BOT_TOKEN", "").strip()
        channel = os.getenv("CHANNEL_ID", "").strip()
        admin = os.getenv("ADMIN_ID", "").strip()
        if not token:
            raise RuntimeError("BOT_TOKEN is required. Copy .env.example to .env and configure it.")
        if not channel:
            raise RuntimeError("CHANNEL_ID is required. Add the bot as a channel administrator first.")
        if not admin.isdigit():
            raise RuntimeError("ADMIN_ID must be your numeric Telegram user ID.")
        try:
            interval = max(5, int(os.getenv("CHECK_INTERVAL_MINUTES", "30")))
        except ValueError:
            interval = 30
        return cls(
            bot_token=token,
            channel_id=channel,
            admin_id=int(admin),
            check_interval_minutes=interval,
            database_path=os.getenv("DATABASE_PATH", "jobs.sqlite3").strip() or "jobs.sqlite3",
            channel_link=os.getenv("CHANNEL_LINK", "").strip(),
            sponsor_footer=os.getenv("SPONSOR_FOOTER", "").strip(),
        )
