"""Convenience launcher for the OmniPost Marketing Bot desktop/web app and CLI."""

from __future__ import annotations

import argparse
import threading
import time
import webbrowser

import uvicorn

from app.config import settings
from app.database import Database
from app.main import seed_demo_data
from app.scheduler import MarketingEngine


def open_browser_later(url: str) -> None:
    time.sleep(1.3)
    webbrowser.open(url)


def main() -> None:
    parser = argparse.ArgumentParser(description="OmniPost Multi-Platform Marketing Bot")
    parser.add_argument("--host", default=settings.app_host, help="Bind host (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=settings.app_port, help="Bind port (default 8000)")
    parser.add_argument("--headless", action="store_true", help="Do not auto-open browser window")
    parser.add_argument("--seed", action="store_true", help="Seed sample bag campaign if catalog is empty")
    args = parser.parse_args()

    if args.seed:
        db = Database()
        engine = MarketingEngine(db)
        seed_demo_data(db, engine)

    url = f"http://{args.host}:{args.port}"
    print(f"Starting OmniPost Marketing Bot at {url}")
    if not args.headless:
        threading.Thread(target=open_browser_later, args=(url,), daemon=True).start()

    uvicorn.run("app.main:app", host=args.host, port=args.port, reload=False)


if __name__ == "__main__":
    main()
