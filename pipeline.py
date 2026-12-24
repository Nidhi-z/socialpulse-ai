#!/usr/bin/env python3
"""
SocialPulse AI: Narrative Flow pipeline (version 2).

CSV files  ->  SQLite database (socialpulse.db)  ->  analysis  ->  docs/data.js for the dashboard.
Run it again with new CSV files and the history grows (same posts are never stored twice).

Required CSV columns: text, created_at, user
Optional columns:     reply_to_user, platform, location, bio

Examples
    python pipeline.py --input data/sample/sample_posts.csv --fast --topics 5 --dataset "Synthetic sample" --synthetic
    python pipeline.py --input data/x.csv data/telegram.csv --map "text=tweet,created_at=date,user=username"
"""
import argparse
import collections
import hashlib
import json
import math
import re
import sqlite3
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

import networkx as nx
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer

HERE = Path(__file__).parent
DEFAULT_SENT_MODEL = "cardiffnlp/twitter-xlm-roberta-base-sentiment"   # check label names on first run
DEFAULT_EMO_MODEL = "amaan00z/emotion_xlmr3"                            # 10 emotions, Hinglish
EMO_ORDER = ["anger", "fear", "disgust", "sadness", "disapproval", "surprise",
             "admiration", "joy", "love", "neutral"]
# The problem statement asks for anxiety, excitement, support and opposition. We map model emotions to them.
STANCE = {"fear": "Anxiety", "joy": "Excitement", "surprise": "Excitement", "admiration": "Support",
          "love": "Support", "anger": "Opposition", "disapproval": "Opposition", "disgust": "Opposition",
          "sadness": "Sadness", "neutral": "Neutral"}
STANCE_ORDER = ["Anxiety", "Excitement", "Support", "Opposition", "Sadness", "Neutral"]

# ---------------------------------------------------------------- small lexicons
def _nfc_set(items):
    return {unicodedata.normalize("NFC", s) for s in items}


# Token regex preserves full Devanagari words (base letters + matras/virama/nukta) while excluding danda (।/॥) and digits (०-९).
# Bare numeric years (e.g. 2026, 2027) are excluded from TF-IDF labels so topical words surface instead.
WORD_RE = re.compile(r"[\u0900-\u0963\u0971-\u097F]+|[a-z]+")
TFIDF_TOKEN_RE = r"(?u)(?:[\u0900-\u0963\u0971-\u097F]{2,}|[a-zA-Z][a-zA-Z0-9]+)"
HASHTAG_RE = re.compile(r"#([\u0900-\u0963\u0971-\u097Fa-zA-Z0-9_]+)")
NEGATORS = _nfc_set("""not no never nahi nhi mat नहीं न मत बिना""".split())

POS_W = _nfc_set("""good great love loved amazing awesome happy thanks thank best win excited support helpful nice
wonderful brilliant fantastic proud glad enjoy enjoyed super bahut accha acha badiya mast shandar zabardast khush
dhanyavad shukriya maja
अच्छा अच्छे अच्छी बेहतरीन शानदार जबरदस्त खुश ख़ुश खुशी ख़ुशी बधाई शुभ सफलता सफल जीत समर्थन सहयोग
लाभ फायदा फ़ायदा मुनाफा राहत सम्मान गौरव प्रशंसा बढ़िया उत्तम प्यारा प्यार पसंद धन्यवाद शुक्रिया आभार
मजबूत प्रगति विकास मुबारक स्वागत उम्मीद आशा""".split())
NEG_W = _nfc_set("""bad terrible hate hated worst angry sad awful horrible unfair worried scared annoying disappointed
disappointing useless broken fail failed failure problem bura bakwas dukh gussa pareshan darr dar bekar ganda
afraid anxious delay delayed outage
बुरा बुरे बुरी खराब ख़राब घटिया बेकार गुस्सा नाराज नाराज़ दुख दुःख दुखी दर्द चिंता चिंतित डर डरना भय खौफ ख़ौफ़
खतरनाक ख़तरनाक खतरा ख़तरा हमला मौत हत्या हादसा दुर्घटना नुकसान नुक़सान हानि घाटा संकट समस्या विवाद विरोध
बहिष्कार आरोप भ्रष्टाचार धोखा घोटाला अपराध गिरफ्तार गिरफ्तारी जेल हमलावर जानलेवा लहूलुहान तनाव
हड़कंप आपातकाल बाढ़ भूकंप तबाही तांडव आगजनी लूट लापता घायल पीड़ित बर्बाद फेल असफल गिरावट मंदी महंगाई
महँगाई बेरोजगारी बेरोज़गारी""".split())
EMO_W = {
    k: list(_nfc_set(v)) for k, v in {
        "anger": "angry hate hated furious unfair worst bakwas gussa गुस्सा नाराज नाराज़ हमला हिंसा आक्रोश".split(),
        "fear": "scared worried afraid anxious darr dar pareshan nervous डर भय खौफ ख़ौफ़ चिंता चिंतित खतरनाक ख़तरनाक खतरा ख़तरा हड़कंप संकट तबाही तांडव लापता".split(),
        "sadness": "sad dukh disappointed disappointing cry दुख दुःख दुखी मौत हत्या हादसा दुर्घटना पीड़ित घायल दर्द शोक निधन".split(),
        "disgust": "ganda disgusting horrible awful घटिया बेकार भ्रष्टाचार घोटाला गंदा अपराध धोखा".split(),
        "disapproval": "terrible useless bad bekar against oppose boycott protest खराब ख़राब विरोध बहिष्कार आरोप गलत ग़लत".split(),
        "surprise": "wow shocked suddenly unexpected हैरान चौंका अचानक अनोखा".split(),
        "admiration": "brilliant proud respect best shandar support agree helpful thanks शानदार बेहतरीन उत्तम सम्मान गौरव प्रशंसा धन्यवाद आभार शुक्रिया समर्थन सहयोग".split(),
        "joy": "happy great amazing awesome excited badiya mast khush yay hyped finally खुश ख़ुश खुशी ख़ुशी बधाई शुभ सफलता सफल जीत मुबारक स्वागत बढ़िया".split(),
        "love": "love loved lovely pyaar प्यार प्यारा प्रेम स्नेह पसंद".split(),
    }.items()
}
SARC_RE = re.compile(r"(/s\b|🙄|😒|🤡|😏|yeah right|oh great|sure,? because|thanks a lot|waah|wah wah|"
                     r"kya baat hai|very helpful|great job|nice going|as if|clap clap)", re.I)
