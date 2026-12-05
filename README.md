# North Andhra Job Alert Bot

An async Telegram bot that collects public job notices mentioning Srikakulam, Visakhapatnam (Vizag), Vizianagaram, and nearby towns. New items are deduplicated, formatted for a Telegram channel, and sent as direct-message alerts to subscribers whose filters match.

## What it does

- Checks configurable Google News RSS searches and APSSDC / district recruitment pages.
- Filters for North Andhra place names and job, recruitment, walk-in, job mela, apprenticeship, and placement terms.
- Detects qualification labels from notice text and extracts available dates, venues, and links.
- Stores posted jobs and subscriber preferences in SQLite with asynchronous access.
- Provides `/start`, `/myalerts`, `/latest`, and administrator-only `/postjob` commands.
- Rechecks sources at the configured interval (30 minutes by default) and once at startup.
- Is designed to run as one lightweight Python process on a VPS or a persistent worker service.

### Source coverage

This is an aggregator of the sources configured in `config.py`, not an official all-source employment database. Some local drives are shared only as posters on social media or closed groups, and websites may change their layouts or block automated requests. Check the linked official notice before applying. Add trusted RSS/Atom endpoints or recruitment pages to `RSS_SOURCES` and `WEB_SOURCES` as needed. The scraper isolates source failures so one unavailable page does not stop other checks.

## Requirements

- Python 3.10 or newer
- A Telegram bot token
- A Telegram channel where the bot has administrator rights and permission to post
- A persistent disk for `jobs.sqlite3` (ephemeral hosting filesystems can erase deduplication and subscriber data during redeploys)

## Create the bot and channel

1. In Telegram, open [@BotFather](https://t.me/BotFather), send `/newbot`, follow the prompts, and copy the bot token.
2. Create a Telegram channel (or choose an existing one), add the bot as an administrator, and allow it to post messages.
3. Set `CHANNEL_ID` to the channel's numeric ID (commonly `-100…`) or its `@publicusername`.
   - For a public channel, the `@username` works as the channel ID.
   - For a private channel, forward a channel post to a trusted ID lookup bot or use the Telegram Bot API `getUpdates` flow after adding the bot; private channel IDs usually start with `-100`.
4. Find your numeric Telegram user ID by messaging [@userinfobot](https://t.me/userinfobot). Put that number in `ADMIN_ID`.
5. Start a direct chat with your bot and press **Start**. A bot cannot initiate DMs until the user has started it.

Keep the bot token private. Never commit `.env` or paste a real token into source files.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\\Scripts\\Activate.ps1
pip install -r requirements.txt
cp .env.example .env               # Windows: copy .env.example .env
```

Edit `.env`:

```dotenv
BOT_TOKEN=123456:your_token_from_botfather
CHANNEL_ID=-1001234567890
ADMIN_ID=123456789
CHECK_INTERVAL_MINUTES=30
DATABASE_PATH=jobs.sqlite3
CHANNEL_LINK=
SPONSOR_FOOTER=
```

Run the bot:

```bash
python main.py
```

`CHECK_INTERVAL_MINUTES` accepts values of 5 or greater. The requested standard schedule is 30 minutes. `CHANNEL_LINK` is optional. `SPONSOR_FOOTER` is an optional plain-text footer appended to each channel post.

## Bot usage

- `/start` — subscribe and open the filter picker.
- `/myalerts` — review or change district and qualification filters.
- `/latest` — view up to five recent matching notices.
- `/postjob` — administrator-only manual sponsored/recruiter post.

Send manual notices as one message using exactly this format:

```text
/postjob Walk-in Drive – Production Trainee | Example Industries | Atchutapuram, Visakhapatnam | ITI, Diploma | 12 Dec 2026, 9 AM at Gate 2 | https://example.com/careers | Bring your resume and certificates. Freshers may apply.
```

The post goes to the channel and subscribers whose saved filters match its district and qualification fields. Subscribers can stop alerts by blocking the bot; blocked accounts are deactivated after Telegram reports the block.

## Deploy

Use a **persistent worker/background service** (not a short-lived request-only serverless function): polling and scheduled jobs need the process to remain alive.

### Render

1. Push this repository to GitHub.
2. In Render, create a **Background Worker** connected to the repository.
3. Choose Python, set the build command to `pip install -r requirements.txt`, and start command to `python main.py`.
4. Add `BOT_TOKEN`, `CHANNEL_ID`, and `ADMIN_ID` as environment variables. Set `CHECK_INTERVAL_MINUTES` to `30`.
5. Attach a persistent disk and set `DATABASE_PATH` to a file path on that disk, for example `/var/data/jobs.sqlite3`.

### Railway / VPS

Create a persistent worker/service from the GitHub repository, use `pip install -r requirements.txt` as the install step and `python main.py` as the start command, then add the same environment variables. Mount persistent storage at the configured `DATABASE_PATH`. On a VPS, run it under `systemd`, Docker, or another process supervisor and enable restart-on-failure.

Do not run multiple replicas using the same bot token: Telegram polling allows only one active polling process per token. If running more than one process, use a single polling replica and shared persistent database/coordination.

## Configuration and sources

- `config.py` contains district and town aliases, qualification keywords, RSS feeds, and public pages.
- `CHECK_INTERVAL_MINUTES` controls polling frequency; it defaults to 30.
- `DATABASE_PATH` defaults to `jobs.sqlite3` in the current directory.
- `SPONSOR_FOOTER` should contain only promotion text that you have permission to publish.

The scraper uses a rotating small set of User-Agent strings and per-request timeouts. It does not bypass access controls, paywalls, or robots restrictions. A source that requires JavaScript or changes markup may need an RSS endpoint or parser update.

## Privacy and operation

The database stores Telegram numeric user IDs and selected alert filters. Restrict access to the host and database file. Do not add credentials or private subscriber information to the repository. Follow each source site's terms and verify job details on the official recruitment page before sharing or applying.
