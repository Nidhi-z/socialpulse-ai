"""Joins the Date + Time columns of the Kaggle tweet files into one clean file.
Run:  python clean_x.py
Reads every CSV in data/x (except clean.csv) and writes data/x/clean.csv
"""
import glob, os
import pandas as pd

files = [f for f in glob.glob("data/x/*.csv") if not f.endswith("clean.csv")]
if not files:
    raise SystemExit("No CSV files found in data/x. Put modi.csv (and others) there first.")

parts = []
for f in files:
    try:
        d = pd.read_csv(f, encoding="utf-8")
    except UnicodeDecodeError:
        d = pd.read_csv(f, encoding="latin-1")
    d.columns = [c.strip().lower() for c in d.columns]
    need = {"date", "time", "user", "tweet"}
    if not need.issubset(d.columns):
        print("SKIPPED", f, "- columns are", list(d.columns))
        continue
    date = d["date"].astype(str).str.strip().str.replace(":", "-", regex=False)
    d["created_at"] = pd.to_datetime(date + " " + d["time"].astype(str).str.strip(), errors="coerce")
    out = d.rename(columns={"tweet": "text"})[["text", "created_at", "user"]]
    out = out.dropna(subset=["text", "created_at", "user"])
    print(os.path.basename(f), "->", len(out), "rows")
    parts.append(out)

if not parts:
    raise SystemExit("Nothing usable. Send the SKIPPED lines above to Claude.")

all_ = pd.concat(parts, ignore_index=True).drop_duplicates(subset=["text", "user", "created_at"])
all_.to_csv("data/x/clean.csv", index=False)
print("\nTOTAL", len(all_), "rows")
print("Dates from", all_["created_at"].min(), "to", all_["created_at"].max())
print(all_.head(3).to_string())