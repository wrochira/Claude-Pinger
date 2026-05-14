# Claude Pinger

Keeps a rolling usage window active on your Claude.ai Pro/Max subscription by sending a minimal ping every 5 hours, so you are always mid-window when you start work in the morning.

**Disclaimer:** This project was written with the help of LLMs. Treat it as untrusted until you have reviewed the code and configuration yourself.

## How it works

Claude.ai resets your usage allowance every 5 hours from whenever your first message of a session is sent. This script sends the smallest possible message (one character, one output token) at scheduled intervals so that window is always rolling — you never wait the full 5 hours for a reset.

Pings are sent via the same OAuth mechanism that Claude Code uses, so they count against your subscription window exactly like a normal Claude.ai message. No Claude Code binary is needed in the container.

## One-time setup

### 1. Generate a long-lived OAuth token

The pinger needs a token you can place in configuration. Run the Claude Code CLI (installed and signed in on whatever machine you use for development):

```bash
claude setup-token
```

Copy the token that is printed. It is valid for one year.

### 2. Create your `.env` file

```bash
cp .env.example .env
# Edit .env and paste the token from step 1
```

### 3. Set your timezone

- **Docker:** edit `docker-compose.yml` and set `TZ`, for example:

```yaml
TZ: Europe/London
```

- **Standalone Python:** set `TZ` in `.env` or in your shell environment (same values as above).

Common values: `America/New_York`, `America/Los_Angeles`, `Europe/Berlin`, `Europe/Paris`, `Asia/Tokyo`.


### 4. Build and start

#### Running with Docker

```bash
docker compose up -d
```

Check the logs:

```bash
docker compose logs -f
```

#### Running as a standalone Python script

With your virtual environment activated if you use one:

```bash
python3 pinger.py
```

The script loads variables from `.env` when `python-dotenv` is installed (see `requirements.txt`).

## Schedule

By default the pinger fires at **05:00, 10:00, 15:00, and 20:00** local time every day. The four windows look like this:

| Window | Opens | Closes               |
| :----: | :---: | :------------------- |
|   1    | 05:00 | 10:00                |
|   2    | 10:00 | 15:00                |
|   3    | 15:00 | 20:00                |
|   4    | 20:00 | 01:00 (next day)     |

There is then a natural quiet gap from 01:00 to 05:00. No ping is sent at 01:00 — doing so would open a window that closes at 06:00, nudging the whole schedule an hour later each day. The four-ping layout keeps the schedule identical every day with no drift.

The times are configured via `PING_TIMES` in `docker-compose.yml` for Docker, or the same variable in `.env` / the environment for the standalone script.

## Re-authentication (once per year)

The token from `claude setup-token` expires after one year. When it does, the pinger logs a clear error. Re-run step 1, update `.env`, and restart (for Docker, `docker compose down && docker compose up -d`; for the script, stop and start `pinger.py` again).

## Environment variables

| Variable                  | Default                   | Description                                                         |
| :------------------------ | :------------------------ | :------------------------------------------------------------------ |
| `CLAUDE_CODE_OAUTH_TOKEN` | —                         | Token from `claude setup-token` (required)                          |
| `TZ`                      | UTC                       | Timezone for scheduling (e.g. `Europe/London`)                      |
| `PING_TIMES`              | `05:00,10:00,15:00,20:00` | Comma-separated HH:MM times to ping                                 |
| `PING_MODEL`              | `claude-haiku-4-5`        | Claude model to use (Haiku is smallest)                             |
| `LOG_LEVEL`               | `INFO`                    | Logging verbosity (`DEBUG`/`INFO`/`WARNING`/`ERROR`)                |
