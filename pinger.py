#!/usr/bin/env python3
"""Claude.ai Pinger — fires a volley of minimal API pings at scheduled
times to keep a rolling 5-hour usage window open."""

import os
import sys
import json
import time
import logging
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from datetime import datetime, time as dt_time, timedelta

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

MESSAGES_URL      = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"
REQUEST_TIMEOUT_S = 30
SLEEP_CHUNK_S     = 30

TOKEN           = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "").strip()
TZ_NAME         = os.environ.get("TZ", "UTC")
PING_TIMES_RAW  = os.environ.get("PING_TIMES", "05:00,10:00,15:00,20:00")
PING_COUNT      = int(os.environ.get("PING_COUNT", "5"))
PING_INTERVAL_S = float(os.environ.get("PING_INTERVAL_S", "5"))
PING_MODEL      = os.environ.get("PING_MODEL", "claude-haiku-4-5")
LOG_LEVEL       = os.environ.get("LOG_LEVEL", "INFO")

log = logging.getLogger("pinger")


def parse_times(raw: str) -> tuple[dt_time, ...]:
    out: list[dt_time] = []
    for part in (p.strip() for p in raw.split(",")):
        if not part:
            continue
        h, m = part.split(":")
        out.append(dt_time(int(h), int(m)))
    if not out:
        raise ValueError("PING_TIMES must contain at least one HH:MM entry")
    return tuple(sorted(set(out)))


def parse_tz(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        log.warning("Unknown TZ=%r — using UTC.", name)
        return ZoneInfo("UTC")


def send_ping() -> dict:
    """Fire one minimal ping and return the parsed JSON response."""
    req = urllib.request.Request(
        MESSAGES_URL,
        data=json.dumps({
            "model": PING_MODEL,
            "max_tokens": 1,
            "messages": [{"role": "user", "content": "."}],
        }).encode(),
        method="POST",
        headers={
            "authorization": f"Bearer {TOKEN}",
            "anthropic-version": ANTHROPIC_VERSION,
            "content-type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_S) as resp:
        return json.loads(resp.read().decode())


def fire_volley() -> None:
    for i in range(PING_COUNT):
        if i > 0:
            time.sleep(PING_INTERVAL_S)
        log.info("Ping %d/%d", i + 1, PING_COUNT)
        try:
            resp = send_ping()
            usage = resp.get("usage") or {}
            log.info("  ok — model=%s in=%s out=%s",
                     resp.get("model", "?"),
                     usage.get("input_tokens", "?"),
                     usage.get("output_tokens", "?"))
        except Exception as exc:
            log.warning("  failed: %s", exc)


def next_ping_time(
    times: tuple[dt_time, ...],
    tz: ZoneInfo,
    after: datetime | None = None,
) -> datetime:
    now = after if after is not None else datetime.now(tz)
    for offset in range(2):
        date = (now + timedelta(days=offset)).date()
        for t in times:
            candidate = datetime.combine(date, t, tz)
            if candidate > now:
                return candidate
    raise RuntimeError("No future ping time — check PING_TIMES.")


def sleep_until(target: datetime, tz: ZoneInfo) -> None:
    while True:
        remaining = (target - datetime.now(tz)).total_seconds()
        if remaining <= 0:
            return
        time.sleep(min(remaining, SLEEP_CHUNK_S))


def main() -> None:
    logging.basicConfig(
        level=getattr(logging, LOG_LEVEL.upper(), logging.INFO),
        format="%(asctime)s %(levelname)-8s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        stream=sys.stdout,
    )
    times = parse_times(PING_TIMES_RAW)
    tz = parse_tz(TZ_NAME)
    log.info("Pinger starting — times=%s tz=%s model=%s pings=%d×%gs",
             ",".join(t.strftime("%H:%M") for t in times), tz,
             PING_MODEL, PING_COUNT, PING_INTERVAL_S)
    if not TOKEN:
        log.warning("CLAUDE_CODE_OAUTH_TOKEN not set — pings will fail.")
    while True:
        target = next_ping_time(times, tz)
        log.info("Next slot at %s.", target.strftime("%Y-%m-%d %H:%M %Z"))
        sleep_until(target, tz)
        log.info("Slot reached.")
        fire_volley()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log.info("Interrupted — exiting.")
