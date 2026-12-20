"""Voice activity detection on phone-band audio.

Decisions are made on a 10 ms grid:
  * energy VAD: frame RMS (dB) above an adaptive threshold relative to the noise floor;
  * webrtc VAD (if installed): webrtcvad speech decision on 30 ms frames, AND-ed with a
    light energy gate so breath noise and hiss inside pauses are not counted as speech.

Frames far below the recording's own speech level are rejected (breath noise).
Contiguous candidate runs with no pitch periodicity are dropped (loud breaths).
Voiced runs separated by gaps <= min_pause_s are merged (stop consonants and
word boundaries are not pauses); remaining voiced runs shorter than
min_voiced_run_s are dropped as clicks.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np

from .config import AUDIO, AudioConfig

log = logging.getLogger(__name__)

try:
    import webrtcvad  # type: ignore

    HAVE_WEBRTC = True
except ImportError:  # pragma: no cover - depends on environment
    webrtcvad = None
    HAVE_WEBRTC = False

GRID_MS = 10
_EPS = 1e-10


@dataclass
class VadResult:
    """Voiced segments (seconds) plus frame-level info used for SNR."""

    segments: list[tuple[float, float]]
    frame_voiced: np.ndarray      # bool per 10 ms frame (after smoothing/merging)
    frame_energy_db: np.ndarray   # dB per 10 ms frame
    method: str
    grid_s: float = GRID_MS / 1000.0


def frame_energy_db(x: np.ndarray, sr: int, frame_ms: int = GRID_MS) -> np.ndarray:
    """RMS energy in dB for non-overlapping frames."""
    n = int(sr * frame_ms / 1000)
    n_frames = len(x) // n
    if n_frames == 0:
        return np.zeros(0)
    frames = x[: n_frames * n].reshape(n_frames, n).astype(np.float64)
    rms = np.sqrt(np.mean(frames**2, axis=1) + _EPS)
    return 20.0 * np.log10(rms + _EPS)


def _energy_threshold(e_db: np.ndarray, margin_db: float, range_frac: float) -> tuple[float, float]:
    floor = float(np.percentile(e_db, 10))
    top = float(np.percentile(e_db, 95))
    return floor, floor + max(margin_db, range_frac * (top - floor))


def _webrtc_decisions(x: np.ndarray, sr: int, cfg: AudioConfig, n_grid: int) -> np.ndarray:
    vad = webrtcvad.Vad(cfg.webrtc_aggressiveness)
    pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16)
    # Normalize level so quiet-but-clean recordings are not rejected by webrtc's GMM.
    peak = np.max(np.abs(pcm)) if len(pcm) else 0
    if 0 < peak < 16000:
        pcm = (pcm.astype(np.float64) * (16000 / peak)).astype(np.int16)
    n = int(sr * cfg.frame_ms / 1000)
    ratio = cfg.frame_ms // GRID_MS
    out = np.zeros(n_grid, dtype=bool)
    for i in range(len(pcm) // n):
        chunk = pcm[i * n : (i + 1) * n].tobytes()
        if vad.is_speech(chunk, sr):
            out[i * ratio : (i + 1) * ratio] = True
    return out


def periodicity(x: np.ndarray, sr: int, n_frames: int, win_ms: float = 32.0,
                min_f0: float = 62.5, max_f0: float = 400.0) -> np.ndarray:
    """Peak normalized autocorrelation in the pitch-lag range, per 10 ms frame."""
    hop = int(sr * GRID_MS / 1000)
    win = int(sr * win_ms / 1000)
    pad = np.concatenate([np.zeros(win // 2), x, np.zeros(win)])
    idx = np.arange(n_frames)[:, None] * hop + np.arange(win)[None, :]
    frames = pad[idx] * np.hanning(win)[None, :]
    nfft = 1 << int(np.ceil(np.log2(2 * win)))
    spec = np.fft.rfft(frames, nfft, axis=1)
    ac = np.fft.irfft(np.abs(spec) ** 2, nfft, axis=1)[:, :win]
    # correct for window overlap shrinking with lag
    w_ac = np.correlate(np.hanning(win), np.hanning(win), "full")[win - 1 :]
    ac = ac / np.maximum(w_ac[None, :] / w_ac[0], 1e-3)
    lo, hi = int(sr / max_f0), min(int(sr / min_f0), win - 1)
    r0 = ac[:, :1] + 1e-12
    return np.clip(ac[:, lo:hi].max(axis=1) / r0[:, 0], 0, 1.5)


def drop_aperiodic_runs(mask: np.ndarray, periodic: np.ndarray, min_frames: int) -> np.ndarray:
    """Remove contiguous candidate runs that contain fewer than min_frames periodic frames."""
    out = mask.copy()
    for s, e in runs(mask):
        if int(periodic[s:e].sum()) < min_frames:
            out[s:e] = False
    return out


def runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """Return [start, end) index pairs of True runs."""
    if mask.size == 0:
        return []
    padded = np.concatenate([[False], mask.astype(bool), [False]])
    diff = np.diff(padded.astype(np.int8))
    starts = np.flatnonzero(diff == 1)
    ends = np.flatnonzero(diff == -1)
    return list(zip(starts.tolist(), ends.tolist()))


def merge_and_clean(mask: np.ndarray, grid_s: float, min_gap_s: float, min_run_s: float) -> np.ndarray:
    """Fill gaps <= min_gap_s between voiced runs, then drop runs shorter than min_run_s."""
    out = mask.copy().astype(bool)
    r = runs(out)
    max_gap = int(round(min_gap_s / grid_s))
    for (_, e1), (s2, _) in zip(r[:-1], r[1:]):
        if s2 - e1 <= max_gap:
            out[e1:s2] = True
    min_run = int(round(min_run_s / grid_s))
    for s, e in runs(out):
        if e - s < min_run:
            out[s:e] = False
    return out


def detect(x: np.ndarray, sr: int, method: str = "auto", cfg: AudioConfig = AUDIO) -> VadResult:
    """Run VAD and return voiced segments in seconds.

    method: "auto" (webrtc if installed, else energy), "webrtc", or "energy".
    """
    if method == "auto":
        method = "webrtc" if HAVE_WEBRTC else "energy"
    if method == "webrtc" and not HAVE_WEBRTC:
        log.warning("webrtcvad not installed; falling back to energy VAD")
        method = "energy"

    e_db = frame_energy_db(x, sr)
    grid_s = GRID_MS / 1000.0
    if e_db.size == 0:
        return VadResult([], np.zeros(0, bool), e_db, method)

    floor, thr = _energy_threshold(e_db, cfg.energy_min_margin_db, cfg.energy_range_frac)
    if method == "energy":
        raw = e_db > thr
    else:
        gate = e_db > floor + cfg.webrtc_energy_gate_db
        raw = _webrtc_decisions(x, sr, cfg, len(e_db)) & gate
    if raw.any():
        speech_level = float(np.percentile(e_db[raw], 90))
        raw &= e_db > speech_level - cfg.rel_speech_floor_db
        periodic = periodicity(x, sr, len(e_db)) > cfg.periodicity_threshold
        raw = drop_aperiodic_runs(raw, periodic, cfg.min_periodic_frames)

    voiced = merge_and_clean(raw, grid_s, cfg.min_pause_s, cfg.min_voiced_run_s)
    segments = [(s * grid_s, e * grid_s) for s, e in runs(voiced)]
    return VadResult(segments, voiced, e_db, method)
