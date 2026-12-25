# START HERE — SocialPulse AI

This guide explains how to run SocialPulse AI using X datasets, live Telegram collection, or optional sample data.

## 1. Prerequisites

- Python 3.11 or newer
- Git
- Web browser
- Internet connection
- Telegram account and API credentials (for Telegram collection)

## 2. Clone the Repository

```bash
git clone https://github.com/Nidhi-z/socialpulse-ai.git
cd socialpulse-ai
```

## 3. View the Existing Dashboards

The repository already includes generated dashboard data.

Start a local web server:

```bash
python -m http.server 8000
```

Open `http://localhost:8000/docs/` in your browser.

Use the dashboard navigation to switch between X and Telegram.

**Note:** This displays saved dashboard results. It does not start data collection.

## 4. Run X Dataset Analysis

SocialPulse uses recorded X/Twitter datasets from Kaggle.

**Step 1:** Download the Kaggle dataset and place its original CSV files inside:

```text
data/x/
```

The CSV files must contain these columns:

- `Date`
- `Time`
- `User`
- `Tweet`

**Step 2:** Install AI/ML dependencies:

```bash
pip install -r requirements-ml.txt
```

**Step 3:** Clean and combine the CSV files:

```bash
python clean_x.py
```

This generates `data/x/clean.csv`.

**Step 4:** Run the analysis:

```bash
python pipeline.py --input data/x/clean.csv --platform x --topics 6 --max 3000
```

The results are exported to `docs/data.js` for the X dashboard.

## 5. Run Live Telegram Collection

SocialPulse uses Telethon to collect text posts from public Telegram channels.

**Step 1:** Get your Telegram API ID and API Hash from:

https://my.telegram.org

**Step 2:** Set your credentials in Windows PowerShell:

```powershell
$env:TG_API_ID="YOUR_API_ID"
$env:TG_API_HASH="YOUR_API_HASH"
```

**Step 3:** Run one collection and analysis cycle:

```bash
python live.py --channels channel_one channel_two --once
```

Replace the example names with public Telegram channel usernames (without `@`).

For continuous collection every 10 minutes:

```bash
python live.py --channels channel_one channel_two --every 10
```

Press `Ctrl + C` to stop collection.

Telegram results are stored in `live.db` and exported to `docs/live_data.js`.

**Note:** The first run requires Telegram account authentication. The current fetcher collects channel text posts, not discussion comments.

## 6. Optional: Test with Synthetic Sample Data

A synthetic sample dataset is included for testing without downloading Kaggle data or configuring Telegram.

To regenerate it:

```bash
python make_sample.py
```

Run the sample analysis:

```bash
python pipeline.py --input data/sample/sample_posts.csv --db sample_test.db --out docs/data.js --synthetic --fast --topics 5 --dataset "Synthetic Sample"
```

This generates synthetic dashboard results for testing. It does not represent real X or Telegram data.

---

**SocialPulse AI — See the story behind every conversation.** 