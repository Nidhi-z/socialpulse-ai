#!/usr/bin/env python3
"""Measure sentiment accuracy on YOUR hand-labelled posts. Put the result in the README.

CSV columns: text, label   (label = pos, neg or neu).  Label about 50 to 200 posts yourself.
    python evaluate.py --labels data/labelled.csv            # uses the Hugging Face model
    python evaluate.py --labels data/labelled.csv --fast     # lexicon baseline
"""
import argparse

import pandas as pd
from sklearn.metrics import classification_report, confusion_matrix

from pipeline import DEFAULT_SENT_MODEL, clean_text, score_sentiment

ap = argparse.ArgumentParser()
ap.add_argument("--labels", required=True)
ap.add_argument("--fast", action="store_true")
ap.add_argument("--sent-model", default=DEFAULT_SENT_MODEL)
a = ap.parse_args()

df = pd.read_csv(a.labels).dropna(subset=["text", "label"])
s = score_sentiment(df["text"].map(clean_text).tolist(), "fast" if a.fast else "hf", a.sent_model)
pred = ["pos" if x > 0.15 else "neg" if x < -0.15 else "neu" for x in s]
print(classification_report(df["label"], pred, zero_division=0))
print("confusion matrix (rows = true, cols = predicted; order neg, neu, pos)")
print(confusion_matrix(df["label"], pred, labels=["neg", "neu", "pos"]))
