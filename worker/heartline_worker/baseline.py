"""Per-patient, per-phone-line baselines and z-scores.

A patient's voice sounds different on a landline, a cell phone and a
smartphone recording, so each (patient, line_key) pair has its own baseline.

Lifecycle of one line's baseline:
  1. Calibration: the first BASELINE.calibration_calls usable calls (that were not
     flagged yellow/red by the keypad) are accumulated with Welford's algorithm
     (exact running mean and sample std).
  2. Monitoring: z = (x - mean) / max(std, floor). The floor stops a lucky,
     very consistent calibration week from turning normal wobble into alarms.
  3. Updating: on GREEN days only, mean and variance are updated with an
     exponentially weighted moving average, so the baseline follows slow drift
     but never "learns" a deterioration.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from .config import BASELINE, BASELINE_FEATURES, BaselineConfig


@dataclass(frozen=True)
class BaselineStat:
    """Baseline for one feature on one line."""

    feature: str
    mean: float
    std: float
    n: int


Baseline = dict[str, BaselineStat]


def line_key_for(number: str | None, line_type: str | None = None) -> str:
    """Normalize a phone number (or upload label) into a line key.

    "+1 (410) 555-1234" -> "+14105551234"; with a line type -> "+14105551234|landline".
    Upload labels pass through, e.g. "upload:smartphone_local".
    """
    if not number:
        return "unknown"
    if number.startswith("upload:"):
        return number
    digits = "".join(ch for ch in number if ch.isdigit())
    if len(digits) == 10:  # assume North American number without country code
        digits = "1" + digits
    key = "+" + digits if digits else number.strip()
    return f"{key}|{line_type}" if line_type else key


def n_calls(baseline: Baseline) -> int:
    """Number of usable calls absorbed into this line's baseline."""
    return min((s.n for s in baseline.values()), default=0)


def is_calibrated(baseline: Baseline, cfg: BaselineConfig = BASELINE) -> bool:
    return n_calls(baseline) >= cfg.calibration_calls


def std_floor(feature: str, mean: float, cfg: BaselineConfig = BASELINE) -> float:
    """Minimum std used for z-scores: max(absolute floor, relative floor * |mean|)."""
    return max(cfg.abs_std_floor.get(feature, cfg.default_abs_floor), cfg.rel_std_floor * abs(mean))


def zscore(stat: BaselineStat, x: float, cfg: BaselineConfig = BASELINE) -> float:
    """z-score of x against a baseline stat, using the std floor."""
    return (x - stat.mean) / max(stat.std, std_floor(stat.feature, stat.mean, cfg))


def welford_update(stat: BaselineStat | None, feature: str, x: float) -> BaselineStat:
    """Exact running mean / sample std update (used during calibration)."""
    if stat is None or stat.n == 0:
        return BaselineStat(feature, float(x), 0.0, 1)
    n = stat.n + 1
    m2 = (stat.std**2) * (stat.n - 1) if stat.n > 1 else 0.0
    delta = x - stat.mean
    mean = stat.mean + delta / n
    m2 += delta * (x - mean)
    return BaselineStat(feature, mean, math.sqrt(m2 / (n - 1)), n)


def ewma_update(stat: BaselineStat, x: float, alpha: float) -> BaselineStat:
    """Exponentially weighted mean/variance update (green days after calibration)."""
    delta = x - stat.mean
    mean = stat.mean + alpha * delta
    var = (1 - alpha) * (stat.std**2 + alpha * delta**2)
    return replace(stat, mean=mean, std=math.sqrt(var), n=stat.n + 1)


def apply_update(
    baseline: Baseline,
    features: dict[str, float],
    level: str,
    cfg: BaselineConfig = BASELINE,
) -> tuple[Baseline, bool]:
    """Return (new_baseline, changed) after a usable call with the given risk level.

    During calibration a call is absorbed when its level is 'calibrating'
    (i.e. the keypad did not raise yellow/red). After calibration only
    'green' calls update the baseline.
    """
    calibrated = is_calibrated(baseline, cfg)
    if not calibrated and level != "calibrating":
        return baseline, False
    if calibrated and level != "green":
        return baseline, False
    new: Baseline = dict(baseline)
    for f in BASELINE_FEATURES:
        if f not in features or features[f] is None:
            continue
        x = float(features[f])
        cur = baseline.get(f)
        new[f] = welford_update(cur, f, x) if not calibrated or cur is None else ewma_update(cur, x, cfg.ewma_alpha)
    return new, True