HI_MARK = _nfc_set("""hai hain nahi nhi kya kab kaise bahut bohot accha acha yaar bhai kar karo kiya raha rahi mat abhi toh
kuch sab log hoga hogi tha thi mera meri aap hum tum yeh woh aaya aayi""".split())
HI_STOP = _nfc_set("""hai hain nahi nhi kya kab kaise bahut bohot yaar bhai kar karo kiya raha rahi mat abhi toh kuch sab log
hoga hogi tha thi mera meri aap hum tum yeh woh ka ki ke ko se me mein par aur bhi ho aaj kal ab
का के की को में से पर ने तक और या तथा एवं भी ही तो कि जो जब तब अगर लेकिन मगर बल्कि फिर
साथ बाद पहले बिना ऊपर नीचे बीच अंदर बाहर लिए द्वारा प्रति पास लेकर आगे पीछे भर
है हैं था थी थे हो होगा होगी होंगे हुआ हुई हुए कर करें करो रहा रही रहे गया गई गए दिया दिए दी किया किए करना करने
होता होती होते कहा बताया बोला बोले कहती कहते बताई बताए सकता सकती सकते रहेगा रहेगी रहेंगे
जाता जाती जाते आता आती आते आएंगे जाएंगे होने जाने आने देने लेने पाए पाएंगे पाया पायी
लगा लगे लगी बना बने बनी रखा रखी रखे रखें शुरू मचा मिला मिले मिली पड़ पड़ा पड़ी पड़ने पड़ेगा पड़ेंगे पड़ते
यह वह ये वे इस उस इन उन अपने अपना अपनी हम आप तुम मैं मेरा मेरी मेरे हमारा हमारी हमारे आपका आपकी आपके
एक कुछ सब सभी बहुत अधिक हर कई अन्य वहीं वही कुल लगभग करीब ज्यादा ज़्यादा कम
क्या कब कैसे क्यों कौन किसे किसने किसके कहाँ कहां यहाँ यहां वहाँ वहां अब आज कल कभी नहीं मत ना सिर्फ केवल
जिस जिसे जिसके जिसने जिन जिनके कहीं वहीं यहीं जैसा जैसी जैसे अभी तभी हूं हूँ व
बजे सुबह दोपहर शाम रात समय दिन साल महीना महीने वाला वाले वाली बड़ा बड़े बड़ी नया नए नई
जानें पढ़ें देखें देखिए क्लिक लिंक खबर ख़बर खबरें न्यूज न्यूज़ ताजा ताज़ा विशेष read more""".split())
REGIONS = {
    "vadodara": "Gujarat", "baroda": "Gujarat", "ahmedabad": "Gujarat", "surat": "Gujarat", "rajkot": "Gujarat",
    "gujarat": "Gujarat", "mumbai": "Maharashtra", "pune": "Maharashtra", "maharashtra": "Maharashtra",
    "delhi": "Delhi NCR", "noida": "Delhi NCR", "gurgaon": "Delhi NCR", "gurugram": "Delhi NCR",
    "bengaluru": "Karnataka", "bangalore": "Karnataka", "karnataka": "Karnataka",
    "hyderabad": "Telangana", "telangana": "Telangana", "chennai": "Tamil Nadu", "tamil": "Tamil Nadu",
    "kolkata": "West Bengal", "jaipur": "Rajasthan", "lucknow": "Uttar Pradesh", "bhopal": "Madhya Pradesh",
    "rajasthan": "Rajasthan", "himachal": "Himachal Pradesh", "shimla": "Himachal Pradesh", "punjab": "Punjab",
    "kerala": "Kerala", "wayanad": "Kerala", "bihar": "Bihar", "patna": "Bihar", "assam": "Assam", "odisha": "Odisha",
    "bengal": "West Bengal", "kashmir": "Jammu & Kashmir", "haryana": "Haryana", "uttarakhand": "Uttarakhand",
    "jharkhand": "Jharkhand", "chhattisgarh": "Chhattisgarh", "goa": "Goa", "tripura": "Tripura",
    "varanasi": "Uttar Pradesh", "amethi": "Uttar Pradesh",
}
REGIONS_DEV = {"गुजरात": "Gujarat", "दिल्ली": "Delhi NCR", "हिमाचल": "Himachal Pradesh", "राजस्थान": "Rajasthan",
               "महाराष्ट्र": "Maharashtra", "कर्नाटक": "Karnataka", "बिहार": "Bihar", "पंजाब": "Punjab", "केरल": "Kerala",
               "उत्तर प्रदेश": "Uttar Pradesh", "मध्य प्रदेश": "Madhya Pradesh"}


