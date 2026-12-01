#!/usr/bin/env python3
"""Run AI Daily on your own computer.

    python3 serve.py              # http://localhost:8000, opens your browser
    python3 serve.py --port 9000 --no-browser

Opening or refreshing the page re-fetches every feed if the data is older than
--max-age minutes (default 10). The Refresh button always fetches right away.
"""
from __future__ import annotations

import argparse
import http.server
import json
import threading
import time
import webbrowser
from functools import partial
from pathlib import Path

import build

DOCS = Path(__file__).resolve().parent / "docs"
_lock = threading.Lock()


def age_minutes() -> float:
    try:
        return (time.time() - build.OUT.stat().st_mtime) / 60
    except FileNotFoundError:
        return float("inf")


def rebuild(max_age: float) -> None:
    with _lock:  # concurrent refreshes share one fetch
        if age_minutes() >= max_age:
            build.build(days=30, quiet=True)


class Handler(http.server.SimpleHTTPRequestHandler):
    max_age = 10.0

    def do_GET(self):
        if self.path.split("?")[0].endswith("/data/news.json"):
            rebuild(self.max_age)
        super().do_GET()

    def do_POST(self):
        if self.path.split("?")[0].endswith("/api/refresh"):
            rebuild(0.5)  # ignore double-clicks within 30 seconds
            body = json.dumps({"ok": True}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_error(404)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, fmt, *args):  # keep the terminal quiet
        pass


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--max-age", type=float, default=10.0, help="minutes before a page load re-fetches feeds")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    Handler.max_age = args.max_age
    if age_minutes() >= args.max_age:
        print("Fetching feeds…")
        build.build(days=30)
    server = http.server.ThreadingHTTPServer((args.host, args.port), partial(Handler, directory=str(DOCS)))
    url = f"http://{'localhost' if args.host in ('127.0.0.1', '0.0.0.0') else args.host}:{args.port}/"
    print(f"AI Daily is running at {url}  (Ctrl+C to stop)")
    if not args.no_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
