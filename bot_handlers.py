"""Telegram commands, filter preferences, manual postings, and subscriber alerts."""
from __future__ import annotations

import asyncio
import html
import logging
from urllib.parse import urlparse

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.error import Forbidden, TelegramError
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

from config import LOCATION_KEYWORDS, QUALIFICATION_TAGS, Settings
from database import Database
from formatter import format_job

log = logging.getLogger(__name__)


def _selection_keyboard(kind: str, chosen: set[str]) -> InlineKeyboardMarkup:
    values = list(LOCATION_KEYWORDS) if kind == "d" else list(QUALIFICATION_TAGS)
    rows = []
    for i in range(0, len(values), 2):
        rows.append([InlineKeyboardButton(("✅ " if v in chosen else "▫️ ") + v, callback_data=f"{kind}:{v}") for v in values[i:i + 2]])
    rows.append([InlineKeyboardButton("Continue →", callback_data="nav:q" if kind == "d" else "save")])
    return InlineKeyboardMarkup(rows)


def _home_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("Choose districts", callback_data="nav:d")],
                                 [InlineKeyboardButton("Choose qualifications", callback_data="nav:q")],
                                 [InlineKeyboardButton("Save my alerts", callback_data="save")]])


def _matches(job: dict, districts: list[str], qualifications: list[str]) -> bool:
    location = str(job.get("location", "")).casefold()
    if districts and not any(d.casefold() in location for d in districts):
        return False
    selected = {q.casefold() for q in qualifications}
    if not selected or "any qualification" in selected:
        return True
    actual = {str(q).casefold() for q in (job.get("qualifications") or [])}
    return "any qualification" in actual or bool(selected & actual)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or not update.message:
        return
    subscriber = await context.bot_data["db"].get_subscriber(user.id)
    if subscriber:
        context.user_data["districts"] = set(subscriber["selected_districts"])
        context.user_data["qualifications"] = set(subscriber["selected_qualifications"])
        message = "Welcome back! Choose your districts and qualifications, then save your alert preferences."
    else:
        context.user_data["districts"] = set()
        context.user_data["qualifications"] = set()
        message = ("Welcome to <b>North Andhra Job Alerts</b>!\n"
                   "Select the districts and qualifications you want alerts for. You can change these anytime with /myalerts.")
    await update.message.reply_text(message, parse_mode=ParseMode.HTML, reply_markup=_home_keyboard())