def find_region(*texts):
    """Region from the location text first, then from places mentioned in the post. Aggregate use only."""
    for t in texts:
        t = str(t or "")
        for w in words(t):
            if w in REGIONS:
                return REGIONS[w]
        for k, v in REGIONS_DEV.items():
            if k in t:
                return v
    return ""
INTERESTS = {
    "Technology": "ai code app software wifi internet tech laptop python network".split(),
    "Education & careers": "exam college semester paper class placement resume interview campus".split(),
    "Entertainment": "fest music movie show concert cultural performance stage".split(),
    "Food": "canteen food mess tea lunch".split(),
    "Politics": "election vote govt government minister".split(),
    "Sports": "match cricket football ipl game".split(),
    "Money": "price prices stock market salary fees".split(),
}
PROFESSIONS = {   # from bio text and posts
    "Students": "student btech bca mca college intern fresher".split(),
    "Software and IT": "developer engineer software coding python java devops data".split(),
    "Business and startup": "founder startup business entrepreneur marketing sales manager".split(),
    "Creative and media": "designer design creator photographer editor artist writer".split(),
    "Education": "teacher professor lecturer tutor faculty".split(),
    "Health": "doctor nurse medical pharma".split(),
}
AGE_SIGNALS = {   # EXPERIMENTAL keyword signals, low confidence
    "Under 25 (student signals)": "student college hostel campus semester exam btech bca mca school intern fresher placement".split(),
    "25 to 34 (early career)": "job office salary manager startup freelance engineer developer promotion career founder".split(),
    "35 and above (family or senior)": "kids kid son daughter family husband wife mortgage emi retired retirement mom dad parents director".split(),
}


def clean_text(t):
    t = unicodedata.normalize("NFC", str(t))
    t = re.sub(r"\[([^\]]+)\]\(https?://[^)]+\)", r"\1", t)
    t = re.sub(r"https?://\S+", " ", t)
    t = re.sub(r"@[\w\u0900-\u0963\u0971-\u097F]+", " ", t).replace("#", " ")
    t = re.sub(r"[\u200b\u200c\u200d\ufeff]", "", t)
    t = re.sub(r"[*_`~]+", "", t)
    return re.sub(r"\s+", " ", t).strip()


def words(t):
    return WORD_RE.findall(unicodedata.normalize("NFC", str(t)).lower())


def _is_negated(toks, idx):
    """True when a negation word sits immediately before or after a sentiment token."""
    return (idx > 0 and toks[idx - 1] in NEGATORS) or (idx + 1 < len(toks) and toks[idx + 1] in NEGATORS)


# ---------------------------------------------------------------- scoring
def _norm_sent_label(label):
    l = label.lower()
    if l.startswith("pos"):
        return "pos"
    if l.startswith("neg"):
        return "neg"
    if l.startswith("neu"):
        return "neu"
    m = re.match(r"label_(\d)", l)
    if m:
        return ["neg", "neu", "pos"][min(int(m.group(1)), 2)]
    return "neu"


def score_sentiment(texts, mode="hf", model=DEFAULT_SENT_MODEL):
    """List of floats in [-1, 1] (positive minus negative)."""
    if mode == "fast":
        out = []
        for t in texts:
            w = words(t)
            p = sum(1 for i, x in enumerate(w) if x in POS_W and not _is_negated(w, i))
            n = sum(1 for i, x in enumerate(w) if x in NEG_W and not _is_negated(w, i))
            out.append((p - n) / max(1, p + n))
        return out
    from transformers import pipeline
    pipe = pipeline("text-classification", model=model, top_k=None, truncation=True, max_length=128)
    out, seen = [], set()
    for i in range(0, len(texts), 32):
        for scores in pipe(texts[i:i + 32]):
            d = {"pos": 0.0, "neg": 0.0, "neu": 0.0}
            for s in scores:
                seen.add(s["label"])
                d[_norm_sent_label(s["label"])] += s["score"]
            out.append(d["pos"] - d["neg"])
    print("  sentiment model labels seen:", sorted(seen))
    return out


