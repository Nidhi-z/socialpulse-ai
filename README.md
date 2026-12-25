# 🌐 SocialPulse AI 

** Narrative Flow : Turning social media conversations into meaningful insights.**

SocialPulse AI is an AI-powered social media analytics platform that analyses public conversations from **X and Telegram** to discover emerging narratives, understand emotions, track public sentiment, and explore how information spreads across communities.

## ✨ Key Features

- **Multiplatform Data Collection:** X datasets, Telegram posts, and CSV integration.
- **Sentiment Analysis:** Positive, neutral, and negative classification with mood scoring.
- **Emotion Detection:** Identifies Anxiety, Excitement, Support, Opposition, and Sadness.
- **Narrative Discovery:** Groups related conversations using machine learning.
- **Trend Detection:** Tracks rising narratives, keywords, and hashtags.
- **Audience Analysis:** Explores aggregate audience patterns and interests.
- **Network Analysis:** Identifies influential accounts and communities.
- **Narrative Spread:** Tracks how conversations move between groups.

## 🧠 AI & Machine Learning

- **Sentiment Model:** XLM-RoBERTa
- **Emotion Model:** Emotion-XLMR3
- **Topic Discovery:** TF-IDF + K-Means
- **Influence Analysis:** PageRank
- **Community Detection:** Louvain Algorithm

**Model Evaluation:** 63% sentiment accuracy on 60 manually reviewed posts, compared with a 43% word-list baseline. Emotion model accuracy has not yet been independently evaluated.

## 🛠️ Technology Stack

Python · Pandas · NumPy · Hugging Face · Scikit-learn · NetworkX · Telethon · SQLite · HTML · CSS · JavaScript · ECharts · Cytoscape.js · Git · GitHub

## 🚀 Run Locally

**Prerequisites:** Python 3.11+ and a web browser.

### 1. Clone the Repository

```bash
git clone https://github.com/Nidhi-z/socialpulse-ai.git
cd socialpulse-ai
```

### 2. Start the Local Server

```bash
python -m http.server 8000
```

Open `http://localhost:8000/docs/` in your browser to explore the dashboards.

No dependency installation is required just to view the pre-generated dashboards.

### 3. Explore the Full Project

For actual X dataset processing, live Telegram collection, AI model setup, and optional synthetic testing, refer to **[START_HERE.md](START_HERE.md)**.

## 🌐 Project Link

- **Live Demo:** https://nidhi-z.github.io/socialpulse-ai/

## 🔐 Privacy & Limitations

Uses public data, hashed account identifiers, and aggregate insights. Small groups are hidden. Sarcasm detection and demographic estimates are experimental. Telegram collection focuses on public channel posts, while network analysis uses available reply and mention interactions.

---

**SocialPulse AI — See the story behind every conversation.** 