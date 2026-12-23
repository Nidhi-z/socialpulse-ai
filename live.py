#!/usr/bin/env python3
"""Continuous collection: every N minutes pull new Telegram posts, store them, re-analyse, refresh the dashboard.

    export TG_API_ID=... TG_API_HASH=...
    python live.py --channels channel_one channel_two --every 10

Live data goes to its own database (live.db) and its own page (docs/live.html),
so it never mixes with the recorded X dataset (docs/index.html).
The live page reloads itself every minute while live mode is on.
Stop with Ctrl+C. Stored posts are never duplicated, so the history keeps growing.
"""
import argparse
import subprocess
import sys
import time

ap = argparse.ArgumentParser()
ap.add_argument("--channels", nargs="+", required=True)
ap.add_argument("--every", type=int, default=10, help="minutes between updates")
ap.add_argument("--also", nargs="*", default=[], help="extra CSV files (for example your X dataset)")
ap.add_argument("--map", default=None, help="column rename for the extra CSV files")
ap.add_argument("--fast", action="store_true")
a = ap.parse_args()

while True:
    print("\n== fetching Telegram ==")
    subprocess.run([sys.executable, "telegram_fetch.py", "--channels", *a.channels, "--limit", "100", "--out", "data/telegram.csv"])
    cmd = [sys.executable, "pipeline.py", "--input", "data/telegram.csv", *a.also, "--live", "--platform", "telegram",
           "--db", "live.db", "--out", "docs/live_data.js", "--dataset", "Live Telegram"]
    if a.map:
        cmd += ["--map", a.map]   # note: the map applies to all files, so keep column names consistent
    if a.fast:
        cmd.append("--fast")
    print("== analysing ==")
    subprocess.run(cmd)
    print(f"== sleeping {a.every} min (Ctrl+C to stop) ==")
    time.sleep(a.every * 60)