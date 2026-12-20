#!/usr/bin/env python
"""Run the HeartLine feature pipeline on a local audio file (no Twilio, no database).

Examples:
    python scripts/analyze_wav.py demo_audio/normal.wav
    python scripts/analyze_wav.py my_reading.m4a --vad energy --plot out.png
    python scripts/analyze_wav.py demo_audio/breathless.wav --baseline demo_audio/normal*.wav --keypad 1,2,2

With --baseline, the given files are treated as calibration calls on the same
line and the target file is scored against them (voice persistence is assumed
satisfied, i.e. the "sustained change" case).
"""

from __future__ import annotations

import argparse
import glob
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from heartline_worker import audio_features as af  # noqa: E402
from heartline_worker.audio_io import load_prepared  # noqa: E402
from heartline_worker.baseline import apply_update  # noqa: E402
from heartline_worker.config import AUDIO, BASELINE, QUESTION_KEYS, SCORED_VOICE_FEATURES  # noqa: E402
from heartline_worker.keypad import parse_digit  # noqa: E402
from heartline_worker.risk import assess  # noqa: E402
from heartline_worker.vad import detect  # noqa: E402

DISCLAIMER = "Research prototype. Not a medical device. Not clinically validated."


def plot(path: Path, out: Path, vad_method: str) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    y = load_prepared(path)
    res = detect(y, AUDIO.target_sr, vad_method)
    t = np.arange(len(y)) / AUDIO.target_sr
    fig, ax = plt.subplots(figsize=(8, 2.4))
    ax.plot(t, y, color="0.4", lw=0.4)
    for s, e in res.segments:
        ax.axvspan(s, e, color="0.85", zorder=0)
    ax.set_xlabel("time (s)")
    ax.set_yticks([])
    ax.set_title(f"{path.name}: voiced runs (shaded), VAD={res.method}", fontsize=9)
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    print(f"plot written to {out}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", type=Path)
    ap.add_argument("--vad", default="auto", choices=["auto", "webrtc", "energy"])
    ap.add_argument("--plot", type=Path, help="write waveform + VAD PNG")
    ap.add_argument("--json", action="store_true", help="print features as JSON")
    ap.add_argument("--baseline", nargs="*", default=[], help="calibration recordings (globs ok)")
    ap.add_argument("--keypad", default="2,2,2", help="digits for Q1,Q2,Q3 (default 2,2,2 = no,no,no)")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.WARNING)

    feats = af.extract_from_file(args.file, vad_method=args.vad)
    if args.json:
        print(json.dumps(feats.to_dict(), indent=2))
    else:
        print(f"{DISCLAIMER}\n\n{args.file}")
        for k, v in feats.to_dict().items():
            print(f"  {k:20s} {v:.3f}" if isinstance(v, float) else f"  {k:20s} {v}")
        segs = detect(load_prepared(args.file), AUDIO.target_sr, args.vad).segments
        print("  voiced runs (s):    " + ", ".join(f"{s:.2f}-{e:.2f}" for s, e in segs))

    if args.plot:
        plot(args.file, args.plot, args.vad)

    if args.baseline:
        files = sorted({f for pat in args.baseline for f in glob.glob(pat)})
        bl: dict = {}
        for f in files:
            bf = af.extract_from_file(f, vad_method=args.vad)
            if bf.quality_ok:
                bl, _ = apply_update(bl, bf.to_dict(), "calibrating")
        n = min((s.n for s in bl.values()), default=0)
        if n < BASELINE.calibration_calls:
            print(f"\nnote: only {n} usable baseline files; scoring anyway (calibration minimum relaxed)")
            bl_cal = {k: type(v)(v.feature, v.mean, v.std, max(v.n, BASELINE.calibration_calls)) for k, v in bl.items()}
        else:
            bl_cal = bl
        digits = (args.keypad.split(",") + ["", "", ""])[:3]
        responses = {q: parse_digit(d) for q, d in zip(QUESTION_KEYS, digits)}
        sustained = [list(SCORED_VOICE_FEATURES)]  # assume yesterday showed the same change
        a = assess(responses, feats.to_dict(), feats.quality_ok, bl_cal, sustained, feats.quality_reason)
        print(f"\nRisk vs {len(files)} baseline file(s): level={a.level.upper()} score={a.score}")
        for name, d in a.feature_details.items():
            print(f"  {name:18s} value={d.value:.3f} baseline={d.mean:.3f}±{d.std:.3f} z={d.z:+.2f}"
                  f"{'  <- deviated' if d.deviated else ''}")
        for r in a.reasons:
            print(f"  [{r.points:+.1f}] {r.text}")


if __name__ == "__main__":
    main()
