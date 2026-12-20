#!/usr/bin/env python
"""Seed 6 FAKE demo patients with 14 days of synthetic call history.

Every day's call is a synthetic reading WAV pushed through the real pipeline
(features -> per-line baseline -> risk), so the dashboard shows what HeartLine
would actually compute. No real people, no real patient data.

Patients
  Maria Lopez     trending to RED: voice drifts from day 10, YES answers days 12-14
  James Carter    switches from landline to a cell phone on day 9: separate baseline, NO alarm
  Dorothy Kim     one unusable low-SNR call on day 8
  Robert Hughes   stable
  Linda Nguyen    stable (one 'not sure' answer)
  Samuel Okafor   stable, slower natural speaker

Usage
  python scripts/seed_demo.py --dry-run          # in-memory, prints the timeline
  python scripts/seed_demo.py --reset            # write to Supabase (replaces previous demo data)
"""

from __future__ import annotations

import argparse
import io
import logging
import sys
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from heartline_worker.alerts import SmsResult  # noqa: E402
from heartline_worker.config import get_settings  # noqa: E402
from heartline_worker.db import MemoryRepo, SupabaseRepo  # noqa: E402
from heartline_worker.pipeline import process_call  # noqa: E402
from heartline_worker.synth import ReadingSpec, apply_channel, synth_reading  # noqa: E402

log = logging.getLogger("seed_demo")
DAYS = 14
NO = {"q1_breath": "no", "q2_swelling": "no", "q3_pillows": "no"}


@dataclass
class DemoPatient:
    name: str
    phone: str
    syllable_s: float = 0.20
    pause_s: float = 0.32
    phrases: list[int] = field(default_factory=lambda: [6, 7])
    f0: float = 130.0
    alt_phones: list[str] = field(default_factory=list)


PATIENTS = [
    DemoPatient("Maria Lopez", "+14105550101", 0.20, 0.32, [6, 7], 190),
    DemoPatient("James Carter", "+14105550102", 0.19, 0.30, [6, 7], 115, alt_phones=["+14105550112"]),
    DemoPatient("Dorothy Kim", "+14105550103", 0.21, 0.35, [6, 7], 180),
    DemoPatient("Robert Hughes", "+14105550104", 0.20, 0.30, [6, 7], 110),
    DemoPatient("Linda Nguyen", "+14105550105", 0.19, 0.33, [4, 5, 4], 200),
    DemoPatient("Samuel Okafor", "+14105550106", 0.24, 0.40, [4, 5, 4], 105),
]


def day_plan(p: DemoPatient, day: int, rng: np.random.Generator) -> tuple[ReadingSpec, dict, str, str]:
    """Return (spec, responses, line_number, channel) for a patient on a given day (1-based)."""
    syl = p.syllable_s * rng.normal(1, 0.025)
    words = list(p.phrases)
    pauses = [p.pause_s * rng.normal(1, 0.08) for _ in range(len(words) - 1)]
    snr, breath = 32.0, None
    responses = dict(NO)
    line, channel = p.phone, "landline"

    if p.name == "Maria Lopez" and day >= 10:
        k = day - 9  # 1..5 increasingly breathless
        words = [4, 5, 4] if k <= 2 else [3, 3, 4, 3]
        syl = p.syllable_s * (1 + 0.05 * k)
        pauses = [(0.32 + 0.12 * k) * rng.normal(1, 0.05) for _ in range(len(words) - 1)]
        breath = -24
        if day >= 12:
            responses = {"q1_breath": "yes", "q2_swelling": "yes" if day >= 13 else "no", "q3_pillows":
                         "yes" if day == 14 else "unsure"}
    if p.name == "James Carter" and day >= 9:
        line, channel = p.alt_phones[0], "cell"
    if p.name == "Dorothy Kim" and day == 8:
        snr = 3.0
    if p.name == "Linda Nguyen" and day == 6:
        responses = {**NO, "q3_pillows": "unsure"}

    spec = ReadingSpec(phrase_words=words, pauses_s=pauses, syllable_s=syl, f0_start=p.f0 * 1.1,
                       f0_end=p.f0 * 0.85, snr_db=snr, breath_db=breath, seed=int(rng.integers(1e9)))
    return spec, responses, line, channel


