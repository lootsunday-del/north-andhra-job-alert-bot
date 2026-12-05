"""Resilient RSS and public-page job aggregator for North Andhra districts."""
from __future__ import annotations

import asyncio
import hashlib
import logging
import random
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlparse

import aiohttp
import feedparser
from bs4 import BeautifulSoup

from config import LOCATION_KEYWORDS, QUALIFICATION_TAGS, RSS_SOURCES, WEB_SOURCES

log = logging.getLogger(__name__)
USER_AGENTS = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/123.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/122.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 13_6) AppleWebKit/605.1.15 Version/17.0 Safari/605.1.15",
)
TIMEOUT = aiohttp.ClientTimeout(total=18, connect=7)


def _detect_location(text: str) -> str:
    lowered = text.casefold()
    matches = []
    for district, aliases in LOCATION_KEYWORDS.items():
        for alias in aliases:
            if re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", lowered):
                matches.append((lowered.find(alias), district))
                break
    return min(matches)[1] if matches else "North Andhra (district to confirm)"


def _detect_qualifications(text: str) -> list[str]:
    lowered = text.casefold()
    found = []
    for label, aliases in QUALIFICATION_TAGS.items():
        if any(re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", lowered) for alias in aliases):
            found.append(label)
    return found or ["Any Qualification"]


def _company(title: str, summary: str, source: str) -> str:
    text = f"{title} {summary}"
    patterns = [r"(?:at|for|by)\s+([A-Z][A-Za-z0-9&.' -]{2,50}?)(?=\s+(?:is|are|will|on|in|for|with|conducts|invites)|[,.;|]|$)",
                r"\b(APSSDC|Andhra Pradesh State Skill Development Corporation|NCS|District Administration)\b"]
    for pattern in patterns:
        match = re.search(pattern, text, re.I)
        if match:
            return re.sub(r"\s+", " ", match.group(1)).strip(" .,-")
    parsed = urlparse(source)
    host = parsed.netloc.lower().removeprefix("www.")
    return host or "Organization not identified"


def _job(title: str, summary: str, url: str, source: str, published: str = "") -> dict:
    clean_title = re.sub(r"\s+", " ", BeautifulSoup(title or "", "html.parser").get_text(" ")).strip()
    clean_summary = re.sub(r"\s+", " ", BeautifulSoup(summary or "", "html.parser").get_text(" ")).strip()
    combined = f"{clean_title} {clean_summary}"
    location = _detect_location(combined)
    normalized_url = url.strip()
    seed = normalized_url or f"{clean_title.casefold()}|{location.casefold()}"
    key = hashlib.sha256(seed.encode("utf-8")).hexdigest()
    date_match = re.search(r"\b(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}|\d{4}-\d{2}-\d{2})\b", combined)
    venue_match = re.search(r"(?:venue|at|location)\s*[:\-]?\s*([^.;]{3,100})", combined, re.I)
    when = date_match.group(0) if date_match else (published or "See official notice")
    venue = venue_match.group(1).strip() if venue_match else "See official notice"
    return {
        "key": key, "title": clean_title or "Job opportunity", "company": _company(clean_title, clean_summary, source),
        "location": location, "qualifications": _detect_qualifications(combined),
        "details": clean_summary[:1200], "url": normalized_url, "date_venue": f"{when} | {venue}",
        "walk_in": bool(re.search(r"walk[ -]?in|job mela|job fair|drive", combined, re.I)),
        "source": source,
    }


class JobScraper:
    def __init__(self) -> None:
        self._session: aiohttp.ClientSession | None = None

    async def __aenter__(self):
        self._session = aiohttp.ClientSession(timeout=TIMEOUT, headers={"Accept": "text/html,application/rss+xml,application/atom+xml,*/*"})
        return self

    async def __aexit__(self, *_exc):
        if self._session:
            await self._session.close()

    async def _get(self, url: str) -> tuple[str, str] | None:
        assert self._session
        try:
            async with self._session.get(url, headers={"User-Agent": random.choice(USER_AGENTS)}, allow_redirects=True) as response:
                if response.status >= 400:
                    log.warning("Source returned HTTP %s: %s", response.status, url)
                    return None
                body = await response.text(errors="replace")
                return body, str(response.url)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as exc:
            log.warning("Could not fetch %s: %s", url, exc)
            return None

    async def fetch_all(self) -> list[dict]:
        jobs: list[dict] = []
        async with self:
            rss_results = await asyncio.gather(*(self._read_rss(name, url) for name, url in RSS_SOURCES), return_exceptions=True)
            page_results = await asyncio.gather(*(self._read_page(name, url) for name, url in WEB_SOURCES), return_exceptions=True)
        for result in [*rss_results, *page_results]:
            if isinstance(result, list):
                jobs.extend(result)
            elif isinstance(result, Exception):
                log.warning("Source task failed safely: %s", result)
        unique = {item["key"]: item for item in jobs}
        return list(unique.values())

    async def _read_rss(self, name: str, url: str) -> list[dict]:
        fetched = await self._get(url)
        if not fetched:
            return []
        body, final_url = fetched
        parsed = feedparser.parse(body)
        results = []
        for entry in parsed.entries[:80]:
            title = entry.get("title", "")
            summary = entry.get("summary", "") or entry.get("description", "")
            link = entry.get("link", "")
            content = f"{title} {summary}"
            if not _is_relevant(content):
                continue
            published = entry.get("published", "") or entry.get("updated", "")
            try:
                dt = parsedate_to_datetime(published)
                published = dt.strftime("%d %b %Y")
            except (TypeError, ValueError, OverflowError):
                pass
            results.append(_job(title, summary, link or final_url, name, published))
        return results

    async def _read_page(self, name: str, url: str) -> list[dict]:
        fetched = await self._get(url)
        if not fetched:
            return []
        body, final_url = fetched
        # Some district pages expose RSS/Atom directly; if so, parse the body as feed.
        parsed = feedparser.parse(body)
        if parsed.entries:
            out = []
            for entry in parsed.entries[:80]:
                title, summary = entry.get("title", ""), entry.get("summary", "")
                if _is_relevant(f"{title} {summary}"):
                    out.append(_job(title, summary, entry.get("link", final_url), name, entry.get("published", "")))
            if out:
                return out
        soup = BeautifulSoup(body, "html.parser")
        out = []
        for anchor in soup.select("a[href]"):
            title = anchor.get_text(" ", strip=True)
            if len(title) < 8 or not _is_relevant(title):
                continue
            link = urljoin(final_url, anchor.get("href", ""))
            if urlparse(link).scheme in {"http", "https"}:
                out.append(_job(title, title, link, name))
        return out[:100]


def _is_relevant(text: str) -> bool:
    lowered = text.casefold()
    if not any(alias in lowered for aliases in LOCATION_KEYWORDS.values() for alias in aliases):
        return False
    return bool(re.search(r"job|recruit|vacanc|career|hiring|walk[ -]?in|mela|drive|employment|outsourc|apprentice|placement", lowered))
