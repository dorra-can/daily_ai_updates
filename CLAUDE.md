# AI Daily — notes for Claude

A personal AI-news aggregator. `build.py` (Python stdlib only) reads `sources.json`, fetches the RSS/Atom/YouTube/HN feeds,
tags each story with categories, and writes `docs/data/news.json`. `docs/index.html` is a single static page that renders
that JSON. `serve.py` serves it locally and rebuilds on refresh. `.github/workflows/update.yml` rebuilds hourly and deploys to GitHub Pages.

## Keep the main context small: delegate to the project subagents
The owner wants routine work done by cheaper subagents (defined in `.claude/agents/`), not in the main chat:
- **feed-scout** (Haiku): find and verify feed URLs for a new source. It returns `sources.json` lines.
- **feed-doctor** (Haiku): run the build, diagnose failing or empty feeds, and fix URLs.
- **category-tuner** (Sonnet): audit and tune the keyword rules that decide which tab a story lands in.
Use them for these jobs and relay only their short summaries. Never `cat` the whole of `docs/data/news.json`; it is big. Query it with a small python one-liner instead.

## Conventions
- `build.py` stays stdlib-only, so it runs on any machine and in Actions without `pip install`.
- `docs/data/news.json` is generated and gitignored. Don't commit it.
- Category keys: models, coding, safety, industry, research, videos. Tab labels live in both `build.py` (CATEGORIES) and `docs/index.html` (TABS). Keep them in sync.
- A new `org` value needs a colour in `ORG_COLORS` in `docs/index.html`.
- Check UI changes with Playwright (pre-installed): run `python3 serve.py --no-browser --port 8765` and take screenshots at 1200px and 390px widths.