def wav_bytes(spec: ReadingSpec, channel: str) -> tuple[bytes, float]:
    s = synth_reading(spec)
    y, sr = apply_channel(s.audio, s.sr, channel, seed=spec.seed)
    buf = io.BytesIO()
    sf.write(buf, y, sr, format="WAV", subtype="PCM_16")
    return buf.getvalue(), len(y) / sr


def simulated_sms(to: str, body: str) -> SmsResult:
    log.info("[seed: SMS not sent] to=%s: %s", to, body)
    return SmsResult("simulated")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="use an in-memory repo; touch nothing remote")
    ap.add_argument("--reset", action="store_true", help="delete existing demo patients first")
    ap.add_argument("--nurse-phone", default=None, help="nurse number stored on demo patients")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING, format="%(levelname)s %(message)s")

    import os
    settings = get_settings()
    nurse = args.nurse_phone or os.getenv("DEMO_NURSE_PHONE", "+15005550006")
    repo = MemoryRepo() if args.dry_run else SupabaseRepo(settings)

    if args.reset and not args.dry_run:
        repo.t("patients").delete().eq("is_demo", True).execute()
        print("deleted previous demo patients (cascade)")

    tz = ZoneInfo(settings.timezone)
    today = datetime.now(tz).date()
    rng = np.random.default_rng(args.seed)
    print("Seeding FAKE demo data (synthetic audio through the real pipeline)\n")

    for p in PATIENTS:
        row = {"name": p.name, "phone_number": p.phone, "alt_phone_numbers": p.alt_phones,
               "nurse_phone": nurse, "discharge_date": (today - timedelta(days=DAYS + 1)).isoformat(),
               "enrolled_at": datetime.combine(today - timedelta(days=DAYS + 1), time(9), tz).isoformat(),
               "active": True, "is_demo": True, "is_study": False}
        patient = repo.add_patient(**row) if args.dry_run else repo.insert("patients", row)[0]
        timeline = []
        for day in range(1, DAYS + 1):
            spec, responses, line, channel = day_plan(p, day, rng)
            started = datetime.combine(today - timedelta(days=DAYS - day), time(10, 0), tz)
            minutes = int(rng.integers(0, 50))
            started = (started + timedelta(minutes=minutes)).astimezone(timezone.utc)
            call_row = {"patient_id": patient["id"], "direction": "outbound", "started_at": started.isoformat(),
                        "ended_at": (started + timedelta(minutes=2)).isoformat(), "caller_number": line,
                        "line_key": line, "status": "completed", "processing_status": "pending"}
            data, dur = wav_bytes(spec, channel)
            if args.dry_run:
                call = repo.add_call(**call_row)
                repo.set_responses(call["id"], responses)
                path = f"calls/{call['id']}.wav"
                repo.upload_file("recordings", path, data, "audio/wav")
                repo.add_recording(call["id"], storage_path=path, duration_s=dur)
            else:
                call = repo.insert("calls", call_row)[0]
                repo.insert("responses", [{"call_id": call["id"], "question_key": q,
                                           "digit": {"yes": "1", "no": "2", "unsure": "3"}[v], "parsed_value": v}
                                          for q, v in responses.items()])
                path = f"calls/{call['id']}.wav"
                repo.upload_file(settings.recordings_bucket, path, data, "audio/wav")
                repo.insert("recordings", {"call_id": call["id"], "task": "reading", "storage_path": path,
                                           "duration_s": dur})
            repo.claim_call(call["id"])
            res = process_call(repo, call, settings, sms_sender=simulated_sms, backdate_alerts=True)
            lvl = res.assessment.level if res.assessment else res.status
            timeline.append({"calibrating": "c", "green": "G", "yellow": "Y", "red": "R",
                             "unusable": "u"}.get(lvl, "!"))
        print(f"  {p.name:15s} {' '.join(timeline)}")

    print("\nlegend: c=calibrating G=green Y=yellow R=red u=unusable (days 1..14)")
    if args.dry_run:
        print(f"alerts that would be logged: {len(repo.alerts)}")
        for a in repo.alerts:
            print(f"  {a['alert_day']}: {a['message']}")


if __name__ == "__main__":
    main()
