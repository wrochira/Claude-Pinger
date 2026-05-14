#!/usr/bin/env python3
"""
Claude.ai Pinger

Keeps a rolling 5-hour usage window active on a Claude.ai Pro/Max subscription
by sending a minimal ping at fixed times each day.

The default schedule pings at 05:00, 10:00, 15:00, and 20:00 local time.
Times are specified in HH:MM format via PING_TIMES and need not fall on the hour.
The 8 PM window closes at 1 AM, leaving a natural quiet gap until 5 AM.
This ensures the schedule is identical every day with no drift.

Authentication:
  Set CLAUDE_CODE_OAUTH_TOKEN in your .env file.
  Obtain the token by running `claude setup-token` in the Claude Code CLI; it
  is valid for one year and requires no further renewal until it expires.

Environment variables:
  CLAUDE_CODE_OAUTH_TOKEN   1-year OAuth token from `claude setup-token` (required)
  PING_TIMES                Comma-separated HH:MM times to ping (default: 05:00,10:00,15:00,20:00)
  PING_MODEL                Model to use (default: claude-haiku-4-5)
  LOG_LEVEL                 DEBUG / INFO / WARNING / ERROR (default: INFO)
"""

import os
import sys
import json
import time
import logging
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from datetime import datetime, timedelta, time as dt_time

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# ── Configuration ─────────────────────────────────────────────────────────────

def _parse_ping_times() -> list[dt_time]:
    raw = os.environ.get("PING_TIMES", "05:00,10:00,15:00,20:00")
    parsed = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            h, m = part.split(":")
            parsed.append(dt_time(int(h), int(m)))
        except (ValueError, TypeError):
            raise ValueError(
                f"PING_TIMES must be comma-separated HH:MM times, got invalid entry: {part!r}"
            )
    if not parsed:
        raise ValueError("PING_TIMES must contain at least one time.")
    return sorted(set(parsed))

PING_TIMES: list[dt_time] = _parse_ping_times()
PING_MODEL: str       = os.environ.get("PING_MODEL", "claude-haiku-4-5")
LOG_LEVEL: str        = os.environ.get("LOG_LEVEL", "INFO").upper()

MESSAGES_URL   = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VER  = "2023-06-01"
RETRY_ATTEMPTS = 3
RETRY_DELAY_S  = 30   # seconds between retries on transient errors

# ── Logging ───────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s %(levelname)-8s %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    stream=sys.stdout,
)
log = logging.getLogger("pinger")

# ── Timezone ──────────────────────────────────────────────────────────────────

def _local_tz() -> ZoneInfo:
    tz_name = os.environ.get("TZ", "")
    if tz_name:
        try:
            return ZoneInfo(tz_name)
        except ZoneInfoNotFoundError:
            log.warning("Unknown TZ=%r — falling back to UTC.", tz_name)
    return ZoneInfo("UTC")

LOCAL_TZ = _local_tz()

# ── Token retrieval ───────────────────────────────────────────────────────────

def get_token() -> str:
    """Return the OAuth token from the environment."""
    return os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "").strip()

# ── Ping ──────────────────────────────────────────────────────────────────────

class PingResult:
    SUCCESS        = "success"
    TOKEN_EXPIRED  = "token_expired"
    RATE_LIMITED   = "rate_limited"
    SERVER_ERROR   = "server_error"
    NETWORK_ERROR  = "network_error"
    UNKNOWN_ERROR  = "unknown_error"


