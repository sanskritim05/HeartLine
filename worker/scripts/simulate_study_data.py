#!/usr/bin/env python
"""Generate a SIMULATED volunteer-study dataset (synthetic WAVs + session log).

PURPOSE: prove the study analysis and figure pipeline end to end before real
volunteer sessions exist. Results from this data are NOT evidence about
HeartLine's performance and must never be reported as study results.
Every row is tagged source=simulated and figures are watermarked.

Design mirrors STUDY_PROTOCOL.md: N participants x D days x 3 channels x {rest, exertion}.

Usage:
    python scripts/simulate_study_data.py --out study_data_sim --participants 12 --days 3
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from heartline_worker.audio_io import write_wav  # noqa: E402
from heartline_worker.synth import ReadingSpec, apply_channel, synth_reading  # noqa: E402

CHANNELS = ["landline", "cell", "smartphone_local"]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=Path("study_data_sim"))
    ap.add_argument("--participants", type=int, default=12)
    ap.add_argument("--days", type=int, default=3)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    rng = np.random.default_rng(args.seed)
    wav_dir = args.out / "wav"
    wav_dir.mkdir(parents=True, exist_ok=True)
    rows = []

    for i in range(1, args.participants + 1):
        code = f"P{i:02d}"
        base_syl = rng.normal(0.20, 0.018)
        base_pause = max(0.15, rng.normal(0.30, 0.06))
        base_phr = [6, 7] if rng.random() < 0.6 else [4, 5, 4]
        f0 = rng.choice([rng.normal(115, 12), rng.normal(200, 20)])
        responsiveness = rng.uniform(0.3, 1.2)  # how breathless 2 min of stairs makes this person
        for day in range(1, args.days + 1):
            day_syl = base_syl * rng.normal(1, 0.03)
            day_pause = base_pause * rng.normal(1, 0.10)
            for state in ("rest", "exertion"):
                for ch in CHANNELS:
                    syl = day_syl * rng.normal(1, 0.015)
                    phr = list(base_phr)
                    pauses = [day_pause * rng.normal(1, 0.08) for _ in range(len(phr) - 1)]
                    breath = None
                    if state == "exertion":
                        r = responsiveness * rng.uniform(0.8, 1.2)
                        syl *= 1 + 0.10 * r
                        phr = [3, 3, 4, 3] if r > 0.7 else ([4, 5, 4] if base_phr == [6, 7] else [3, 3, 4, 3])
                        pauses = [day_pause + 0.35 * r * rng.uniform(0.7, 1.3) for _ in range(len(phr) - 1)]
                        breath = float(rng.uniform(-28, -18))
                    spec = ReadingSpec(phrase_words=phr, pauses_s=pauses, syllable_s=syl, f0_start=f0 * 1.1,
                                       f0_end=f0 * 0.85, snr_db=float(rng.uniform(25, 38)), breath_db=breath,
                                       seed=int(rng.integers(1e9)))
                    s = synth_reading(spec)
                    y, sr = apply_channel(s.audio, s.sr, ch, seed=spec.seed)
                    name = f"{code}_d{day}_{ch}_{state}.wav"
                    write_wav(wav_dir / name, y, sr)
                    rows.append({"participant_code": code, "session_day": day, "channel": ch, "state": state,
                                 "wav_path": f"wav/{name}", "q1_breath": "", "notes": "", "source": "simulated"})

    with open(args.out / "sessions.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} SIMULATED sessions to {args.out}/sessions.csv")


if __name__ == "__main__":
    main()
