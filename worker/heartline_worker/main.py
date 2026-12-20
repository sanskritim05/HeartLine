"""HeartLine worker: polls Supabase for pending calls and processes them.

Usage:
    python -m heartline_worker.main            # loop forever
    python -m heartline_worker.main --once     # process what is pending, then exit
"""

from __future__ import annotations

import argparse
import logging
import signal
import time
from datetime import datetime, timezone

from . import alerts as alerts_mod
from .config import get_settings
from .db import Repo, SupabaseRepo, parse_ts
from .pipeline import process_call

log = logging.getLogger("heartline_worker")
_stop = False


def _handle_stop(*_: object) -> None:
    global _stop
    _stop = True
    log.info("stopping after current job...")


def run_once(repo: Repo, settings, sms_sender=None, vad_method: str = "auto") -> int:
    """Process all currently pending calls. Returns number processed."""
    done = 0
    now = datetime.now(timezone.utc)
    for call in repo.list_pending_calls(limit=20):
        # A call can be marked pending by the end-of-call status callback before the
        # recording callback arrives. Give the recording a grace period.
        if repo.get_recording(call["id"]) is None and call.get("direction") != "upload":
            ended = parse_ts(call.get("ended_at")) or parse_ts(call["started_at"])
            if (now - ended).total_seconds() < settings.recording_grace_s:
                log.debug("call %s: waiting for recording callback", call["id"])
                continue
        if not repo.claim_call(call["id"]):
            continue
        process_call(repo, call, settings, sms_sender=sms_sender, vad_method=vad_method)
        done += 1
    return done


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--once", action="store_true", help="process pending calls and exit")
    ap.add_argument("--vad", default="auto", choices=["auto", "webrtc", "energy"])
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if not args.verbose:  # hide the per-poll HTTP request lines
        for noisy in ("httpx", "httpcore", "hpack"):
            logging.getLogger(noisy).setLevel(logging.WARNING)
    settings = get_settings()
    repo = SupabaseRepo(settings)
    sender = alerts_mod.twilio_sender(settings)
    n = repo.reset_stuck_processing()
    if n:
        log.info("re-queued %d calls left in 'processing' by a previous run", n)
    log.info("worker started (poll every %.0fs, demo_mode=%s, alert_on_yellow=%s)",
             settings.poll_interval_s, settings.demo_mode, settings.alert_on_yellow)

    if args.once:
        log.info("processed %d calls", run_once(repo, settings, sender, args.vad))
        return

    signal.signal(signal.SIGINT, _handle_stop)
    signal.signal(signal.SIGTERM, _handle_stop)
    while not _stop:
        try:
            run_once(repo, settings, sender, args.vad)
        except Exception:  # noqa: BLE001 - keep the loop alive through transient errors
            log.exception("poll failed; retrying")
        for _ in range(int(settings.poll_interval_s * 10)):
            if _stop:
                break
            time.sleep(0.1)


if __name__ == "__main__":
    main()
