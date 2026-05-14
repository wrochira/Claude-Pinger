#!/usr/bin/env python3
"""
Test script for the Claude.ai Pinger.

Runs all checks end-to-end and fires one real ping. Safe to run at any
time — the ping consumes a negligible amount of your usage allowance.

Usage:
    python test.py
"""

import os
import sys
import time
import json
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from datetime import datetime, timedelta, time as dt_time

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

MESSAGES_URL  = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VER = "2023-06-01"

PASS = "\033[32m✓\033[0m"
FAIL = "\033[31m✗\033[0m"
WARN = "\033[33m!\033[0m"
INFO = "\033[34m·\033[0m"

results: list[tuple[bool | None, str]] = []   # (passed, message); None = info


def check(passed: bool, msg: str) -> bool:
    results.append((passed, msg))
    symbol = PASS if passed else FAIL
    print(f"  {symbol}  {msg}")
    return passed


def info(msg: str) -> None:
    results.append((None, msg))
    print(f"  {INFO}  {msg}")


def section(title: str) -> None:
    print(f"\n── {title} {'─' * (54 - len(title))}")


# ── 1. Python version ─────────────────────────────────────────────────────────

section("Python version")
ver = sys.version_info
check(
    ver >= (3, 11),
    f"Python {ver.major}.{ver.minor}.{ver.micro} "
    f"({'ok — 3.11+ required' if ver >= (3, 11) else 'FAIL — need 3.11+'})",
)

# ── 2. pinger.py present ──────────────────────────────────────────────────────

section("Project files")
import pathlib
base = pathlib.Path(__file__).parent
for fname in ("pinger.py", "Dockerfile", "docker-compose.yml", ".env.example"):
    check((base / fname).exists(), fname)

env_file = base / ".env"
if env_file.exists():
    info(".env file found")
else:
    results.append((None, ".env not present (ok if using env vars directly)"))
    print(f"  {WARN}  .env not present (ok if using env vars directly)")

# ── 3. Token ──────────────────────────────────────────────────────────────────

section("Token")

token = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "").strip()

if token:
    check(True, f"CLAUDE_CODE_OAUTH_TOKEN is set ({len(token)} chars, prefix {token[:15]}…)")
else:
    check(False, "CLAUDE_CODE_OAUTH_TOKEN is not set")
    print(f"\n  {FAIL}  Cannot continue without a token.")
    print("       Run `claude setup-token` and add the result to .env.")
    sys.exit(1)

# ── 4. Network connectivity ───────────────────────────────────────────────────

section("Network connectivity")

try:
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=b"{}",
        method="POST",
        headers={"content-type": "application/json",
                 "anthropic-version": ANTHROPIC_VER},
    )
    urllib.request.urlopen(req, timeout=10)
    # A 200 with no auth would be surprising, but handle it.
    check(True, "api.anthropic.com reachable")
except urllib.error.HTTPError as exc:
    # 401 means we reached the server (no token sent = expected)
    check(
        exc.code == 401,
        f"api.anthropic.com reachable (HTTP {exc.code} — "
        f"{'expected auth rejection' if exc.code == 401 else 'unexpected'})",
    )
except OSError as exc:
    check(False, f"api.anthropic.com unreachable: {exc}")

# ── 5. Test ping ──────────────────────────────────────────────────────────────

section("Test ping (real API call)")

print(f"  {INFO}  Sending one minimal ping (claude-haiku-4-5, max_tokens=1)…")

