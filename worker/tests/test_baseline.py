"""Baseline math: Welford calibration, z-scores with floors, EWMA, per-line separation."""

import math

import numpy as np
import pytest

from heartline_worker.baseline import (
    BaselineStat,
    apply_update,
    ewma_update,
    is_calibrated,
    line_key_for,
    n_calls,
    std_floor,
    welford_update,
    zscore,
)
from heartline_worker.config import BASELINE


def test_welford_matches_numpy():
    xs = [3.1, 2.9, 3.4, 3.0, 2.7, 3.3]
    st = None
    for x in xs:
        st = welford_update(st, "speech_rate_wps", x)
    assert st.n == len(xs)
    assert st.mean == pytest.approx(np.mean(xs))
    assert st.std == pytest.approx(np.std(xs, ddof=1))


def test_zscore_uses_std_floor():
    st = BaselineStat("mean_pause_s", 0.40, 0.001, 5)  # suspiciously consistent calibration
    floor = std_floor("mean_pause_s", 0.40)
    assert floor == pytest.approx(max(BASELINE.abs_std_floor["mean_pause_s"], 0.04))
    assert zscore(st, 0.46) == pytest.approx(0.06 / floor)


def test_zscore_uses_real_std_when_larger():
    st = BaselineStat("speech_rate_wps", 3.0, 0.5, 5)
    assert zscore(st, 2.0) == pytest.approx(-2.0)


def test_relative_floor_scales_with_mean():
    assert std_floor("mean_phrase_len_s", 5.0) == pytest.approx(0.5)


def test_ewma_update():
    st = BaselineStat("speech_rate_wps", 3.0, 0.2, 5)
    new = ewma_update(st, 2.0, 0.1)
    assert new.mean == pytest.approx(2.9)
    assert new.std == pytest.approx(math.sqrt(0.9 * (0.04 + 0.1 * 1.0)))
    assert new.n == 6


def _feats(rate=3.0, pause=0.35):
    return {"speech_rate_wps": rate, "articulation_rate": 4.5, "mean_pause_s": pause, "pause_count": 1,
            "pause_ratio": 0.08, "longest_pause_s": pause, "mean_phrase_len_s": 1.9, "voiced_ratio": 0.6}


def test_calibration_then_green_only_updates():
    bl = {}
    for i in range(BASELINE.calibration_calls):
        assert not is_calibrated(bl)
        bl, changed = apply_update(bl, _feats(rate=3.0 + 0.05 * i), "calibrating")
        assert changed
    assert is_calibrated(bl)
    assert n_calls(bl) == 5
    frozen, changed = apply_update(bl, _feats(rate=1.0), "red")
    assert not changed and frozen is bl
    frozen, changed = apply_update(bl, _feats(rate=1.0), "yellow")
    assert not changed
    updated, changed = apply_update(bl, _feats(rate=3.5), "green")
    assert changed and updated["speech_rate_wps"].mean > bl["speech_rate_wps"].mean


def test_calibration_skips_keypad_flagged_calls():
    bl, changed = apply_update({}, _feats(), "red")
    assert not changed and bl == {}


def test_line_keys_are_separate_baselines():
    """A patient's landline and cell baselines never mix."""
    store = {}
    for _ in range(5):
        store["L"], _ = apply_update(store.get("L", {}), _feats(rate=2.5, pause=0.5), "calibrating")
        store["C"], _ = apply_update(store.get("C", {}), _feats(rate=3.2, pause=0.3), "calibrating")
    assert store["L"]["speech_rate_wps"].mean == pytest.approx(2.5)
    assert store["C"]["speech_rate_wps"].mean == pytest.approx(3.2)
    # a normal landline call is normal against the landline baseline...
    assert abs(zscore(store["L"]["speech_rate_wps"], 2.5)) < 1
    # ...but would look like a big change against the cell baseline
    assert zscore(store["C"]["speech_rate_wps"], 2.5) < -2


@pytest.mark.parametrize("raw,expected", [
    ("+1 (410) 555-1234", "+14105551234"),
    ("410-555-1234", "+14105551234"),
    ("+442071234567", "+442071234567"),
    ("upload:smartphone_local", "upload:smartphone_local"),
    (None, "unknown"),
])
def test_line_key_normalization(raw, expected):
    assert line_key_for(raw) == expected


def test_line_key_with_type():
    assert line_key_for("+14105551234", "landline") == "+14105551234|landline"
