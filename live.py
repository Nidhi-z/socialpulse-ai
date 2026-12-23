#!/usr/bin/env python3
"""Continuous collection: every N minutes pull new Telegram posts, store them, re-analyse, refresh the dashboard.

    export TG_API_ID=... TG_API_HASH=...
    python live.py --channels channel_one channel_two --every 10

Single-cycle test (real Telegram):
    python live.py --channels channel_one --once --fast

Live data goes to its own database (live.db) and its own page (docs/live.html),
so it never mixes with the recorded X dataset (docs/index.html).
The live page refreshes itself every minute while live mode is on.
Stop with Ctrl+C. Stored posts are never duplicated, so the history keeps growing.
"""
import argparse
import collections
import csv
import hashlib
import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
TELEGRAM_FETCH = HERE / "telegram_fetch.py"
PIPELINE = HERE / "pipeline.py"
DEFAULT_CSV = HERE / "data" / "telegram.csv"
DEFAULT_DB = HERE / "live.db"
DEFAULT_OUT = HERE / "docs" / "live_data.js"
REQUIRED_CSV_COLS = ("text", "created_at", "user")
REFRESH_SECONDS = 60
POS_THR = 0.15
NEG_THR = -0.15


def utc_now_str():
    """Current UTC time as a readable ISO-like timestamp."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def hid(user, salt="socialpulse", show=False):
    """Hash usernames the same way pipeline.py does, unless --show-handles is used."""
    if show:
        return str(user)
    return "u_" + hashlib.sha1((salt + str(user)).encode("utf-8")).hexdigest()[:4]


def sentiment_label(score):
    """Convert numeric sentiment (-1..+1) to positive, neutral, or negative."""
    if score is None:
        return "unscored"
    if score > POS_THR:
        return "positive"
    if score < NEG_THR:
        return "negative"
    return "neutral"


def parse_iso(value):
    """Parse an ISO timestamp string into a naive UTC datetime, or return None."""
    if not value:
        return None
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def count_db_posts(db_path):
    """Return total rows in posts table, or 0 if the DB/table does not exist yet."""
    if not db_path.exists():
        return 0
    try:
        with sqlite3.connect(str(db_path)) as conn:
            row = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='posts'"
            ).fetchone()
            if not row:
                return 0
            return int(conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0])
    except sqlite3.Error:
        return 0


def validate_csv(csv_path):
    """Verify a CSV exists, is readable, and has the required columns: text, created_at, user."""
    if not csv_path.exists():
        return False, f"CSV file not found: {csv_path}"
    try:
        with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f)
            header = next(reader, None)
            if not header:
                return False, f"CSV file is empty: {csv_path}"
            cols = {c.strip() for c in header}
            # Skip strict name check when user passes --map in pipeline; caller warns separately.
            missing = [c for c in REQUIRED_CSV_COLS if c not in cols]
            row_count = sum(1 for _ in reader)
            if missing:
                return False, f"CSV missing columns {missing}. Found: {sorted(cols)}"
            return True, row_count
    except Exception as exc:
        return False, f"Could not read CSV {csv_path}: {exc}"


def check_telegram_ready():
    """Check credentials and Telethon without ever printing secret values."""
    problems = []
    api_id = os.environ.get("TG_API_ID", "").strip()
    api_hash = os.environ.get("TG_API_HASH", "").strip()
    if not api_id:
        problems.append("TG_API_ID environment variable is not set")
    elif not api_id.isdigit():
        problems.append("TG_API_ID must be a numeric ID from https://my.telegram.org")
    if not api_hash:
        problems.append("TG_API_HASH environment variable is not set")
    if importlib.util.find_spec("telethon") is None:
        problems.append("Python package 'telethon' is not installed (run: pip install telethon)")
    return problems


def build_live_summary(
    db_path,
    *,
    status="ok",
    error=None,
    synthetic=False,
    channels=None,
    every_min=10,
    last_new_posts=0,
    last_fetch_at=None,
    show_handles=False,
    latest_limit=500,
):
    """Read live.db (stdlib only) and summarize overall sentiment, emotions, timeline, and latest posts."""
    summary = {
        "status": status,
        "error": error,
        "synthetic": bool(synthetic),
        "refresh_seconds": REFRESH_SECONDS,
        "fetch_interval_minutes": int(every_min),
        "channels_requested": list(channels or []),
        "last_fetch_at": last_fetch_at or utc_now_str(),
        "last_new_posts": int(last_new_posts),
        "total_db_posts": 0,
        "telegram_posts": 0,
        "scored_posts": 0,
        "platform_counts": [],
        "sentiment_dist": {"positive": 0, "neutral": 0, "negative": 0, "total": 0},
        "emotion_dist": [],
        "stance_dist": [],
        "overall_timeline": {
            "unit": "D",
            "dates": [],
            "volume": [],
            "mean_sent": [],
            "positive": [],
            "neutral": [],
            "negative": [],
        },
        "latest_posts": [],
        "dedup_note": "Duplicate posts are skipped using UNIQUE (platform, user, text, created_at).",
    }
    if not db_path.exists():
        return summary

    try:
        with sqlite3.connect(str(db_path)) as conn:
            conn.row_factory = sqlite3.Row
            tables = {
                r[0]
                for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            if "posts" not in tables:
                return summary

            summary["total_db_posts"] = int(
                conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
            )
            summary["telegram_posts"] = int(
                conn.execute(
                    "SELECT COUNT(*) FROM posts WHERE LOWER(COALESCE(platform, '')) = 'telegram'"
                ).fetchone()[0]
            )
            p_rows = conn.execute(
                "SELECT COALESCE(NULLIF(LOWER(platform), ''), 'unspecified') AS p, COUNT(*) AS n "
                "FROM posts GROUP BY p ORDER BY n DESC"
            ).fetchall()
            summary["platform_counts"] = [{"name": r["p"], "count": int(r["n"])} for r in p_rows]

            has_scores = "scores" in tables
            if has_scores:
                summary["scored_posts"] = int(
                    conn.execute("SELECT COUNT(*) FROM scores").fetchone()[0]
                )
                pos = neu = neg = 0
                emo_counter = collections.Counter()
                stance_counter = collections.Counter()
                time_points = []

                rows = conn.execute(
                    """
                    SELECT p.created_at, s.sentiment, s.emotion, s.stance
                    FROM posts p
                    JOIN scores s ON s.post_id = p.id
                    """
                ).fetchall()
                for r in rows:
                    sent = float(r["sentiment"]) if r["sentiment"] is not None else None
                    lbl = sentiment_label(sent)
                    if lbl == "positive":
                        pos += 1
                    elif lbl == "negative":
                        neg += 1
                    elif lbl == "neutral":
                        neu += 1
                    if r["emotion"]:
                        emo_counter[str(r["emotion"]).lower()] += 1
                    if r["stance"]:
                        stance_counter[str(r["stance"])] += 1
                    dt = parse_iso(r["created_at"])
                    if dt is not None and sent is not None:
                        time_points.append((dt, sent, lbl))

                summary["sentiment_dist"] = {
                    "positive": pos,
                    "neutral": neu,
                    "negative": neg,
                    "total": pos + neu + neg,
                }
                summary["emotion_dist"] = [
                    {"name": k, "count": int(v)} for k, v in emo_counter.most_common()
                ]
                summary["stance_dist"] = [
                    {"name": k, "count": int(v)} for k, v in stance_counter.most_common()
                ]

                if time_points:
                    min_dt = min(t[0] for t in time_points)
                    max_dt = max(t[0] for t in time_points)
                    span_seconds = (max_dt - min_dt).total_seconds()
                    unit = "D" if span_seconds >= 3 * 86400 else "h"
                    fmt = "%Y-%m-%d" if unit == "D" else "%Y-%m-%d %H:00"
                    buckets = collections.defaultdict(
                        lambda: {"sent_sum": 0.0, "n": 0, "positive": 0, "neutral": 0, "negative": 0}
                    )
                    for dt, sent, lbl in time_points:
                        key = dt.strftime(fmt)
                        b = buckets[key]
                        b["sent_sum"] += sent
                        b["n"] += 1
                        if lbl in ("positive", "neutral", "negative"):
                            b[lbl] += 1
                    ordered_keys = sorted(buckets.keys())
                    summary["overall_timeline"] = {
                        "unit": unit,
                        "dates": ordered_keys,
                        "volume": [buckets[k]["n"] for k in ordered_keys],
                        "mean_sent": [
                            round(buckets[k]["sent_sum"] / buckets[k]["n"], 3)
                            for k in ordered_keys
                        ],
                        "positive": [buckets[k]["positive"] for k in ordered_keys],
                        "neutral": [buckets[k]["neutral"] for k in ordered_keys],
                        "negative": [buckets[k]["negative"] for k in ordered_keys],
                    }

                latest_rows = conn.execute(
                    """
                    SELECT p.id, p.platform, p.user, p.text, p.created_at, p.collected_at,
                           s.sentiment, s.emotion, s.stance, s.sarcasm, s.lang, s.segment
                    FROM posts p
                    LEFT JOIN scores s ON s.post_id = p.id
                    ORDER BY p.created_at DESC, p.id DESC
                    LIMIT ?
                    """,
                    (int(latest_limit),),
                ).fetchall()
            else:
                latest_rows = conn.execute(
                    """
                    SELECT id, platform, user, text, created_at, collected_at,
                           NULL AS sentiment, NULL AS emotion, NULL AS stance,
                           0 AS sarcasm, NULL AS lang, NULL AS segment
                    FROM posts
                    ORDER BY created_at DESC, id DESC
                    LIMIT ?
                    """,
                    (int(latest_limit),),
                ).fetchall()

            latest_posts = []
            for r in latest_rows:
                sent = round(float(r["sentiment"]), 2) if r["sentiment"] is not None else None
                # Keep full original UTF-8 text so search works across the entire post.
                text = str(r["text"] or "").strip()
                latest_posts.append(
                    {
                        "id": int(r["id"]),
                        "text": text,
                        "user": hid(r["user"], show=show_handles),
                        "created_at": str(r["created_at"] or ""),
                        "collected_at": str(r["collected_at"] or ""),
                        "platform": str(r["platform"] or "telegram"),
                        "sentiment": sent,
                        "sentiment_label": sentiment_label(sent),
                        "emotion": str(r["emotion"] or "unscored"),
                        "stance": str(r["stance"] or "Neutral"),
                        "sarcasm": int(r["sarcasm"] or 0),
                        "lang": str(r["lang"] or ""),
                        "segment": str(r["segment"] or ""),
                    }
                )
            summary["latest_posts"] = latest_posts
    except sqlite3.Error as exc:
        summary["status"] = "error"
        summary["error"] = f"Could not read database {db_path.name}: {exc}"

    return summary


def make_empty_payload(dataset_name, synthetic, live_summary, mode="fast"):
    """Build a valid dashboard JSON payload when pipeline.py has not produced analysis yet."""
    return {
        "meta": {
            "dataset": dataset_name,
            "synthetic": bool(synthetic),
            "mode": mode,
            "live": True,
            "generated": utc_now_str(),
            "database": "SQLite",
            "models": {
                "sentiment": "lexicon (fast mode)" if mode == "fast" else "transformer",
                "emotion": "lexicon (fast mode)" if mode == "fast" else "transformer",
                "sarcasm": "rule-based (low confidence)",
            },
            "unit": live_summary["overall_timeline"]["unit"] or "D",
            "start": "",
            "end": "",
            "min_group": 5,
            "segments_from": "not enough posts yet",
            "handles_hidden": True,
            "platforms": [p["name"] for p in live_summary["platform_counts"]] or ["telegram"],
        },
        "kpis": {
            "posts": live_summary["total_db_posts"],
            "users": 0,
            "narratives": 0,
            "mean_sent": 0.0,
            "sarcasm_pct": 0.0,
        },
        "segments": [],
        "keywords": [],
        "narratives": [],
        "posts": {},
        "live": live_summary,
    }


def write_outputs(out_js_path, data):
    """Atomically write both docs/live_data.js and docs/live_data.json."""
    out_js_path.parent.mkdir(parents=True, exist_ok=True)
    out_json_path = out_js_path.with_suffix(".json")
    raw_json = json.dumps(data, ensure_ascii=False)

    tmp_json = out_json_path.with_suffix(".json.tmp")
    tmp_js = out_js_path.with_suffix(".js.tmp")
    tmp_json.write_text(raw_json, encoding="utf-8")
    tmp_js.write_text("window.DATA = " + raw_json + ";\n", encoding="utf-8")
    tmp_json.replace(out_json_path)
    tmp_js.replace(out_js_path)


def read_existing_payload(out_js_path):
    """Load previous live_data.json if present and valid."""
    out_json_path = out_js_path.with_suffix(".json")
    if not out_json_path.exists():
        return None
    try:
        return json.loads(out_json_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def publish_status(out_js_path, db_path, dataset_name, synthetic, mode, **summary_kwargs):
    """Keep existing real dashboard charts if present while updating the live status & DB summary."""
    live_summary = build_live_summary(db_path, synthetic=synthetic, **summary_kwargs)
    existing = read_existing_payload(out_js_path)
    is_real_existing = (
        existing
        and isinstance(existing, dict)
        and existing.get("narratives")
        and not existing.get("meta", {}).get("synthetic")
    )
    if is_real_existing:
        existing.setdefault("meta", {})["live"] = True
        existing["meta"]["generated"] = utc_now_str()
        existing["live"] = live_summary
        write_outputs(out_js_path, existing)
    else:
        payload = make_empty_payload(dataset_name, synthetic, live_summary, mode=mode)
        write_outputs(out_js_path, payload)


def run_cycle(args, channels, db_path, out_js_path, csv_path):
    """Run one complete fetch -> deduplicate/store -> analyse -> enrich/export cycle."""
    fetch_time = utc_now_str()
    synthetic = False
    dataset_name = "Live Telegram"
    mode = "fast" if args.fast else "hf"
    inputs = []

    if not args.no_fetch:
        problems = check_telegram_ready()
        if problems:
            msg = "Cannot fetch Telegram yet: " + "; ".join(problems)
            print(f"\n[error] {msg}")
            publish_status(
                out_js_path, db_path, dataset_name, synthetic, mode,
                status="error", error=msg, channels=channels, every_min=args.every,
                last_fetch_at=fetch_time, show_handles=args.show_handles,
            )
            return False

        print(f"\n== fetching Telegram ({', '.join('@' + c for c in channels)}) ==")
        fetch_cmd = [
            sys.executable, str(TELEGRAM_FETCH),
            "--channels", *channels,
            "--limit", str(args.limit),
            "--out", str(csv_path),
        ]
        fetch_res = subprocess.run(fetch_cmd, cwd=str(HERE))
        if fetch_res.returncode != 0:
            msg = f"telegram_fetch.py exited with code {fetch_res.returncode}."
            print(f"[error] {msg}")
            publish_status(
                out_js_path, db_path, dataset_name, synthetic, mode,
                status="error", error=msg, channels=channels, every_min=args.every,
                last_fetch_at=fetch_time, show_handles=args.show_handles,
            )
            return False

        if not args.map:
            ok, info = validate_csv(csv_path)
            if not ok:
                print(f"[error] {info}")
                publish_status(
                    out_js_path, db_path, dataset_name, synthetic, mode,
                    status="error", error=info, channels=channels, every_min=args.every,
                    last_fetch_at=fetch_time, show_handles=args.show_handles,
                )
                return False
            print(f"   fetched CSV validated ({info} rows)")
            if info == 0:
                msg = "Telegram fetch succeeded but returned 0 text posts."
                print(f"[warning] {msg}")
                publish_status(
                    out_js_path, db_path, dataset_name, synthetic, mode,
                    status="warning", error=msg, channels=channels, every_min=args.every,
                    last_fetch_at=fetch_time, show_handles=args.show_handles,
                )
                return False
        inputs.append(str(csv_path))
    else:
        print("\n== skipping Telegram fetch (--no-fetch) ==")
        if csv_path.exists():
            inputs.append(str(csv_path))

    for extra in args.also:
        extra_path = Path(extra).expanduser()
        if not extra_path.is_absolute():
            extra_path = (HERE / extra_path).resolve()
        if not extra_path.exists():
            msg = f"Extra CSV file not found: {extra_path}"
            print(f"[error] {msg}")
            publish_status(
                out_js_path, db_path, dataset_name, synthetic, mode,
                status="error", error=msg, channels=channels, every_min=args.every,
                last_fetch_at=fetch_time, show_handles=args.show_handles,
            )
            return False
        inputs.append(str(extra_path))

    if args.map and not args.also:
        print("[note] --map applies to all input CSVs; keep column names consistent.")
    elif args.map and args.also and csv_path.exists():
        print("[note] --map applies to ALL CSVs passed to pipeline.py, including data/telegram.csv.")

    before_count = count_db_posts(db_path)
    if not inputs and before_count == 0:
        msg = "No Telegram CSV found and live.db is empty. Set TG_API_ID and TG_API_HASH, then run live.py --channels <name>."
        print(f"[error] {msg}")
        publish_status(
            out_js_path, db_path, dataset_name, synthetic, mode,
            status="empty", error=msg, channels=channels, every_min=args.every,
            last_fetch_at=fetch_time, show_handles=args.show_handles,
        )
        return False

    cmd = [
        sys.executable, str(PIPELINE),
        "--input", *inputs,
        "--live",
        "--platform", "telegram",
        "--db", str(db_path),
        "--out", str(out_js_path),
        "--dataset", dataset_name,
    ]
    if args.map:
        cmd += ["--map", args.map]
    if args.fast:
        cmd.append("--fast")
    if args.show_handles:
        cmd.append("--show-handles")

    print("== analysing with pipeline.py ==")
    pipe_res = subprocess.run(cmd, cwd=str(HERE))
    after_count = count_db_posts(db_path)
    added = max(0, after_count - before_count)
    print(f"   live.db posts: {before_count} -> {after_count} (+{added} new, duplicates skipped)")

    if pipe_res.returncode != 0:
        if 0 < after_count < 50:
            msg = (
                f"Collected {after_count} unique posts in live.db so far. "
                "pipeline.py needs at least 50 posts to detect narratives."
            )
            st = "collecting"
        else:
            msg = f"pipeline.py exited with code {pipe_res.returncode}. Check terminal output above."
            st = "error"
        print(f"[{st}] {msg}")
        publish_status(
            out_js_path, db_path, dataset_name, synthetic, mode,
            status=st, error=msg, channels=channels, every_min=args.every,
            last_new_posts=added, last_fetch_at=fetch_time, show_handles=args.show_handles,
        )
        return False

    data = read_existing_payload(out_js_path)
    if not data:
        msg = f"pipeline.py finished, but {out_js_path.with_suffix('.json').name} could not be read."
        print(f"[error] {msg}")
        publish_status(
            out_js_path, db_path, dataset_name, synthetic, mode,
            status="error", error=msg, channels=channels, every_min=args.every,
            last_new_posts=added, last_fetch_at=fetch_time, show_handles=args.show_handles,
        )
        return False

    data.setdefault("meta", {})["live"] = True
    data["meta"]["synthetic"] = False
    data["meta"]["handles_hidden"] = not args.show_handles
    data["live"] = build_live_summary(
        db_path,
        status="ok",
        error=None,
        synthetic=synthetic,
        channels=channels,
        every_min=args.every,
        last_new_posts=added,
        last_fetch_at=fetch_time,
        show_handles=args.show_handles,
    )
    write_outputs(out_js_path, data)
    print(
        f"== exported {out_js_path.name} and {out_js_path.with_suffix('.json').name} "
        f"(total={after_count}, telegram={data['live']['telegram_posts']}, new={added}) =="
    )
    return True


def parse_args():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--channels", nargs="+", default=[],
        help="public Telegram channel usernames (leading @ is optional)",
    )
    ap.add_argument("--every", type=int, default=10, help="minutes between updates (default: 10)")
    ap.add_argument("--limit", type=int, default=100, help="posts per channel per fetch (default: 100)")
    ap.add_argument("--also", nargs="*", default=[], help="extra CSV files (for example your X dataset)")
    ap.add_argument("--map", default=None, help="column rename passed to pipeline.py")
    ap.add_argument("--fast", action="store_true", help="lexicon scoring (fast, no model downloads)")
    ap.add_argument("--show-handles", action="store_true", help="show real handles (default: hashed)")
    ap.add_argument("--once", action="store_true", help="run one fetch + analysis cycle and exit")
    ap.add_argument("--no-fetch", action="store_true", help="skip telegram_fetch.py and re-analyse existing data")
    ap.add_argument("--db", default=str(DEFAULT_DB), help="SQLite DB path (default: live.db)")
    ap.add_argument("--out", default=str(DEFAULT_OUT), help="output JS path (default: docs/live_data.js)")
    args = ap.parse_args()

    if args.every < 1:
        ap.error("--every must be at least 1 minute")
    if args.limit < 1:
        ap.error("--limit must be at least 1")
    if not args.channels and not args.no_fetch:
        ap.error("Provide --channels <name...> (or use --no-fetch to re-analyse existing live.db).")
    return args


def main():
    args = parse_args()
    # telegram_fetch.py expects usernames without a leading '@'
    channels = [c.strip().lstrip("@") for c in args.channels if c.strip().lstrip("@")]
    db_path = Path(args.db).expanduser()
    if not db_path.is_absolute():
        db_path = (HERE / db_path).resolve()
    out_js_path = Path(args.out).expanduser()
    if not out_js_path.is_absolute():
        out_js_path = (HERE / out_js_path).resolve()

    try:
        while True:
            run_cycle(args, channels, db_path, out_js_path, DEFAULT_CSV)
            if args.once:
                break
            print(f"== sleeping {args.every} min (Ctrl+C to stop) ==")
            time.sleep(args.every * 60)
    except KeyboardInterrupt:
        print("\n== live collection stopped cleanly ==")


if __name__ == "__main__":
    main()
