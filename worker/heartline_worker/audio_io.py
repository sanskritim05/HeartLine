"""Audio loading and phone-band preparation.

Every input (8 kHz Twilio WAV, 16/44.1/48 kHz smartphone recording) is brought
to the same representation: mono, 8 kHz, band-passed 300-3400 Hz. This makes
wideband uploads comparable with telephone audio.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import tempfile
from math import gcd
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import signal

from .config import AUDIO, AudioConfig

log = logging.getLogger(__name__)


def load_audio(path: str | Path) -> tuple[np.ndarray, int]:
    """Load an audio file as float32 mono in [-1, 1].

    WAV/FLAC/OGG are read with soundfile; other formats (m4a, mp3, amr) are
    converted with ffmpeg if it is installed.
    """
    path = Path(path)
    try:
        data, sr = sf.read(str(path), dtype="float32", always_2d=True)
    except (RuntimeError, sf.LibsndfileError):
        data, sr = _load_with_ffmpeg(path)
    mono = data.mean(axis=1) if data.ndim == 2 else data
    return mono.astype(np.float32), int(sr)


def _load_with_ffmpeg(path: Path) -> tuple[np.ndarray, int]:
    if shutil.which("ffmpeg") is None:
        raise RuntimeError(f"Cannot decode {path.name}: install ffmpeg or provide a WAV file")
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "decoded.wav"
        subprocess.run(
            ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(path), "-ac", "1", str(out)],
            check=True,
        )
        data, sr = sf.read(str(out), dtype="float32", always_2d=True)
    return data, int(sr)


def resample(x: np.ndarray, sr_in: int, sr_out: int) -> np.ndarray:
    """Polyphase resampling (anti-aliased)."""
    if sr_in == sr_out:
        return x
    g = gcd(sr_in, sr_out)
    return signal.resample_poly(x, sr_out // g, sr_in // g).astype(np.float32)


def bandpass(x: np.ndarray, sr: int, low_hz: float, high_hz: float, order: int = 4) -> np.ndarray:
    """Zero-phase Butterworth band-pass."""
    high = min(high_hz, 0.95 * sr / 2)
    sos = signal.butter(order, [low_hz, high], btype="bandpass", fs=sr, output="sos")
    if len(x) < 64:
        return x.astype(np.float32)
    return signal.sosfiltfilt(sos, x).astype(np.float32)


def prepare(x: np.ndarray, sr: int, cfg: AudioConfig = AUDIO) -> np.ndarray:
    """Mono float -> 8 kHz, DC removed, 300-3400 Hz band-passed."""
    x = np.asarray(x, dtype=np.float32)
    if x.ndim == 2:
        x = x.mean(axis=1)
    x = resample(x, sr, cfg.target_sr)
    x = x - float(np.mean(x)) if len(x) else x
    return bandpass(x, cfg.target_sr, cfg.band_low_hz, cfg.band_high_hz)


def load_prepared(path: str | Path, cfg: AudioConfig = AUDIO) -> np.ndarray:
    """Load a file and return phone-band audio at cfg.target_sr."""
    x, sr = load_audio(path)
    log.debug("loaded %s: %d samples @ %d Hz", path, len(x), sr)
    return prepare(x, sr, cfg)


def write_wav(path: str | Path, x: np.ndarray, sr: int) -> None:
    """Write 16-bit PCM WAV, clipping to [-1, 1]."""
    sf.write(str(path), np.clip(x, -1.0, 1.0), sr, subtype="PCM_16")