def send_ping(token: str) -> tuple[str, str]:
    """
    Send one minimal ping.

    Returns (PingResult constant, detail message).
    """
    payload = json.dumps({
        "model": PING_MODEL,
        "max_tokens": 1,
        "messages": [{"role": "user", "content": "."}],
    }).encode()

    req = urllib.request.Request(
        MESSAGES_URL,
        data=payload,
        method="POST",
        headers={
            "authorization": f"Bearer {token}",
            "anthropic-version": ANTHROPIC_VER,
            "content-type": "application/json",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = json.loads(resp.read().decode())
            model   = body.get("model", "?")
            in_tok  = body.get("usage", {}).get("input_tokens", "?")
            out_tok = body.get("usage", {}).get("output_tokens", "?")
            return PingResult.SUCCESS, f"model={model} in={in_tok} out={out_tok}"

    except urllib.error.HTTPError as exc:
        try:
            body    = json.loads(exc.read().decode())
            err_msg = body.get("error", {}).get("message", str(exc))
        except Exception:
            err_msg = str(exc)

        if exc.code == 401:
            return PingResult.TOKEN_EXPIRED, err_msg
        if exc.code == 529:
            return PingResult.RATE_LIMITED, f"HTTP {exc.code}: {err_msg}"
        if exc.code == 429:
            return PingResult.RATE_LIMITED, f"HTTP {exc.code}: {err_msg}"
        if exc.code >= 500:
            return PingResult.SERVER_ERROR, f"HTTP {exc.code}: {err_msg}"
        return PingResult.UNKNOWN_ERROR, f"HTTP {exc.code}: {err_msg}"

    except OSError as exc:
        return PingResult.NETWORK_ERROR, str(exc)


def ping_with_retry() -> bool:
    """
    Attempt a ping, retrying on transient errors.
    Returns True if the ping ultimately succeeded.
    """
    for attempt in range(1, RETRY_ATTEMPTS + 1):
        token = get_token()
        if not token:
            log.error(
                "CLAUDE_CODE_OAUTH_TOKEN is not set.\n"
                "  Run `claude setup-token` to generate a 1-year token,\n"
                "  then add it to your .env file as CLAUDE_CODE_OAUTH_TOKEN=<token>."
            )
            return False

        result, detail = send_ping(token)

        if result == PingResult.SUCCESS:
            log.info("Ping succeeded. %s", detail)
            return True

        if result == PingResult.TOKEN_EXPIRED:
            log.error(
                "Token rejected (401 — expired or invalid). %s\n"
                "  Re-run `claude setup-token` and update CLAUDE_CODE_OAUTH_TOKEN.",
                detail,
            )
            return False  # No point retrying — the token won't fix itself.

        if result == PingResult.RATE_LIMITED:
            log.warning("Rate limited — skipping this ping. %s", detail)
            return False  # not a failure, just skip

        if result in (PingResult.SERVER_ERROR, PingResult.NETWORK_ERROR):
            log.warning(
                "%s on attempt %d/%d: %s",
                result, attempt, RETRY_ATTEMPTS, detail,
            )
            if attempt < RETRY_ATTEMPTS:
                log.info("Retrying in %ds…", RETRY_DELAY_S)
                time.sleep(RETRY_DELAY_S)
            continue

        log.error("Unexpected error: %s — %s", result, detail)
        return False

    log.error("All %d ping attempts failed.", RETRY_ATTEMPTS)
    return False

# ── Scheduling ────────────────────────────────────────────────────────────────

def next_ping_time(after: datetime | None = None) -> datetime:
    """
    Return the next scheduled ping time strictly after `after` (default: now).

    Iterates through PING_TIMES for today, then tomorrow, until a time
    strictly after `after` is found. The schedule is identical every day
    with no drift.
    """
    now = after or datetime.now(LOCAL_TZ)
    for day_offset in range(2):
        date = (now + timedelta(days=day_offset)).date()
        for t in PING_TIMES:
            candidate = datetime(
                date.year, date.month, date.day,
                t.hour, t.minute, 0, tzinfo=LOCAL_TZ,
            )
            if candidate > now:
                return candidate
    # Should never reach here with at least one time configured.
    raise RuntimeError("Could not find next ping time — check PING_TIMES.")


def seconds_until(target: datetime) -> float:
    now = datetime.now(LOCAL_TZ)
    return max(0.0, (target - now).total_seconds())

# ── Main loop ─────────────────────────────────────────────────────────────────

def main() -> None:
    times_str = ", ".join(t.strftime("%H:%M") for t in PING_TIMES)
    log.info(
        "Claude.ai Pinger starting — ping times=%s tz=%s model=%s",
        times_str, LOCAL_TZ, PING_MODEL,
    )

    if not get_token():
        log.warning(
            "CLAUDE_CODE_OAUTH_TOKEN is not set. Will retry when first ping is due.\n"
            "  Run `claude setup-token` and add it to your .env file."
        )

    # Fire the first ping at the next scheduled time.
    target = next_ping_time()
    log.info("First ping scheduled for %s.", target.strftime("%Y-%m-%d %H:%M %Z"))

    while True:
        wait_s = seconds_until(target)

        if wait_s > 60:
            # Sleep in chunks so we respond promptly to system clock adjustments.
            time.sleep(min(wait_s - 10, 60))
            continue

        # We are within 10s of the target — wait the exact remainder.
        if wait_s > 0:
            time.sleep(wait_s)

        log.info("Ping time reached (%s).", target.strftime("%H:%M %Z"))
        ping_with_retry()

        target = next_ping_time()
        log.info("Next ping scheduled for %s.", target.strftime("%Y-%m-%d %H:%M %Z"))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log.info("Interrupted — exiting.")
