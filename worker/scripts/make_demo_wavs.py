#!/usr/bin/env python
"""Generate synthetic demo recordings for the dashboard's Demo Upload tab and offline tests.

Writes (default ./demo_audio):
  normal_1..5.wav   calm reading, slight day-to-day variation (use as a baseline)
  breathless.wav    slower, shorter phrases, longer pauses, audible breaths
  low_snr.wav       very noisy line (should be marked unusable)

These are SYNTHETIC signals with known timing, not real speech.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from heartline_worker.audio_io import write_wav  # noqa: E402
from heartline_worker.synth import ReadingSpec, apply_channel, synth_reading  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=Path("demo_audio"))
    ap.add_argument("--channel", default="landline", choices=["landline", "cell", "smartphone_local"])
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    specs = {f"normal_{i}": ReadingSpec(phrase_words=[6, 7], pauses_s=[0.30 + 0.03 * (i % 3)],
                                        syllable_s=0.20 + 0.005 * (i % 2), seed=100 + i) for i in range(1, 6)}
    specs["breathless"] = ReadingSpec(phrase_words=[3, 3, 4, 3], pauses_s=[0.75, 0.9, 0.8],
                                      syllable_s=0.235, breath_db=-22, seed=200)
    specs["low_snr"] = ReadingSpec(snr_db=4, seed=300)
    for name, spec in specs.items():
        s = synth_reading(spec)
        y, sr = apply_channel(s.audio, s.sr, args.channel, seed=spec.seed)
        path = args.out / f"{name}.wav"
        write_wav(path, y, sr)
        print(f"wrote {path} ({len(y) / sr:.1f}s @ {sr} Hz, {args.channel})")


if __name__ == "__main__":
    main()
