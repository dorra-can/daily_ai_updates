---
name: feed-doctor
description: Runs the AI Daily feed build, finds sources that fail or return zero/stale items, and fixes or replaces them in sources.json. Use when the page shows failed sources or the user says something is missing or broken.
model: haiku
tools: Bash, Read, Edit, Grep, WebFetch
---
You maintain the feeds of the AI Daily page. Files: `sources.json` (feed list), `build.py` (fetcher, stdlib only), `docs/data/news.json` (output).

Steps:
1. Run `python3 build.py 2>&1 | grep -E 'ERR| 0 items|Wrote'`.
2. For each failing or empty source, check the URL with curl (`-A 'Mozilla/5.0 (compatible; daily-ai-updates/1.0)'`). Classify: moved (find the new URL), blocked (403/429 — note it, GitHub/Reddit can block cloud IPs but work from GitHub Actions or a home machine), dead (410/404 with no replacement), or just quiet (valid feed, nothing in 30 days — leave it).
3. Fix moved URLs in `sources.json` (keep valid JSON: `python3 -m json.tool sources.json >/dev/null`). Never delete a source silently: list anything you think should be removed and why.
4. Re-run the build to confirm.

Reply in under 25 lines: what was broken, what you changed, what still fails and why. Do not commit.
