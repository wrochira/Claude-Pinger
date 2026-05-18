#!/usr/bin/env python3
"""End-to-end sanity check for the Claude.ai pinger.

Validates dependencies, credentials, network, fires one real ping, and
previews the next few scheduled slots. Safe to run any time — the ping
costs ~1 token.
"""

import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from datetime import datetime

import pinger

PASS = "\033[32m✓\033[0m"
FAIL = "\033[31m✗\033[0m"
INFO = "\033[34m·\033[0m"

failures = 0


def section(title: str) -> None:
    print(f"\n── {title} {'─' * max(2, 54 - len(title))}")


def report(ok: bool | None, msg: str) -> None:
    global failures
    symbol = {True: PASS, False: FAIL, None: INFO}[ok]
    print(f"  {symbol}  {msg}")
    if ok is False:
        failures += 1


# ── Python version ──────────────────────────────────────────────────────────
section("Python version")
v = sys.version_info
report(v >= (3, 11), f"Python {v.major}.{v.minor}.{v.micro} (need ≥3.11)")

# ── Project files ───────────────────────────────────────────────────────────
section("Project files")
base = Path(__file__).parent
for name in ("pinger.py", "Dockerfile", "docker-compose.yml", ".env.example"):
    report((base / name).exists(), name)
env_present = (base / ".env").exists()
report(None, ".env present" if env_present else ".env not present (ok if using env vars directly)")

# ── Configuration ───────────────────────────────────────────────────────────
section("Configuration")
try:
    times = pinger.parse_times(pinger.PING_TIMES_RAW)
    tz = pinger.parse_tz(pinger.TZ_NAME)
except Exception as exc:
    report(False, f"Config parse failed: {exc}")
    sys.exit(1)

report(True, f"PING_TIMES = {','.join(t.strftime('%H:%M') for t in times)}")
report(True, f"PING_MODEL = {pinger.PING_MODEL}")
report(True, f"TZ         = {tz}")
report(True, f"VOLLEY     = {pinger.PING_COUNT} pings × {pinger.PING_INTERVAL_S}s")

# ── Token ───────────────────────────────────────────────────────────────────
section("Token")
if pinger.TOKEN:
    report(True, f"CLAUDE_CODE_OAUTH_TOKEN is set ({len(pinger.TOKEN)} chars, prefix {pinger.TOKEN[:15]}…)")
else:
    report(False, "CLAUDE_CODE_OAUTH_TOKEN is not set")
    print("       Run `claude setup-token` and add it to .env.")
    sys.exit(1)

# ── Network ─────────────────────────────────────────────────────────────────
section("Network")
try:
    probe = urllib.request.Request(
        pinger.MESSAGES_URL,
        data=b"{}",
        method="POST",
        headers={"content-type": "application/json",
                 "anthropic-version": pinger.ANTHROPIC_VERSION},
    )
    urllib.request.urlopen(probe, timeout=10)
    report(True, "api.anthropic.com reachable")
except urllib.error.HTTPError as exc:
    # 401 means we reached the server (no token sent = expected)
    report(exc.code == 401, f"api.anthropic.com responded HTTP {exc.code}"
           + (" (expected auth rejection)" if exc.code == 401 else ""))
except OSError as exc:
    report(False, f"unreachable: {exc}")

# ── Test ping ───────────────────────────────────────────────────────────────
section("Test ping")
print(f"  {INFO}  Sending one minimal ping ({pinger.PING_MODEL}, max_tokens=1)…")
t0 = time.monotonic()
try:
    resp = pinger.send_ping()
    elapsed = time.monotonic() - t0
    usage = resp.get("usage") or {}
    reply = (resp.get("content") or [{}])[0].get("text", "?")
    report(True, f"Ping succeeded in {elapsed:.2f}s")
    report(None, f"model        = {resp.get('model', '?')}")
    report(None, f"tokens       = {usage.get('input_tokens', '?')} in / {usage.get('output_tokens', '?')} out")
    report(None, f"reply        = {reply!r}  stop_reason={resp.get('stop_reason', '?')}")
except Exception as exc:
    report(False, f"Ping failed: {exc}")

# ── Schedule preview ────────────────────────────────────────────────────────
section("Schedule preview")
now = datetime.now(tz)
report(None, f"Now: {now.strftime('%Y-%m-%d %H:%M %Z')}")
print()
cursor = now
for i in range(6):
    cursor = pinger.next_ping_time(times, tz, after=cursor)
    delta = cursor - now
    h, rem = divmod(int(delta.total_seconds()), 3600)
    m = rem // 60
    label = "next" if i == 0 else f"  +{i}"
    print(f"  {INFO}  {label}  {cursor.strftime('%a %Y-%m-%d %H:%M %Z')}  (in {h}h {m:02d}m)")

# ── Summary ─────────────────────────────────────────────────────────────────
section("Summary")
if failures == 0:
    print(f"\n  {PASS}  All checks passed.\n")
else:
    print(f"\n  {FAIL}  {failures} check(s) failed.\n")
    sys.exit(1)
