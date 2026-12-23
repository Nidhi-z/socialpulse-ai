#!/usr/bin/env python3
"""Generate a SYNTHETIC sample dataset so you can test the pipeline and dashboard.
It is not real data. Replace it with a real X dataset and Telegram export before submitting."""
import csv
import datetime as dt
import random
from pathlib import Path

random.seed(7)
START = dt.datetime(2026, 11, 1)
DAYS = 14
TOPICS = {
    "exam": ["exam date", "semester exam", "exam schedule", "paper pattern", "hall ticket"],
    "internet": ["campus wifi", "internet speed", "wifi down", "network lab", "hostel wifi"],
    "fest": ["college fest", "fest tickets", "cultural night", "fest lineup", "stage performance"],
    "placement": ["placement drive", "campus placement", "company visit", "resume shortlist", "interview round"],
    "canteen": ["canteen food", "canteen prices", "mess food", "canteen queue", "tea stall"],
}
POS = ["this is great", "so excited for this", "full support from me", "bahut accha hai", "love it", "amazing news", "really happy about this",
       "badiya hai yaar", "thanks for the update", "best decision"]
NEG = ["this is terrible", "bahut bura hai", "hate this", "worst experience", "really angry about this",
       "bakwas hai yaar", "so worried now", "completely unfair", "oh great another delay \U0001F644",
       "wah kya baat hai, so helpful /s", "really scared about this", "protest against this"]
NEU = ["any update on this", "kab hoga yeh", "what is the plan", "please share details",
       "notice aaya hai", "anyone knows more"]
LOC = [["Vadodara", "Ahmedabad", "Surat", "Gujarat"], ["Mumbai", "Pune", "Delhi", "Noida"],
       ["Bengaluru", "Hyderabad", "Chennai", ""]]
BASE = {"exam": 36, "internet": 30, "fest": 26, "placement": 8, "canteen": 22}


def start_day(topic, seg):
    return {"placement": {2: 8, 1: 10, 0: 12}}.get(topic, {}).get(seg, 0)


def probs(topic, seg, day):
    if topic == "exam" and seg == 0:
        return (0.70, 0.10) if day < 8 else (0.10, 0.70)
    if topic == "internet":
        return (0.15, 0.60)
    if topic == "fest":
        return (0.65, 0.10)
    if topic == "placement":
        return {2: (0.60, 0.10), 1: (0.40, 0.20), 0: (0.15, 0.45)}[seg]
    return (0.40, 0.25)


BIOS = [["btech student | coding", "college student, cricket fan", "bca student", "intern at a startup", ""],
        ["software engineer | python", "marketing manager", "founder building a startup", "freelance designer", ""],
        ["teacher | reader", "doctor | runner", "mom of two | home baker", "developer, devops", "retired bank manager", ""]]
users = {s: [f"user{s}_{i}" for i in range(120)] for s in range(3)}
BIO = {u: random.choice(BIOS[s]) for s in range(3) for u in users[s]}
hubs = {s: users[s][:5] for s in range(3)}
rows = []
for day in range(DAYS):
    for topic, phrases in TOPICS.items():
        for seg in range(3):
            if day < start_day(topic, seg):
                continue
            n = BASE[topic] // 3
            if topic == "placement" and day >= 8:
                n = int(n * (1 + (day - 8) * 1.8))
            n = max(0, int(random.gauss(n, max(1, n * 0.15))))
            pp, pn = probs(topic, seg, day)
            for _ in range(n):
                r = random.random()
                phrase = random.choice(POS if r < pp else NEG if r < pp + pn else NEU)
                text = f"{random.choice(phrases)} {random.choice(phrases)} {phrase}"
                user = random.choice(users[seg])
                target_seg = seg if random.random() < 0.88 else random.choice([x for x in range(3) if x != seg])
                hub = random.choice(hubs[target_seg])
                if random.random() < 0.6 and hub != user:
                    text += f" @{hub}"
                reply = hub if random.random() < 0.25 and hub != user else ""
                ts = START + dt.timedelta(days=day, seconds=random.randint(0, 86399))
                rows.append([text, ts.isoformat(), user, reply, "synthetic", random.choice(LOC[seg]), BIO[user]])

random.shuffle(rows)
out = Path("data/sample/sample_posts.csv")
out.parent.mkdir(parents=True, exist_ok=True)
with out.open("w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["text", "created_at", "user", "reply_to_user", "platform", "location", "bio"])
    w.writerows(rows)
print(f"wrote {len(rows)} synthetic posts to {out}")
