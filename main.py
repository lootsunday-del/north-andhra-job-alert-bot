"""North Andhra Job Alert Bot entry point."""
from __future__ import annotations

import asyncio
import logging
import signal
from contextlib import suppress

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from telegram.ext import Application

from bot_handlers import notify_subscribers, register_handlers
from config import Settings
from database import Database
from formatter import format_job
from scraper import JobScraper

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("north_andhra_jobs")


async def run_scrape(application: Application) -> None:
    settings: Settings = application.bot_data["settings"]
    db: Database = application.bot_data["db"]
    log.info("Starting job source check")
    jobs = await JobScraper().fetch_all()
    posted = 0
    for job in jobs:
        # Exclude vaguely related items without a supported target district match.
        if job.get("location") == "North Andhra (district to confirm)":
            continue
        if await db.has_job(job["key"]):
            continue
        try:
            await application.bot.send_message(
                chat_id=settings.channel_id,
                text=format_job(job, settings.sponsor_footer),
                parse_mode="HTML",
                disable_web_page_preview=True,
            )
            if not await db.add_job(job):
                continue
            posted += 1
            await notify_subscribers(application, job)
        except Exception:
            # Unposted notices are left out of the dedupe table and retried at the next run.
            log.exception("Posting failed for job key %s", job.get("key"))
    log.info("Source check complete: %d candidates, %d newly posted", len(jobs), posted)


async def main() -> None:
    settings = Settings.from_env()
    db = Database(settings.database_path)
    await db.initialize()
    application = Application.builder().token(settings.bot_token).build()
    application.bot_data["settings"] = settings
    application.bot_data["db"] = db
    register_handlers(application)

    scheduler = AsyncIOScheduler(timezone="UTC")
    scheduler.add_job(run_scrape, "interval", minutes=settings.check_interval_minutes,
                      args=[application], id="north-andhra-job-scraper", max_instances=1,
                      coalesce=True, misfire_grace_time=120)
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        with suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop_event.set)

    await application.initialize()
    await application.start()
    if application.updater is None:
        raise RuntimeError("Polling updater is unavailable")
    await application.updater.start_polling(drop_pending_updates=True, allowed_updates=["message", "callback_query"])
    scheduler.start()
    # Run once immediately on startup; periodic checks follow at the configured interval.
    asyncio.create_task(run_scrape(application), name="initial-job-scrape")
    log.info("Bot is running; source checks repeat every %s minutes", settings.check_interval_minutes)
    try:
        await stop_event.wait()
    finally:
        scheduler.shutdown(wait=False)
        await application.updater.stop()
        await application.stop()
        await application.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
