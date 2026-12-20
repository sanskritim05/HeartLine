"""Study statistics against published / hand-computed values."""

import numpy as np
import pytest

from heartline_worker.study_stats import bland_altman, icc, icc_ci, icc_label, paired_effect

# Shrout & Fleiss (1979), Table 2: 6 targets rated by 4 judges.
SF = np.array([[9, 2, 5, 8], [6, 1, 3, 2], [8, 4, 6, 8], [7, 1, 2, 6], [10, 5, 6, 9], [6, 2, 4, 7]])


def test_icc_matches_shrout_fleiss():
    assert icc(SF, "A1") == pytest.approx(0.29, abs=0.005)
    assert icc(SF, "C1") == pytest.approx(0.71, abs=0.005)


def test_icc_perfect_agreement():
    y = np.array([[1, 1, 1], [2, 2, 2], [3, 3, 3], [5, 5, 5]], float)
    assert icc(y, "A1") == pytest.approx(1.0)


def test_constant_offset_hurts_agreement_not_consistency():
    base = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
    y = np.column_stack([base, base + 2.0])
    assert icc(y, "C1") == pytest.approx(1.0)
    assert icc(y, "A1") < 0.7


def test_icc_ci_contains_point():
    r = icc_ci(SF, "C1", n_boot=500)
    assert r.lo <= r.icc <= r.hi and r.n == 6 and r.k == 4


def test_bland_altman():
    ba = bland_altman([2.0, 3.0, 4.0, 5.0], [1.0, 2.5, 3.0, 4.5])
    d = np.array([1.0, 0.5, 1.0, 0.5])
    assert ba.bias == pytest.approx(0.75)
    assert ba.loa_high - ba.bias == pytest.approx(1.96 * d.std(ddof=1))


def test_paired_effect():
    rest = np.array([3.0, 3.2, 2.9, 3.1, 3.0, 2.8])
    ex = rest - np.array([0.5, 0.6, 0.4, 0.7, 0.5, 0.6])
    e = paired_effect(rest, ex)
    d = ex - rest
    assert e.mean_diff == pytest.approx(d.mean())
    assert e.d_z == pytest.approx(d.mean() / d.std(ddof=1))
    assert e.wilcoxon_p < 0.05


def test_icc_label():
    assert icc_label(0.95) == "excellent" and icc_label(0.8) == "good"
    assert icc_label(0.6) == "moderate" and icc_label(0.2) == "poor"