def score_emotion(texts, mode="hf", model=DEFAULT_EMO_MODEL):
    """List of raw emotion labels."""
    if mode == "fast":
        out = []
        for t in texts:
            w = set(words(t))
            best = max(EMO_W, key=lambda e: len(w & set(EMO_W[e])))
            out.append(best if w & set(EMO_W[best]) else "neutral")
        return out
    from transformers import pipeline
    pipe = pipeline("text-classification", model=model, truncation=True, max_length=128)
    out = []
    for i in range(0, len(texts), 32):
        for r in pipe(texts[i:i + 32]):
            l = r["label"].lower()
            m = re.match(r"label_(\d+)", l)
            out.append(EMO_ORDER[int(m.group(1))] if m and int(m.group(1)) < len(EMO_ORDER) else l)
    return out


def detect_sarcasm(raws, sents, model=None):
    """Low-confidence sarcasm flags. Default: rule-based. Optional: an irony model via --sarcasm-model."""
    if model:
        from transformers import pipeline
        pipe = pipeline("text-classification", model=model, truncation=True, max_length=128)
        flags = []
        for i in range(0, len(raws), 32):
            for r in pipe(raws[i:i + 32]):
                flags.append(1 if r["label"].lower() in ("irony", "label_1", "sarcasm") else 0)
        return flags
    flags = []
    for raw, s in zip(raws, sents):
        no_url = re.sub(r"https?://\S+", " ", str(raw))
        w = words(no_url)
        hit = SARC_RE.search(no_url)
        neg = any(x in NEG_W for x in w)
        explicit = bool(re.search(r"(?:^|\s)/s\b", no_url, re.I)) or any(e in no_url for e in "🙄😒🤡😏")
        flags.append(1 if explicit or (hit and (neg or s < -0.1 or "?" in no_url or "!" in no_url)) else 0)
    return flags


def detect_lang(t):
    if re.search(r"[\u0900-\u097F]", t):
        return "Hindi (Devanagari)"
    if re.search(r"[\u0A80-\u0AFF]", t):
        return "Gujarati"
    w = words(t)
    hits = sum(x in HI_MARK for x in w)
    if hits >= 2 or (hits >= 1 and len(w) <= 5):
        return "Hinglish"
    return "English"


def label_by_signals(text, table):
    w = set(words(text))
    best, n = None, 0
    for name, kws in table.items():
        h = len(w & set(kws))
        if h > n:
            best, n = name, h
    return best


# ---------------------------------------------------------------- helpers
def hid(user, salt="socialpulse", show=False):
    if show:
        return str(user)
    return "u_" + hashlib.sha1((salt + str(user)).encode()).hexdigest()[:4]


def shares(values, min_group):
    c = collections.Counter(v for v in values if v)
    total = sum(c.values())
    rows = [{"name": k, "n": n, "share": round(n / total, 3)} for k, n in c.most_common() if n >= min_group]
    return {"rows": rows[:6], "n": total, "hidden": sum(n for n in c.values() if n < min_group)}


def find_flip(series, counts, thr=0.15, min_n=3):
    idx = [i for i, c in enumerate(counts) if c >= min_n and series[i] is not None]
    best = None
    for p in range(1, len(idx)):
        before, after = idx[max(0, p - 3):p], idx[p:p + 3]
        b = np.average([series[i] for i in before], weights=[counts[i] for i in before])
        a = np.average([series[i] for i in after], weights=[counts[i] for i in after])
        if (b >= thr and a <= -thr) or (b <= -thr and a >= thr):
            d = abs(a - b)
            if best is None or d > best[0]:
                best = (d, idx[p], b, a)
    return best


def mood_word(x):
    return "positive" if x > 0.15 else "negative" if x < -0.15 else "mixed"


def rising(vol):
    """(recent mean - earlier mean) / (earlier std + 1)."""
    r = max(2, len(vol) // 5)
    base = np.asarray(vol[:-r], dtype=float)
    return float((np.mean(vol[-r:]) - base.mean()) / (base.std() + 1)) if len(base) else 0.0


def jsonable(o):
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.floating):
        return None if math.isnan(o) else float(o)
    raise TypeError(type(o))


