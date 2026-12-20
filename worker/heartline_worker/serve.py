"""Run the worker loop behind a tiny HTTP health endpoint.

Free hosts such as Hugging Face Spaces (Docker) and Render web services expect
a process listening on a port. This starts the polling loop in a background
thread and answers GET / with a status line.

    PORT=7860 python -m heartline_worker.serve
"""

from __future__ import annotations

import logging
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

from . import alerts as alerts_mod
from .config import get_settings
from .db import SupabaseRepo
from .main import run_once

log = logging.getLogger("heartline_worker.serve")
STATE = {"last_poll": 0.0, "processed": 0, "errors": 0}


def loop() -> None:
    settings = get_settings()
    repo = SupabaseRepo(settings)
    sender = alerts_mod.twilio_sender(settings)
    repo.reset_stuck_processing()
    while True:
        try:
            STATE["processed"] += run_once(repo, settings, sender)
        except Exception:  # noqa: BLE001
            STATE["errors"] += 1
            log.exception("poll failed")
        STATE["last_poll"] = time.time()
        time.sleep(settings.poll_interval_s)


class Health(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        age = time.time() - STATE["last_poll"] if STATE["last_poll"] else -1
        body = (f"HeartLine worker OK. last poll {age:.0f}s ago, processed {STATE['processed']}, "
                f"errors {STATE['errors']}. Research prototype; not a medical device.\n").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:  # keep logs quiet
        pass


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for noisy in ("httpx", "httpcore", "hpack"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    threading.Thread(target=loop, daemon=True).start()
    port = int(os.getenv("PORT", "7860"))
    log.info("health endpoint on :%d", port)
    HTTPServer(("0.0.0.0", port), Health).serve_forever()


if __name__ == "__main__":
    main()
