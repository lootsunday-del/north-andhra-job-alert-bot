"""Small async SQLite repository for deduplication and subscriber preferences."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

import aiosqlite


class Database:
    def __init__(self, path: str) -> None:
        self.path = path

    async def initialize(self) -> None:
        async with aiosqlite.connect(self.path) as db:
            await db.execute("PRAGMA journal_mode=WAL")
            await db.execute("""CREATE TABLE IF NOT EXISTS posted_jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_key TEXT NOT NULL UNIQUE,
                url TEXT NOT NULL DEFAULT '',
                title TEXT NOT NULL,
                company TEXT NOT NULL DEFAULT '',
                location TEXT NOT NULL DEFAULT '',
                qualifications TEXT NOT NULL DEFAULT '[]',
                details TEXT NOT NULL DEFAULT '',
                posted_at TEXT NOT NULL
            )""")
            await db.execute("""CREATE TABLE IF NOT EXISTS subscribers (
                user_id INTEGER PRIMARY KEY,
                selected_qualifications TEXT NOT NULL DEFAULT '[]',
                selected_districts TEXT NOT NULL DEFAULT '[]',
                is_active INTEGER NOT NULL DEFAULT 1,
                updated_at TEXT NOT NULL
            )""")
            await db.commit()

    async def has_job(self, job_key: str) -> bool:
        async with aiosqlite.connect(self.path) as db:
            async with db.execute("SELECT 1 FROM posted_jobs WHERE job_key=?", (job_key,)) as cur:
                return await cur.fetchone() is not None

    async def add_job(self, job: dict[str, Any]) -> bool:
        """Return True only for a newly seen job."""
        now = datetime.now(timezone.utc).isoformat()
        quals = json.dumps(job.get("qualifications", []), ensure_ascii=False)
        try:
            async with aiosqlite.connect(self.path) as db:
                await db.execute(
                    "INSERT INTO posted_jobs(job_key,url,title,company,location,qualifications,details,posted_at) VALUES(?,?,?,?,?,?,?,?)",
                    (job["key"], job.get("url", ""), job.get("title", "Untitled opportunity"),
                     job.get("company", ""), job.get("location", ""), quals,
                     job.get("details", ""), now),
                )
                await db.commit()
            return True
        except aiosqlite.IntegrityError:
            return False

    async def get_latest_jobs(self, limit: int = 5) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM posted_jobs ORDER BY id DESC LIMIT ?", (limit,)) as cur:
                rows = await cur.fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["qualifications"] = json.loads(item["qualifications"] or "[]")
            result.append(item)
        return result

    async def save_subscriber(self, user_id: int, qualifications: list[str], districts: list[str]) -> None:
        now = datetime.now(timezone.utc).isoformat()
        async with aiosqlite.connect(self.path) as db:
            await db.execute("""INSERT INTO subscribers(user_id,selected_qualifications,selected_districts,is_active,updated_at)
                VALUES(?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET
                selected_qualifications=excluded.selected_qualifications,
                selected_districts=excluded.selected_districts,is_active=1,updated_at=excluded.updated_at""",
                (user_id, json.dumps(qualifications), json.dumps(districts), 1, now))
            await db.commit()

    async def get_subscriber(self, user_id: int) -> dict[str, Any] | None:
        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM subscribers WHERE user_id=?", (user_id,)) as cur:
                row = await cur.fetchone()
        if not row:
            return None
        data = dict(row)
        data["selected_qualifications"] = json.loads(data["selected_qualifications"] or "[]")
        data["selected_districts"] = json.loads(data["selected_districts"] or "[]")
        data["is_active"] = bool(data["is_active"])
        return data

    async def list_subscribers(self) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM subscribers WHERE is_active=1") as cur:
                rows = await cur.fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["selected_qualifications"] = json.loads(item["selected_qualifications"] or "[]")
            item["selected_districts"] = json.loads(item["selected_districts"] or "[]")
            result.append(item)
        return result

    async def deactivate_subscriber(self, user_id: int) -> None:
        async with aiosqlite.connect(self.path) as db:
            await db.execute("UPDATE subscribers SET is_active=0, updated_at=? WHERE user_id=?",
                             (datetime.now(timezone.utc).isoformat(), user_id))
            await db.commit()