def trending_keywords(df, rng, bidx, top=10):
    """Words and hashtags whose daily use is accelerating."""
    stop = set(ENGLISH_STOP_WORDS) | HI_STOP | POS_W | NEG_W
    series = collections.defaultdict(lambda: np.zeros(len(rng)))
    for text, b in zip(df["text"], df["bucket"]):
        i = bidx[b]
        norm_text = unicodedata.normalize("NFC", str(text))
        toks = set(w for w in words(clean_text(norm_text)) if len(w) > 2 and w not in stop)
        toks |= {"#" + h.lower() for h in HASHTAG_RE.findall(norm_text)}
        for t in toks:
            series[t][i] += 1
    out = []
    for t, v in series.items():
        if v.sum() < 8:
            continue
        s = rising(v)
        if v[-max(2, len(v) // 5):].sum() > 0 and s > 0:
            out.append({"word": t, "burst": round(s, 2), "total": int(v.sum()), "series": v.astype(int).tolist()})
    return sorted(out, key=lambda x: -x["burst"])[:top]


# ---------------------------------------------------------------- main
def run(args):
    # 1. read CSVs and store in SQLite
    conn = sqlite3.connect(args.db)
    conn.executescript((HERE / "schema.sql").read_text(encoding="utf-8"))
    if args.input:
        mapping = dict(kv.split("=") for kv in args.map.split(",")) if args.map else {}
        raw = pd.concat([pd.read_csv(p, encoding="utf-8-sig").rename(columns=mapping) for p in args.input], ignore_index=True)
        for c in ["text", "created_at", "user"]:
            if c not in raw.columns:
                raise SystemExit(f"Missing column '{c}'. Use --map to rename, e.g. --map \"text=tweet\". Found: {list(raw.columns)}")
        for c in ["reply_to_user", "platform", "location", "bio"]:
            if c not in raw.columns:
                raw[c] = ""
        raw = raw.dropna(subset=["text", "created_at", "user"]).copy()
        raw["created_at"] = pd.to_datetime(raw["created_at"], utc=True, errors="coerce").dt.tz_convert(None)
        raw = raw.dropna(subset=["created_at"])
        raw["platform"] = raw["platform"].fillna("").replace("", args.platform)
        raw["user"] = raw["user"].astype(str).str.lower().str.strip("@ ")
        raw["reply_to_user"] = raw["reply_to_user"].fillna("").astype(str).str.lower().str.strip("@ ")
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
        before = conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
        conn.executemany(
            "INSERT OR IGNORE INTO posts(platform,user,text,created_at,collected_at,reply_to_user,location,bio) VALUES(?,?,?,?,?,?,?,?)",
            [(r.platform, r.user, str(r.text), r.created_at.strftime("%Y-%m-%dT%H:%M:%S"), now, r.reply_to_user,
              str(r.location or ""), str(r.bio or "")) for r in raw.itertuples()])
        conn.commit()
        added = conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0] - before
        print(f"[1/7] stored {added} new posts (database now holds {before + added})")
    df = pd.read_sql("SELECT id, platform, user, text, created_at, reply_to_user, location, bio FROM posts ORDER BY created_at", conn)
    df["created_at"] = pd.to_datetime(df["created_at"])
    df["clean"] = df["text"].map(clean_text)
    df = df[df["clean"].str.len() > 3]
    if len(df) > args.max:
        df = df.sample(args.max, random_state=0).sort_values("created_at")
    df = df.reset_index(drop=True)
    n_posts = len(df)
    print(f"      analysing {n_posts} posts from {df['user'].nunique()} users")
    if n_posts < 50:
        raise SystemExit("Need at least 50 posts in the database.")

    # 2. sentiment, emotion, stance, sarcasm, language
    mode = "fast" if args.fast else "hf"
    print(f"[2/7] scoring sentiment, emotion and sarcasm (mode={mode}) ...")
    df["sent"] = score_sentiment(df["clean"].tolist(), mode, args.sent_model)
    df["emo"] = score_emotion(df["clean"].tolist(), mode, args.emo_model)
    df["sarcasm"] = detect_sarcasm(df["text"].tolist(), df["sent"].tolist(), args.sarcasm_model)
    # sarcastic posts that read positive are really negative: flip them (low confidence)
    df.loc[(df["sarcasm"] == 1) & (df["sent"] > 0), "sent"] = -df["sent"].abs() * 0.7
    df["stance"] = df["emo"].map(lambda e: STANCE.get(e, "Neutral"))
    df["lang"] = df["clean"].map(detect_lang)

    # 3. narratives
    print("[3/7] finding narratives ...")
    stop = [unicodedata.normalize("NFC", s) for s in (ENGLISH_STOP_WORDS | HI_STOP)]
    vec = TfidfVectorizer(
        max_features=5000,
        stop_words=stop,
        min_df=2,
        ngram_range=(1, 2),
        token_pattern=TFIDF_TOKEN_RE,
    )
    Xt = vec.fit_transform(df["clean"].str.lower())
    if args.embed:
        from sentence_transformers import SentenceTransformer
        X = SentenceTransformer(args.embed_model).encode(df["clean"].tolist(), normalize_embeddings=True, show_progress_bar=False)
    else:
        X = Xt
    k = args.topics or int(min(8, max(3, round(math.sqrt(n_posts / 20)))))
    df["topic"] = KMeans(n_clusters=k, n_init=10, random_state=0).fit_predict(X)
    terms = np.array(vec.get_feature_names_out())

    # 4. interaction graph (from stored interactions), influence, segments
    print("[4/7] building the influence graph ...")
    inter_rows = []
    for pid, u, r, t, ts in zip(df["id"], df["user"], df["reply_to_user"], df["text"], df["created_at"]):
        found = {m.lower(): "mention" for m in re.findall(r"@(\w+)", t)}
        if r:
            found[r] = "reply"
        for tg, typ in found.items():
            if tg and tg != u:
                inter_rows.append((int(pid), u, tg, typ, ts.strftime("%Y-%m-%dT%H:%M:%S")))
    conn.execute("DELETE FROM interactions")
    conn.executemany("INSERT INTO interactions VALUES(?,?,?,?,?)", inter_rows)
    conn.commit()
    inter = pd.read_sql("SELECT post_id, src, dst, type, ts FROM interactions", conn)
    inter["ts"] = pd.to_datetime(inter["ts"])
    G = nx.DiGraph()
    for s, d in zip(inter["src"], inter["dst"]):
        G.add_edge(s, d, weight=G[s][d]["weight"] + 1 if G.has_edge(s, d) else 1)
    graph_mode = "network communities"
    if G.number_of_edges() >= 20:
        pr = nx.pagerank(G, alpha=0.85, weight="weight")
        comms = sorted(nx.community.louvain_communities(G.to_undirected(), seed=0), key=len, reverse=True)
        user_seg, names = {}, []
        for i, cm in enumerate(comms[:4]):
            nm = "Group " + "ABCD"[i]
            names.append(nm)
            user_seg.update({u: nm for u in cm})
        seg_of = lambda u: user_seg.get(u, "Unconnected")
    else:
        pr = {u: 1 / max(1, df["user"].nunique()) for u in df["user"].unique()}
        graph_mode = "language groups (too few interactions for a graph)"
        top_langs = df["lang"].value_counts().index[:4].tolist()
        first_lang = df.groupby("user")["lang"].agg(lambda s: s.mode().iat[0])
        seg_of = lambda u: first_lang.get(u, "Other") if first_lang.get(u, "Other") in top_langs else "Other"
        names = top_langs
    df["seg"] = df["user"].map(seg_of)
    inter["src_seg"], inter["dst_seg"] = inter["src"].map(seg_of), inter["dst"].map(seg_of)
    seg_names = [s for s in names if (df["seg"] == s).any()]
    extra = "Unconnected" if "Unconnected" in set(df["seg"]) else "Other" if "Other" in set(df["seg"]) else None
    main_segs = list(seg_names)
    if extra:
        seg_names.append(extra)
    segments = []
    for s in seg_names:
        sub = df[df["seg"] == s]
        desc = sub["lang"].mode().iat[0] if len(sub) else ""
        reg = [next((REGIONS[w] for w in words(l) if w in REGIONS), "") for l in sub["location"]]
        reg = [r for r in reg if r]
        if reg:
            desc += " / " + collections.Counter(reg).most_common(1)[0][0]
        segments.append({"name": s, "users": int(sub["user"].nunique()), "posts": int(len(sub)), "desc": desc})

    # 5. timelines
    print("[5/7] building timelines, rising scores and keywords ...")
    span = df["created_at"].max() - df["created_at"].min()
    unit = "D" if span >= pd.Timedelta(days=3) else "h"
    df["bucket"] = df["created_at"].dt.floor(unit)
    inter["bucket"] = inter["ts"].dt.floor(unit)
    rng = pd.date_range(df["bucket"].min(), df["bucket"].max(), freq=unit)
    fmt = "%Y-%m-%d" if unit == "D" else "%Y-%m-%d %H:00"
    dates = [d.strftime(fmt) for d in rng]
    bidx = {d: i for i, d in enumerate(rng)}
    by_id = df.set_index("id", drop=False)
    keywords = trending_keywords(df, rng, bidx)

    narratives, needed = [], set()
    for tid in range(k):
        sub = df[df["topic"] == tid]
        if len(sub) < 10:
            continue
        cen = np.asarray(Xt[sub.index].mean(axis=0)).ravel()
        kw, used = [], set()
        for i in cen.argsort()[::-1][:30]:
            parts = set(terms[i].split())
            if parts & used:
                continue
            kw.append(terms[i])
            used |= parts
            if len(kw) == 3:
                break
        vol, sent_all = np.zeros(len(rng)), [None] * len(rng)
        for b, g in sub.groupby("bucket"):
            vol[bidx[b]] = len(g)
            sent_all[bidx[b]] = round(float(g["sent"].mean()), 3)
        burst = rising(vol)
        trend = "rising" if burst >= 1.5 else "fading" if burst <= -1.0 else "steady"
        # mood per segment
        sent_seg, seg_counts = {}, {}
        for s in main_segs:
            ss = sub[sub["seg"] == s]
            arr, cnt = [None] * len(rng), [0] * len(rng)
            for b, g in ss.groupby("bucket"):
                arr[bidx[b]] = round(float(g["sent"].mean()), 3)
                cnt[bidx[b]] = len(g)
            if sum(cnt) >= args.min_group:
                sent_seg[s], seg_counts[s] = arr, cnt
        flips = []
        for s in sent_seg:
            f = find_flip(sent_seg[s], seg_counts[s])
            if f:
                d, bi, b, a = f
                ev = sub[(sub["seg"] == s) & (sub["bucket"] >= rng[bi])].sort_values("sent", ascending=a < 0).head(3)
                flips.append({"segment": s, "date": dates[bi], "bucket": int(bi), "from": mood_word(b), "to": mood_word(a),
                              "delta": round(float(d), 2), "posts": ev["id"].astype(int).tolist()})
        flips = sorted(flips, key=lambda x: -x["delta"])[:1]
        # emotions over time (stance categories)
        stance_series = {st: [0] * len(rng) for st in STANCE_ORDER}
        for (b, st), g in sub.groupby(["bucket", "stance"]):
            stance_series[st][bidx[b]] = int(len(g))
        stance_counts = [{"name": st, "count": int(c)} for st, c in sub["stance"].value_counts().items()]
        # audience (aggregate only; small groups hidden)
        reg = [find_region(l, t) for l, t in zip(sub["location"], sub["text"])]
        interest = []
        for t in sub["clean"]:
            w = set(words(t))
            interest += [nm for nm, kws in INTERESTS.items() if w & set(kws)]
        profile_text = (sub["bio"].fillna("") + " " + sub["clean"]).tolist()
        audience = {"language": shares(sub["lang"], args.min_group), "region": shares(reg, args.min_group),
                    "age": shares([label_by_signals(t, AGE_SIGNALS) for t in profile_text], args.min_group),
                    "interest": shares(interest, args.min_group),
                    "profession": shares([label_by_signals(t, PROFESSIONS) for t in profile_text], args.min_group)}
        platforms = {p: int(c) for p, c in sub["platform"].value_counts().items()}
        # influencers + graph for this narrative
        isub = inter[inter["post_id"].isin(sub["id"])]
        users = set(sub["user"])
        cand = users | set(isub["dst"])
        top = sorted(cand, key=lambda u: -pr.get(u, 0))[:50]
        tset = set(top)
        counts_u = sub["user"].value_counts()
        first_post = sub.groupby("user")["bucket"].min().map(lambda b: bidx[b]).to_dict()
        first_tgt = isub.groupby("dst")["bucket"].min().map(lambda b: bidx[b]).to_dict()
        H = lambda u: hid(u, show=args.show_handles)
        nodes = [{"id": H(u), "label": H(u), "score": round(float(pr.get(u, 0)), 5), "segment": seg_of(u),
                  "first": int(min(first_post.get(u, 10 ** 6), first_tgt.get(u, 10 ** 6)) if (u in first_post or u in first_tgt) else 0)}
                 for u in top]
        edges = [{"s": H(a), "t": H(b), "w": int(d["weight"])} for a, b, d in G.subgraph(tset).edges(data=True)] if G.number_of_edges() else []
        influencers = [{"user": H(u), "score": round(float(pr.get(u, 0)), 5), "segment": seg_of(u),
                        "posts": int(counts_u.get(u, 0))} for u in top[:6]]
        # spread and flow between segments
        first = sub.groupby("seg")["created_at"].min().sort_values()
        spread = [{"segment": s, "first_seen": t.strftime(fmt), "bucket": int(bidx[t.floor(unit)]),
                   "posts": int((sub["seg"] == s).sum())} for s, t in first.items() if s in seg_names]
        mi = isub[isub["src_seg"].isin(main_segs) & isub["dst_seg"].isin(main_segs)]
        matrix = [[int(((mi["src_seg"] == a) & (mi["dst_seg"] == b)).sum()) for b in main_segs] for a in main_segs]
        cross = [None] * len(rng)
        for b, g in mi.groupby("bucket"):
            cross[bidx[b]] = round(float((g["src_seg"] != g["dst_seg"]).mean()), 3)
        flow = {"segments": main_segs, "matrix": matrix, "cross": cross, "total": int(len(mi))}
        seed_row = sub.iloc[0]
        seed = {"user": H(seed_row["user"]), "segment": seed_row["seg"], "date": seed_row["created_at"].strftime(fmt), "post": int(seed_row["id"])}
        # evidence-based insight (every claim cites post ids)
        non_neutral = [s for s in stance_counts if s["name"] != "Neutral"] or stance_counts
        top_st = non_neutral[0]["name"] if non_neutral else "Neutral"
        top_st_share = round(100 * non_neutral[0]["count"] / len(sub)) if non_neutral else 0
        sarc_pct = round(100 * float(sub["sarcasm"].mean()), 1)
        ev_ids = sub.reindex(sub["sent"].abs().sort_values(ascending=False).index).head(3)["id"].astype(int).tolist()
        if len(sub) < 15:
            text, ok = f"Not enough evidence yet ({len(sub)} posts) to explain this narrative.", False
        else:
            text = (f"This narrative is {trend}: recent volume is {burst:+.1f} standard deviations from its earlier baseline "
                    f"across {len(sub)} posts. Overall mood is {mood_word(sub['sent'].mean())} and the strongest feeling is "
                    f"{top_st.lower()} ({top_st_share}% of posts). It first appeared on {seed['date']} from {seed['user']} "
                    f"in {seed['segment']} [#{seed['post']}]")
            if len(spread) > 1:
                text += f", then reached {spread[1]['segment']} on {spread[1]['first_seen']}"
            text += "."
            if flips:
                f = flips[0]
                text += (f" In {f['segment']} the mood turned {f['to']} (from {f['from']}) around {f['date']}, see "
                         + ", ".join(f"[#{p}]" for p in f["posts"]) + ".")
            ok = True
        cite = set(flips[0]["posts"]) if flips else set()
        cite.update(ev_ids + [seed["post"]])
        samples = sub.sample(min(6, len(sub)), random_state=1)["id"].astype(int).tolist()
        needed.update(cite)
        needed.update(samples)
        narratives.append({
            "id": tid, "label": " · ".join(kw), "keywords": kw, "posts": int(len(sub)), "burst": round(burst, 2),
            "trend": trend, "mean_sent": round(float(sub["sent"].mean()), 3), "sarcasm_pct": sarc_pct,
            "stance_counts": stance_counts, "stance_series": stance_series, "platforms": platforms,
            "dates": dates, "volume": vol.astype(int).tolist(), "sent_all": sent_all, "sent_seg": sent_seg,
            "flips": flips, "audience": audience, "influencers": influencers, "spread": spread, "flow": flow, "seed": seed,
            "graph": {"nodes": nodes, "edges": edges},
            "insight": {"text": text, "ok": ok, "evidence": sorted(cite)}, "samples": samples,
        })
    narratives.sort(key=lambda n: -n["burst"])

    # 6. save derived tables back into the database
    print("[6/7] saving results to the database ...")
    conn.execute("DELETE FROM scores")
    conn.execute("DELETE FROM narratives")
    conn.execute("DELETE FROM metrics")
    conn.executemany("INSERT INTO scores VALUES(?,?,?,?,?,?,?,?)",
                     [(int(r.id), float(r.sent), r.emo, r.stance, int(r.sarcasm), r.lang, r.seg, int(r.topic)) for r in df.itertuples()])
    for n in narratives:
        conn.execute("INSERT INTO narratives VALUES(?,?,?,?,?,?)", (n["id"], n["label"], n["posts"], n["burst"], n["trend"], n["seed"]["date"]))
        conn.executemany("INSERT INTO metrics VALUES(?,?,?,?)", [(n["id"], d, v, s) for d, v, s in zip(n["dates"], n["volume"], n["sent_all"])])
    conn.commit()

    # 7. export for the dashboard
    posts = {}
    for i in needed:
        r = by_id.loc[int(i)]
        posts[int(i)] = {"t": r["text"][:260], "u": hid(r["user"], show=args.show_handles), "d": r["created_at"].strftime(fmt),
                         "s": round(float(r["sent"]), 2), "e": r["stance"], "seg": r["seg"], "p": str(r["platform"] or ""),
                         "sarc": int(r["sarcasm"])}
    data = {
        "meta": {"dataset": args.dataset, "synthetic": bool(args.synthetic), "mode": mode, "live": bool(args.live),
                 "generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "database": "SQLite",
                 "models": {"sentiment": "lexicon (fast mode)" if mode == "fast" else args.sent_model,
                            "emotion": "lexicon (fast mode)" if mode == "fast" else args.emo_model,
                            "sarcasm": args.sarcasm_model or "rule-based (low confidence)"},
                 "unit": unit, "start": dates[0], "end": dates[-1], "min_group": args.min_group,
                 "segments_from": graph_mode, "handles_hidden": not args.show_handles,
                 "platforms": sorted(set(p for p in df["platform"] if p)) or ["unspecified"]},
        "kpis": {"posts": int(n_posts), "users": int(df["user"].nunique()), "narratives": len(narratives),
                 "mean_sent": round(float(df["sent"].mean()), 3), "sarcasm_pct": round(100 * float(df["sarcasm"].mean()), 1)},
        "segments": segments, "keywords": keywords, "narratives": narratives, "posts": posts,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    js = json.dumps(data, default=jsonable, ensure_ascii=False)
    out.write_text("window.DATA = " + js + ";\n", encoding="utf-8")
    out.with_suffix(".json").write_text(js, encoding="utf-8")
    conn.close()
    print(f"[7/7] done: {out} ({len(narratives)} narratives, {len(keywords)} rising keywords)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", nargs="*", default=[], help="CSV files to add to the database (can be empty to re-analyse)")
    ap.add_argument("--db", default="socialpulse.db")
    ap.add_argument("--out", default="docs/data.js")
    ap.add_argument("--map", help='rename columns, e.g. "text=tweet,created_at=date,user=username"')
    ap.add_argument("--platform", default="x", help="platform name for rows without a platform column")
    ap.add_argument("--dataset", default="Custom dataset")
    ap.add_argument("--synthetic", action="store_true", help="mark data as synthetic in the dashboard")
    ap.add_argument("--live", action="store_true", help="dashboard auto-refreshes (used by live.py)")
    ap.add_argument("--fast", action="store_true", help="lexicon scoring, no model downloads (for testing)")
    ap.add_argument("--embed", action="store_true", help="cluster on multilingual sentence embeddings")
    ap.add_argument("--embed-model", default="paraphrase-multilingual-MiniLM-L12-v2")
    ap.add_argument("--sent-model", default=DEFAULT_SENT_MODEL)
    ap.add_argument("--emo-model", default=DEFAULT_EMO_MODEL)
    ap.add_argument("--sarcasm-model", default=None, help="optional irony model; default is a rule-based flag")
    ap.add_argument("--topics", type=int, default=0, help="number of narratives (0 = automatic)")
    ap.add_argument("--max", type=int, default=2500, help="max posts to analyse")
    ap.add_argument("--min-group", type=int, default=5, help="hide audience groups smaller than this")
    ap.add_argument("--show-handles", action="store_true", help="show real handles (default: hashed)")
    run(ap.parse_args())


if __name__ == "__main__":
    main()
