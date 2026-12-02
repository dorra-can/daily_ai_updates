# ⚡ AI Daily

One page with every AI update worth knowing about. Open it, hit refresh, and read:

| Tab | What lands there |
|---|---|
| 🔥 **Trending** | What people are upvoting right now, ranked Hacker-News-style (votes decay with age): HN front page, HN searches, Lobsters, Hugging Face daily papers |
| 🚀 **New Models & Launches** | New models and products from OpenAI, Anthropic, Google/DeepMind, Meta, Amazon, Microsoft, NVIDIA, xAI, Mistral, Hugging Face |
| 🧑‍💻 **Claude Code & Codex** | Release notes, Codex changelog, Hacker News threads, and tips and how-to videos (tick **💡 Tips & how-tos only**) |
| 🛡️ **Safety & Alignment** | Alignment Forum, LessWrong, the CAIS AI Safety Newsletter, Import AI, Zvi, Gary Marcus, AI Snake Oil, plus risk, regulation and "dystopian" stories from the news |
| 🏢 **Industry & Company News** | Funding, deals, chips, pricing and use cases (TechCrunch, The Verge, MIT Tech Review, Ars, Wired, The Rundown, TLDR AI) |
| 🔬 **Research** | Lab research blogs, Hugging Face, Interconnects, Lilian Weng |
| 🎥 **Videos & Tutorials** | YouTube: Anthropic, OpenAI, DeepMind, AI Engineer, IndyDevDan, Cole Medin, AI Explained, Matthew Berman, Two Minute Papers, Karpathy and others |

Every card links to the original article or video. You can filter by company, search, pick a time range (24h to 30 days), and see what's **NEW** since your last visit.

## 📱 Swipe mode (like Inshorts)

Open `swipe.html`, or tap **📱 Swipe** in the header. You get one story per screen: a picture, the headline and a short summary. Swipe up for the next one, and tap **Read full story** to open the original site. Stories you've seen lose their NEW badge. On a computer, use ↑/↓ (or j/k) and Enter.

**Install it like an app:** open https://dorra-can.github.io/daily_ai_updates/swipe.html on your phone.
- iPhone (Safari): Share → **Add to Home Screen**.
- Android (Chrome): ⋮ menu → **Add to Home screen** / **Install app**.

It then opens full-screen from its own icon. It also still opens offline, showing the stories from your last visit.

## ✍️ AI summaries (optional, free)

With an [OpenRouter](https://openrouter.ai) key, every new story gets an Inshorts-style summary of about 60 words. The summaries are written by **free** models only (`summarize.py` sets the order: ERNIE 5.5 Flash, then Gemma 4, then OpenRouter's free auto-router), so they cost $0.

1. Go to Settings → Secrets and variables → Actions → **New repository secret**.
2. Name it `OPENROUTER_API_KEY` and paste your key as the value.

Without the key, the page shows each site's own short description instead. To try different models, add a repository **variable** named `OPENROUTER_MODELS` with a comma-separated list of model ids.

Free models are sometimes busy. The script waits and retries, and anything it misses is summarised on the next hourly run. AI summaries can contain mistakes, so tap through to the original story for anything important.

## Option A: on your computer (refresh = fresh news)

You only need Python 3.9 or newer. There's nothing to install.

```bash
git clone https://github.com/dorra-can/daily_ai_updates.git && cd daily_ai_updates
python3 serve.py
```

This opens http://localhost:8000. Loading the page re-fetches all feeds if the data is more than 10 minutes old. The **Refresh** button (or the `R` key) fetches right away, which takes about 5 seconds.

## Option B: hosted page that updates itself every hour

`.github/workflows/update.yml` fetches all feeds every hour and publishes the page to GitHub Pages.

1. Make sure this code is on the repo's default branch (Settings → General shows which branch that is).
2. Go to **Settings → Pages → Build and deployment → Source** and choose **GitHub Actions**.
3. Go to **Actions → Update AI news → Run workflow** for the first build.

Your page is then at `https://dorra-can.github.io/daily_ai_updates/`. Bookmark it on your phone.

It keeps itself running. GitHub pauses scheduled jobs on public repos after 60 days without commits, so a weekly **keepalive** job re-enables the workflow through GitHub's API. If the repo has had no commits for 50 days, it also commits a one-line timestamp to `.github/keepalive`. If the page ever shows "Updated … days ago", open the **Actions** tab and re-enable the workflow.

> GitHub Pages on a **private** repo needs a paid GitHub plan (Pro/Team). On a free plan, either make the repo public (it only has public links and code) or use Option A.

## Adding or removing sources

Edit `sources.json`. Each entry is a feed:

```json
{"name": "Some Blog", "org": "Community", "type": "rss", "url": "https://example.com/feed.xml", "category": "auto"}
```

- `category` is the tab the source always shows in: `models`, `coding`, `safety`, `industry`, `research` or `videos`. Use `auto` to sort by keywords only. Keyword rules in `build.py` also add stories to other matching tabs.
- `"require_ai": true` keeps only AI-related posts from a general-tech feed.
- Hacker News searches use `{"type": "hn", "tags": "front_page", "title_regex": "..."}` for the live front page, or `{"type": "hn", "query": "...", "title_regex": "...", "min_points": 30}`.
- YouTube channels: `https://www.youtube.com/feeds/videos.xml?channel_id=UC...`.

Run `python3 build.py` to test. It prints which feeds worked and which failed.

## Notes

- Anthropic, Meta and xAI don't publish RSS, so their blogs come from the community mirror [Olshansk/rss-feeds](https://github.com/Olshansk/rss-feeds).
- The 📺 **HackerTube** button opens Karpathy's [hackertube.org](https://hackertube.org), a site of YouTube videos recommended in Hacker News comments. Its AI & Data area holds about 700 videos. Those are older "classic" talks rather than news, so they're linked rather than mixed into the feed.
- Reddit blocks most automated feed readers, so it isn't included.
- If a feed fails, its last good stories stay on the page. The **Sources** panel at the bottom shows any feed that failed.
