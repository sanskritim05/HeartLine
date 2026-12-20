"""Speech TIMING feature extraction for the fixed reading task.

Only timing features are used. Jitter and shimmer are deliberately excluded:
telephone codecs (G.711, AMR) distort cycle-level perturbation measures.

Definitions (all on phone-band audio, after VAD):
  speaking region   first voiced onset -> last voiced offset
  pause             a gap > 150 ms between voiced runs inside the speaking region
  phrase            a voiced run between pauses (~ one breath group)
  speech_rate_wps   READING_WORD_COUNT / speaking duration
  articulation_rate READING_SYLLABLE_COUNT / total voiced time (pauses excluded)
  pause_ratio       total pause time / speaking duration
  voiced_ratio      total voiced time / total file duration
  snr_estimate      10*log10(mean speech-frame power / mean non-speech-frame power)
"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from . import vad as vad_mod
from .audio_io import load_prepared, prepare
from .config import AUDIO, QUALITY, READING_SYLLABLE_COUNT, READING_WORD_COUNT, AudioConfig, QualityConfig

log = logging.getLogger(__name__)


@dataclass
class SpeechFeatures:
    """Timing features for one recording plus quality-gate outcome."""

    speech_rate_wps: float
    articulation_rate: float
    mean_pause_s: float
    pause_count: int
    pause_ratio: float
    longest_pause_s: float
    mean_phrase_len_s: float
    voiced_ratio: float
    total_duration_s: float
    snr_estimate: float
    speaking_duration_s: float
    voiced_duration_s: float
    vad_method: str
    quality_ok: bool
    quality_reason: str | None

    def to_dict(self) -> dict:
        return asdict(self)

    def db_row(self) -> dict:
        """Columns stored in speech_features."""
        d = self.to_dict()
        d.pop("speaking_duration_s")
        d.pop("voiced_duration_s")
        return d


def _snr_db(res: vad_mod.VadResult) -> float:
    e = res.frame_energy_db
    if e.size == 0:
        return 0.0
    power = 10.0 ** (e / 10.0)
    voiced = res.frame_voiced
    if voiced.sum() == 0:
        return 0.0
    noise = power[~voiced]
    if noise.size < max(5, 0.05 * e.size):
        noise = np.sort(power)[: max(1, int(0.10 * e.size))]
    return float(10.0 * np.log10(power[voiced].mean() / max(noise.mean(), 1e-12)))


def quality_check(f: dict, cfg: QualityConfig = QUALITY) -> str | None:
    """Return a reason string if the recording is unusable, else None."""
    if f["voiced_duration_s"] < cfg.min_voiced_s:
        return "no_speech"
    if f["speaking_duration_s"] < cfg.min_speaking_s:
        return "too_short"
    if f["snr_estimate"] < cfg.min_snr_db:
        return "low_snr"
    if not (cfg.min_speech_rate_wps <= f["speech_rate_wps"] <= cfg.max_speech_rate_wps):
        return "implausible_rate"
    return None


def features_from_segments(
    segments: list[tuple[float, float]],
    total_duration_s: float,
    snr_db: float,
    vad_method: str,
    word_count: int = READING_WORD_COUNT,
    syllable_count: int = READING_SYLLABLE_COUNT,
    qcfg: QualityConfig = QUALITY,
) -> SpeechFeatures:
    """Compute timing features from voiced segments (seconds)."""
    if segments:
        onset, offset = segments[0][0], segments[-1][1]
        speaking = max(offset - onset, 1e-6)
        phrases = [e - s for s, e in segments]
        pauses = [s2 - e1 for (_, e1), (s2, _) in zip(segments[:-1], segments[1:])]
    else:
        speaking, phrases, pauses = 0.0, [], []
    voiced = float(sum(phrases))

    f = {
        "speech_rate_wps": word_count / speaking if speaking > 0 else 0.0,
        "articulation_rate": syllable_count / voiced if voiced > 0 else 0.0,
        "mean_pause_s": float(np.mean(pauses)) if pauses else 0.0,
        "pause_count": len(pauses),
        "pause_ratio": float(sum(pauses) / speaking) if speaking > 0 else 0.0,
        "longest_pause_s": float(max(pauses)) if pauses else 0.0,
        "mean_phrase_len_s": float(np.mean(phrases)) if phrases else 0.0,
        "voiced_ratio": voiced / total_duration_s if total_duration_s > 0 else 0.0,
        "total_duration_s": float(total_duration_s),
        "snr_estimate": float(snr_db),
        "speaking_duration_s": float(speaking),
        "voiced_duration_s": voiced,
    }
    reason = quality_check(f, qcfg)
    return SpeechFeatures(**f, vad_method=vad_method, quality_ok=reason is None, quality_reason=reason)


def extract_from_array(
    x: np.ndarray,
    sr: int,
    vad_method: str = "auto",
    already_prepared: bool = False,
    cfg: AudioConfig = AUDIO,
) -> SpeechFeatures:
    """Prepare audio (unless already prepared), run VAD and compute features."""
    y = x if already_prepared else prepare(x, sr, cfg)
    sr_p = cfg.target_sr
    res = vad_mod.detect(y, sr_p, method=vad_method, cfg=cfg)
    feats = features_from_segments(res.segments, len(y) / sr_p, _snr_db(res), res.method)
    log.debug("features: %s", feats)
    return feats


def extract_from_file(path: str | Path, vad_method: str = "auto", cfg: AudioConfig = AUDIO) -> SpeechFeatures:
    """Full feature pipeline for an audio file."""
    y = load_prepared(path, cfg)
    return extract_from_array(y, cfg.target_sr, vad_method=vad_method, already_prepared=True, cfg=cfg)


def get_segments(path_or_array, sr: int | None = None, vad_method: str = "auto") -> vad_mod.VadResult:
    """Helper for visualization/debugging: return the VAD result for a file or array."""
    if isinstance(path_or_array, (str, Path)):
        y = load_prepared(path_or_array)
    else:
        assert sr is not None
        y = prepare(path_or_array, sr)
    return vad_mod.detect(y, AUDIO.target_sr, method=vad_method)