payload = json.dumps({
    "model": "claude-haiku-4-5",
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

t0 = time.monotonic()
try:
    with urllib.request.urlopen(req, timeout=30) as resp:
        elapsed = time.monotonic() - t0
        body = json.loads(resp.read().decode())

    model   = body.get("model", "?")
    in_tok  = body.get("usage", {}).get("input_tokens", "?")
    out_tok = body.get("usage", {}).get("output_tokens", "?")
    tier    = body.get("usage", {}).get("service_tier", "?")
    reply   = body.get("content", [{}])[0].get("text", "?")
    stop    = body.get("stop_reason", "?")

    check(True, f"Ping succeeded in {elapsed:.2f}s")
    info(f"Model:        {model}")
    info(f"Service tier: {tier}")
    info(f"Tokens:       {in_tok} in / {out_tok} out")
    info(f"Reply:        {reply!r}  stop_reason={stop}")

    if tier == "standard" and "haiku" in model.lower():
        info("Tip: verify this appears in your claude.ai usage dashboard to")
        info("     confirm it counts against your subscription window.")

except urllib.error.HTTPError as exc:
    elapsed = time.monotonic() - t0
    try:
        err = json.loads(exc.read().decode()).get("error", {})
    except Exception:
        err = {}
    msg = err.get("message", str(exc))

    if exc.code == 401:
        check(False, f"Token rejected (401): {msg}")
        print(f"\n       Re-run `claude setup-token` and update CLAUDE_CODE_OAUTH_TOKEN.")
    elif exc.code in (429, 529):
        check(False, f"Rate limited (HTTP {exc.code}): {msg}")
    elif exc.code >= 500:
        check(False, f"Server error (HTTP {exc.code}): {msg}")
    else:
        check(False, f"HTTP {exc.code}: {msg}")

except OSError as exc:
    check(False, f"Network error: {exc}")

# ── 6. Scheduling preview ─────────────────────────────────────────────────────

section("Scheduling preview")

ping_times_raw = os.environ.get("PING_TIMES", "05:00,10:00,15:00,20:00")
ping_times: list[dt_time] = []
try:
    for part in ping_times_raw.split(","):
        part = part.strip()
        if part:
            h, m = part.split(":")
            ping_times.append(dt_time(int(h), int(m)))
    ping_times = sorted(set(ping_times))
    check(True, f"PING_TIMES = {ping_times_raw!r} → {[t.strftime('%H:%M') for t in ping_times]}")
except (ValueError, TypeError):
    check(False, f"PING_TIMES={ping_times_raw!r} is not valid comma-separated HH:MM times")
    ping_times = [dt_time(5, 0), dt_time(10, 0), dt_time(15, 0), dt_time(20, 0)]

tz_name = os.environ.get("TZ", "UTC")
try:
    tz = ZoneInfo(tz_name)
    check(True, f"Timezone: {tz_name}")
except ZoneInfoNotFoundError:
    check(False, f"Unknown timezone: {tz_name!r}")
    tz = ZoneInfo("UTC")

now = datetime.now(tz)
info(f"Current time: {now.strftime('%Y-%m-%d %H:%M %Z')}")

# Find next 6 pings
print()
upcoming: list[datetime] = []
for day_offset in range(3):
    date = (now + timedelta(days=day_offset)).date()
    for t in ping_times:
        candidate = datetime(date.year, date.month, date.day,
                             t.hour, t.minute, 0, tzinfo=tz)
        if candidate > now:
            upcoming.append(candidate)
        if len(upcoming) == 6:
            break
    if len(upcoming) == 6:
        break

for i, t in enumerate(upcoming):
    delta = t - now
    h, rem = divmod(int(delta.total_seconds()), 3600)
    m = rem // 60
    label = "next" if i == 0 else f"  +{i}"
    print(f"  {INFO}  {label}  {t.strftime('%a %Y-%m-%d %H:%M %Z')}  (in {h}h {m:02d}m)")

# ── Summary ───────────────────────────────────────────────────────────────────

section("Summary")

passed  = sum(1 for r, _ in results if r is True)
failed  = sum(1 for r, _ in results if r is False)
total   = passed + failed

if failed == 0:
    print(f"\n  {PASS}  All {total} checks passed. The pinger is ready.\n")
else:
    print(f"\n  {FAIL}  {failed}/{total} checks failed — see above.\n")
    sys.exit(1)
