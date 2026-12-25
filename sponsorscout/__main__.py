"""Start SponsorScout on this computer and open it in the browser. Add --website to run it on a host."""
import argparse
import os
import socket
import sys
import threading
import webbrowser
from pathlib import Path

import uvicorn

from .access import Site
from .server import create_app
from .store import Store

OUT = Path(__file__).resolve().parent.parent / "out"


def main():
    p = argparse.ArgumentParser(prog="python -m sponsorscout", description=__doc__)
    p.add_argument("--demo", action="store_true", help="free offline run with placeholder text")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--website", action="store_true", help="run as a website with invites and spending limits")
    args = p.parse_args()

    if args.website:
        data = Path(os.environ.get("SPONSORSCOUT_DATA") or OUT)
        app = create_app(Store(data / "website.db"), site=Site.from_environment())
        # One process only: running budgets are kept in memory.
        uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT") or args.port), workers=1)
        return

    url = f"http://127.0.0.1:{args.port}"
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", args.port)) == 0:
            sys.exit(f"SponsorScout, or something else, is already using {url}. Open that page, or add --port 8766.")

    demo = None
    if args.demo:
        from .demo import DemoClaude
        demo = DemoClaude(delay=0.7)
    app = create_app(Store(OUT / ("demo-campaigns.db" if demo else "campaigns.db")), demo)
    print(f"SponsorScout is running at {url}\nKeep this window open while you use it. Close it to stop.")
    if not args.no_browser:
        threading.Timer(1, webbrowser.open, [url]).start()
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
