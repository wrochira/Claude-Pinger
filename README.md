# Claude Pinger

Keeps a rolling 5-hour usage window open on a Claude.ai Pro/Max subscription by firing a short volley of minimal API calls at scheduled times, so you are always mid-window when you start work.

> **Disclaimer:** This project was written with the help of LLMs. Treat it as untrusted until you have reviewed the code and configuration yourself.

## How it works

Claude.ai resets your usage allowance 5 hours after the first message of a session. At each scheduled time the pinger fires a short volley of minimal messages (five pings, 5 s apart by default) so a fresh window is always already open by morning. Pings use the OAuth token Claude Code uses, so they count against your subscription window exactly like a normal Claude.ai message — no Claude Code binary is needed at runtime.

The volley exists because a single ping on the dot can land *just before* the previous window closes (network latency, clock skew). Spreading five pings across 20 s reliably catches the new window.

## Setup

### 1. Generate a token

On a machine where Claude Code is signed in:

```bash
claude setup-token
```

Copy the printed token. It is valid for one year.

### 2. Configure

```bash
cp .env.example .env
# edit .env and paste the token as CLAUDE_CODE_OAUTH_TOKEN=…
```

Set your timezone:

- **Docker:** edit the `TZ` value in `docker-compose.yml` (e.g. `Europe/London`).
- **Standalone:** set `TZ` in `.env` or your shell.

Common values: `Europe/London`, `Europe/Paris`, `America/New_York`, `America/Los_Angeles`, `Asia/Tokyo`.

### 3. Run

**Docker** (recommended — survives reboots):

```bash
docker compose up -d
docker compose logs -f
```

**Standalone Python** (requires Python ≥ 3.11):

```bash
pip install -r requirements.txt   # optional: only python-dotenv
python3 pinger.py
```

### 4. Verify

```bash
python3 test.py
```

Runs an end-to-end check: parses config, probes the API, fires one real ping, and previews the next six scheduled slots.

## Schedule

Default times are **05:00, 10:00, 15:00, 20:00** local time. Four 5-hour windows cover 05:00 through 01:00 the next day:

| Window | Opens | Closes               |
| :----: | :---: | :------------------- |
|   1    | 05:00 | 10:00                |
|   2    | 10:00 | 15:00                |
|   3    | 15:00 | 20:00                |
|   4    | 20:00 | 01:00 (next day)     |

The 01:00 → 05:00 gap is deliberate. Pinging at 01:00 would open a window closing at 06:00, drifting the schedule an hour later each day. The four-ping layout is a fixed point: identical every day, no drift.

## Configuration

| Variable                  | Default                   | Description                                                    |
| :------------------------ | :------------------------ | :------------------------------------------------------------- |
| `CLAUDE_CODE_OAUTH_TOKEN` | —                         | Token from `claude setup-token` (required)                     |
| `TZ`                      | `UTC`                     | IANA timezone for scheduling (e.g. `Europe/London`)            |
| `PING_TIMES`              | `05:00,10:00,15:00,20:00` | Comma-separated `HH:MM` times to ping                          |
| `PING_COUNT`              | `5`                       | Pings fired per slot                                           |
| `PING_INTERVAL_S`         | `5`                       | Seconds between pings within a slot                            |
| `PING_MODEL`              | `claude-haiku-4-5`        | Model to use (Haiku is the smallest / cheapest)                |
| `LOG_LEVEL`               | `INFO`                    | `DEBUG` / `INFO` / `WARNING` / `ERROR`                         |

For Docker, set these in `docker-compose.yml`. For the standalone script, set them in `.env` or your environment.

## Token renewal (once per year)

The `claude setup-token` token expires after one year. When it does, the pinger logs a clear `401` error and stops trying. To renew:

1. Re-run `claude setup-token`.
2. Update `CLAUDE_CODE_OAUTH_TOKEN` in `.env`.
3. Restart:
   - Docker: `docker compose down && docker compose up -d`
   - Standalone: stop and re-run `python3 pinger.py`

## Notes

The Dockerfile `pip install`s the `tzdata` wheel. This is because the `python:slim` base image ships no system tz database, so `ZoneInfo("Europe/London")` would otherwise fail. Python's `zoneinfo` automatically falls back to the `tzdata` PyPI package when the system data isn't available. Standalone Python users don't need this — their OS already has the data.
