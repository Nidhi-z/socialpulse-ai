# START HERE (easy version)

## What is this?
SocialPulse AI reads social media posts and shows, on one dashboard:
mood, who is talking, what is trending, and who influences whom.

## Tools you need (all free)
- VS Code (code editor): code.visualstudio.com
- Python 3.11 or newer: python.org
- Git + a GitHub account
- Kaggle account (to download real X/Twitter data)
- OBS Studio (record your demo video)
- Chrome (to view the dashboard)
- Optional: Google Colab (if your laptop is slow), Telegram account (live data)

## Run the demo (2 minutes)
1. Open the folder in VS Code. Open the Terminal.
2. `pip install -r requirements.txt`
3. `python make_sample.py`
4. `python pipeline.py --synthetic --fast`
5. Open `docs/index.html` in Chrome. Done.

## Use REAL data (4 steps)
1. Download an X/Twitter CSV from Kaggle. Put it in `data/x/`.
2. Check the column names. Need: text, created_at, user.
   If yours differ, tell the code, for example:
   `--map "text=tweet,created_at=date,user=username"`
3. `pip install -r requirements-ml.txt`
4. `python pipeline.py --input data/x --platform x --map "text=tweet,created_at=date,user=username"`
   (no `--fast` = uses the real AI models. First run downloads them.)

## Add Telegram (optional, live)
1. Get free API ID and hash at my.telegram.org.
2. Set env vars TG_API_ID and TG_API_HASH.
3. `python telegram_fetch.py --channels channelname1,channelname2`
4. `python live.py` repeats it every few minutes. The dashboard refreshes itself.

## Check accuracy (shows judges you care)
Label about 50 posts in `data/labelled.csv` (columns: text,label), then `python evaluate.py`.

## Put it on GitHub
1. `git init`, `git add .`, `git commit -m "SocialPulse AI"`
2. Push to a new GitHub repo.
3. Repo Settings, Pages, choose the `docs` folder. You get a live link.

## Database
It is one file: `socialpulse.db` (SQLite, no server). Your real one is git-ignored.
A small fake sample is in `data/sample/sample.db`.

## NEVER upload
`.env` files and `.session` files (they are your Telegram login).

## Honest limits (say these in your video, judges like honesty)
- Sarcasm and age are rough guesses. Age is marked "experimental".
- Network uses replies and mentions, not follower lists.
- X data comes from a saved dataset because the X API is paid.
