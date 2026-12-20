"""Statistics for the volunteer validation study.

ICC definitions follow Shrout & Fleiss (1979) / McGraw & Wong (1996):
  ICC(2,1)  two-way random effects, absolute agreement, single measurement  ("ICC(A,1)")
  ICC(3,1)  two-way mixed effects, consistency, single measurement          ("ICC(C,1)")
Interpretation (Koo & Li 2016): <0.5 poor, 0.5-0.75 moderate, 0.75-0.9 good, >0.9 excellent.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import stats


@dataclass
class IccResult:
    icc: float
    lo: float
    hi: float
    n: int
    k: int


def _anova_ms(y: np.ndarray) -> tuple[float, float, float]:
    """Mean squares (rows=subjects, cols=raters/sessions) for a complete matrix."""
    n, k = y.shape
    grand = y.mean()
    ss_r = k * ((y.mean(axis=1) - grand) ** 2).sum()
    ss_c = n * ((y.mean(axis=0) - grand) ** 2).sum()
    ss_t = ((y - grand) ** 2).sum()
    ss_e = ss_t - ss_r - ss_c
    return ss_r / (n - 1), ss_c / (k - 1), ss_e / ((n - 1) * (k - 1))


def icc(y: np.ndarray, kind: str = "A1") -> float:
    """ICC for an n x k complete matrix. kind: 'A1' = ICC(2,1), 'C1' = ICC(3,1)."""
    y = np.asarray(y, dtype=float)
    n, k = y.shape
    if n < 2 or k < 2:
        return float("nan")
    msr, msc, mse = _anova_ms(y)
    if kind == "A1":
        den = msr + (k - 1) * mse + k * (msc - mse) / n
    elif kind == "C1":
        den = msr + (k - 1) * mse
    else:
        raise ValueError(kind)
    return float((msr - mse) / den) if den > 0 else float("nan")


def icc_ci(y: np.ndarray, kind: str = "A1", n_boot: int = 2000, seed: int = 0) -> IccResult:
    """ICC with a percentile bootstrap 95% CI (resampling subjects)."""
    y = np.asarray(y, dtype=float)
    n, k = y.shape
    point = icc(y, kind)
    if n < 3:
        return IccResult(point, float("nan"), float("nan"), n, k)
    rng = np.random.default_rng(seed)
    boots = []
    for _ in range(n_boot):
        v = icc(y[rng.integers(0, n, n)], kind)
        if np.isfinite(v):
            boots.append(v)
    lo, hi = (np.percentile(boots, [2.5, 97.5]) if boots else (np.nan, np.nan))
    return IccResult(point, float(lo), float(hi), n, k)


@dataclass
class BlandAltman:
    bias: float
    loa_low: float
    loa_high: float
    n: int


def bland_altman(a: np.ndarray, b: np.ndarray) -> BlandAltman:
    """Bias (a - b) and 95% limits of agreement."""
    d = np.asarray(a, float) - np.asarray(b, float)
    sd = d.std(ddof=1) if len(d) > 1 else float("nan")
    return BlandAltman(float(d.mean()), float(d.mean() - 1.96 * sd), float(d.mean() + 1.96 * sd), len(d))


@dataclass
class PairedEffect:
    n: int
    mean_a: float
    mean_b: float
    mean_diff: float
    d_z: float           # paired Cohen's d = mean(diff) / sd(diff)
    wilcoxon_p: float


def paired_effect(a: np.ndarray, b: np.ndarray) -> PairedEffect:
    """Effect of b relative to a (diff = b - a): paired Cohen's d_z and Wilcoxon signed-rank p."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    d = b - a
    sd = d.std(ddof=1) if len(d) > 1 else float("nan")
    dz = float(d.mean() / sd) if sd and np.isfinite(sd) and sd > 0 else float("nan")
    try:
        p = float(stats.wilcoxon(d).pvalue) if len(d) >= 5 and np.any(d != 0) else float("nan")
    except ValueError:
        p = float("nan")
    return PairedEffect(len(d), float(a.mean()), float(b.mean()), float(d.mean()), dz, p)


def icc_label(v: float) -> str:
    if not np.isfinite(v):
        return "n/a"
    return "excellent" if v > 0.9 else "good" if v >= 0.75 else "moderate" if v >= 0.5 else "poor"