async def myalerts(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or not update.message:
        return
    subscriber = await context.bot_data["db"].get_subscriber(user.id)
    if not subscriber:
        context.user_data["districts"] = set()
        context.user_data["qualifications"] = set()
        await update.message.reply_text("No alert filters saved yet. Choose your preferences below:", reply_markup=_home_keyboard())
        return
    d = ", ".join(subscriber["selected_districts"]) or "All North Andhra districts"
    q = ", ".join(subscriber["selected_qualifications"]) or "All qualifications"
    context.user_data["districts"] = set(subscriber["selected_districts"])
    context.user_data["qualifications"] = set(subscriber["selected_qualifications"])
    await update.message.reply_text(f"<b>Your alert preferences</b>\nDistricts: {html.escape(d)}\nQualifications: {html.escape(q)}",
                                    parse_mode=ParseMode.HTML, reply_markup=_home_keyboard())


async def latest(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.effective_user:
        return
    db: Database = context.bot_data["db"]
    sub = await db.get_subscriber(update.effective_user.id)
    jobs = await db.get_latest_jobs(50)
    filtered = [j for j in jobs if not sub or _matches(j, sub["selected_districts"], sub["selected_qualifications"])][:5]
    if not filtered:
        await update.message.reply_text("No matching jobs have been posted yet. Try /myalerts to update your filters.")
        return
    for job in filtered:
        await update.message.reply_text(format_job(job, context.bot_data["settings"].sponsor_footer),
                                        parse_mode=ParseMode.HTML, disable_web_page_preview=True)


async def postjob(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    settings: Settings = context.bot_data["settings"]
    if not update.effective_user or update.effective_user.id != settings.admin_id:
        if update.message:
            await update.message.reply_text("This command is available to the bot administrator only.")
        return
    if not update.message:
        return
    raw = update.message.text.partition(" ")[2].strip()
    parts = [x.strip() for x in raw.split("|", 6)]
    if len(parts) != 7 or not all(parts[:4]):
        await update.message.reply_text(
            "Format:\n<code>/postjob Title | Organization | District/town | Qualifications | Date / venue | https://apply-link | Details</code>",
            parse_mode=ParseMode.HTML)
        return
    title, company, location, qualifications, date_venue, url, details = parts
    parsed = urlparse(url)
    if parsed.scheme not in {"https", "http"} or not parsed.netloc:
        await update.message.reply_text("The apply or official notice link must be a valid http(s) URL.")
        return
    job = {
        "key": "manual:" + __import__("hashlib").sha256((title + url).encode()).hexdigest(),
        "title": title, "company": company, "location": location,
        "qualifications": [x.strip() for x in qualifications.split(",") if x.strip()],
        "date_venue": date_venue, "url": url, "details": details,
        "walk_in": any(w in (title + details).casefold() for w in ("walk-in", "walk in", "drive", "mela")),
        "hashtags": ["#VizagJobs", "#SrikakulamJobs", "#VizianagaramJobs"],
    }
    db: Database = context.bot_data["db"]
    if await db.has_job(job["key"]):
        await update.message.reply_text("This job link has already been posted.")
        return
    try:
        await context.bot.send_message(settings.channel_id, format_job(job, settings.sponsor_footer),
                                       parse_mode=ParseMode.HTML, disable_web_page_preview=True)
        await db.add_job(job)
    except TelegramError as exc:
        log.exception("Failed to post manual job to channel")
        await update.message.reply_text(f"Could not post to the channel: {html.escape(str(exc))}", parse_mode=ParseMode.HTML)
        return
    await notify_subscribers(context.application, job)
    await update.message.reply_text("Job posted to the channel and matching subscribers have been notified.")


async def callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.from_user:
        return
    await query.answer()
    data = query.data or ""
    context.user_data.setdefault("districts", set())
    context.user_data.setdefault("qualifications", set())
    if data == "nav:d":
        await query.edit_message_text("Select one or more districts:", reply_markup=_selection_keyboard("d", context.user_data["districts"]))
    elif data == "nav:q":
        await query.edit_message_text("Select one or more qualifications:", reply_markup=_selection_keyboard("q", context.user_data["qualifications"]))
    elif data == "save":
        d = sorted(context.user_data["districts"])
        q = sorted(context.user_data["qualifications"])
        await context.bot_data["db"].save_subscriber(query.from_user.id, q, d)
        await query.edit_message_text(
            "✅ Alert preferences saved.\nDistricts: " + html.escape(", ".join(d) or "All North Andhra") +
            "\nQualifications: " + html.escape(", ".join(q) or "All qualifications") +
            "\n\nUse /latest for the latest matching posts and /myalerts to update these settings.", parse_mode=ParseMode.HTML)
    elif data.startswith("d:"):
        value = data[2:]
        if value in LOCATION_KEYWORDS:
            selected = context.user_data["districts"]
            selected.symmetric_difference_update({value})
        await query.edit_message_reply_markup(_selection_keyboard("d", context.user_data["districts"]))
    elif data.startswith("q:"):
        value = data[2:]
        if value in QUALIFICATION_TAGS:
            selected = context.user_data["qualifications"]
            selected.symmetric_difference_update({value})
        await query.edit_message_reply_markup(_selection_keyboard("q", context.user_data["qualifications"]))


async def notify_subscribers(application: Application, job: dict) -> None:
    db: Database = application.bot_data["db"]
    subscribers = await db.list_subscribers()
    for subscriber in subscribers:
        if not _matches(job, subscriber["selected_districts"], subscriber["selected_qualifications"]):
            continue
        try:
            await application.bot.send_message(
                subscriber["user_id"], format_job(job, application.bot_data["settings"].sponsor_footer),
                parse_mode=ParseMode.HTML, disable_web_page_preview=True)
            await asyncio.sleep(0.05)
        except Forbidden:
            await db.deactivate_subscriber(subscriber["user_id"])
        except TelegramError as exc:
            log.warning("DM delivery to %s failed: %s", subscriber["user_id"], exc)


def register_handlers(application: Application) -> None:
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("myalerts", myalerts))
    application.add_handler(CommandHandler("latest", latest))
    application.add_handler(CommandHandler("postjob", postjob))
    application.add_handler(CallbackQueryHandler(callback, pattern=r"^(?:nav:[dq]|save|[dq]:)"))
