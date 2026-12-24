#!/usr/bin/env python3
"""Export public Telegram channel posts and their comments to the pipeline's CSV format.

Setup (free):
  1. Log in at https://my.telegram.org with a DEDICATED account, create an app, copy api_id and api_hash.
  2. pip install telethon
  3. export TG_API_ID=123456 TG_API_HASH=abcdef...      (Windows: set TG_API_ID=...)
  4. python telegram_fetch.py --channels channel_one channel_two --limit 300 --out data/telegram.csv

First run asks for your phone number and a login code. Never commit the .session file it creates.
Only public channels. Comments exist only where the channel has a linked discussion group.
"""
import argparse
import asyncio
import csv
import os
from dotenv import load_dotenv


from telethon import TelegramClient
from telethon.errors import FloodWaitError
load_dotenv()

async def main(a):
    client = TelegramClient("tg_session", int(os.environ["TG_API_ID"]), os.environ["TG_API_HASH"])
    rows = []
    async with client:
        for ch in a.channels:
            ent = await client.get_entity(ch)
            print(f"reading @{ch} ...")
            async for m in client.iter_messages(ent, limit=a.limit):
                if not m.text:
                    continue
               
                
                rows.append([m.text, m.date.isoformat(), ch, "", "telegram", ""])
                
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["text", "created_at", "user", "reply_to_user", "platform", "location"])
        w.writerows(rows)
    print(f"wrote {len(rows)} rows to {a.out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--channels", nargs="+", required=True, help="public channel usernames, without @")
    ap.add_argument("--limit", type=int, default=300, help="posts per channel")
    
    ap.add_argument("--out", default="data/telegram.csv")
    asyncio.run(main(ap.parse_args()))
