"""Synthetic 'reading task' audio with known timing ground truth.

Used for unit tests, demo seeding and the simulated study dry run. This is NOT
real speech: it is a harmonic source with formant-like spectral shaping,
syllable-rate amplitude envelopes and exactly placed pauses. It exercises the
VAD and timing features with known answers.

Also provides simple telephone-channel simulations (G.711 mu-law landline,
lossy cellular) so channel effects can be studied offline.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy import signal

# Syllables per word for READING_SENTENCE (13 words, 17 syllables).
SENTENCE_SYLLABLES: tuple[int, ...] = (2, 1, 1, 1, 1, 1, 1, 1, 1, 2, 1, 1, 3)


@dataclass
class ReadingSpec:
    """Timing specification for one synthetic reading."""

    phrase_words: list[int] = field(default_factory=lambda: [6, 7])  # words per breath group
    pauses_s: list[float] = field(default_factory=lambda: [0.35])     # between phrases
    syllable_s: float = 0.19          # mean syllable duration (articulation tempo)
    word_gap_s: float = 0.04          # tiny gaps between words (well under 150 ms)
    lead_s: float = 0.7               # silence before speech
    tail_s: float = 0.9               # silence after speech
    f0_start: float = 135.0
    f0_end: float = 105.0
    snr_db: float = 35.0              # background noise relative to speech RMS
    breath_db: float | None = None    # inhalation noise in pauses, dB re speech RMS
    sr: int = 16000
    seed: int = 0

    def __post_init__(self) -> None:
        if sum(self.phrase_words) != len(SENTENCE_SYLLABLES):
            raise ValueError("phrase_words must sum to 13")
        if len(self.pauses_s) != len(self.phrase_words) - 1:
            raise ValueError("need one pause between each pair of phrases")


@dataclass
class SynthResult:
    audio: np.ndarray
    sr: int
    phrases: list[tuple[float, float]]  # ground-truth voiced runs (s)
    pauses: list[float]                 # ground-truth pause durations (s)

    @property
    def speaking_s(self) -> float:
        return self.phrases[-1][1] - self.phrases[0][0]


def _syllable_envelope(n: int) -> np.ndarray:
    """Raised-cosine attack/decay with a sustained middle."""
    env = np.ones(n)
    ramp = max(1, int(0.25 * n))
    r = 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, ramp))
    env[:ramp] = r
    env[-ramp:] = r[::-1]
    return env


def _formant_gain(freqs: np.ndarray, formants: list[tuple[float, float]]) -> np.ndarray:
    g = np.full_like(freqs, 0.05)
    for fc, bw in formants:
        g += 1.0 / (1.0 + ((freqs - fc) / (bw / 2)) ** 2)
    return g


def synth_reading(spec: ReadingSpec) -> SynthResult:
    """Generate a synthetic reading and its ground-truth timing."""
    rng = np.random.default_rng(spec.seed)
    sr = spec.sr

    # 1) Lay out syllables on a timeline.
    events: list[tuple[float, float]] = []   # syllable (start, end)
    phrases: list[tuple[float, float]] = []
    t = spec.lead_s
    word_idx = 0
    for p_i, n_words in enumerate(spec.phrase_words):
        p_start = t
        for w in range(n_words):
            n_syl = SENTENCE_SYLLABLES[word_idx]
            word_idx += 1
            for _ in range(n_syl):
                d = spec.syllable_s * rng.uniform(0.8, 1.2)
                events.append((t, t + d))
                t += d
            if w < n_words - 1:
                t += spec.word_gap_s * rng.uniform(0.5, 1.5)
        phrases.append((p_start, t))
        if p_i < len(spec.pauses_s):
            t += spec.pauses_s[p_i]
    total = t + spec.tail_s
    n_total = int(round(total * sr))

    # 2) Continuous f0 contour (declination + slow wobble) and phase.
    tt = np.arange(n_total) / sr
    f0 = np.interp(tt, [0, total], [spec.f0_start, spec.f0_end])
    f0 = f0 * (1 + 0.03 * np.sin(2 * np.pi * 3.0 * tt + rng.uniform(0, 6.28)))
    phase = 2 * np.pi * np.cumsum(f0) / sr

    # 3) Each syllable: harmonics shaped by a random vowel's formants.
    speech = np.zeros(n_total)
    n_harm = int(3800 // spec.f0_end)
    for s, e in events:
        i0, i1 = int(s * sr), min(int(e * sr), n_total)
        if i1 <= i0:
            continue
        formants = [(rng.uniform(300, 800), 120.0), (rng.uniform(900, 2300), 180.0), (2700.0, 300.0)]
        seg_phase = phase[i0:i1]
        seg_f0 = f0[i0:i1].mean()
        k = np.arange(1, n_harm + 1)
        gains = _formant_gain(k * seg_f0, formants) / np.sqrt(k)
        gains[k * seg_f0 > 3900] = 0
        wave = np.sin(np.outer(seg_phase, k)) @ gains
        speech[i0:i1] += wave * _syllable_envelope(i1 - i0) * rng.uniform(0.8, 1.2)

    voiced_mask = np.zeros(n_total, bool)
    for s, e in phrases:
        voiced_mask[int(s * sr) : int(e * sr)] = True
    speech_rms = np.sqrt(np.mean(speech[voiced_mask] ** 2))
    speech *= 0.1 / speech_rms  # speech RMS = 0.1 (-20 dBFS)

    # 4) Optional inhalation noise inside pauses.
    if spec.breath_db is not None:
        b_sos = signal.butter(2, [400, 2500], btype="bandpass", fs=sr, output="sos")
        for (_, e1), (s2, _) in zip(phrases[:-1], phrases[1:]):
            gap = s2 - e1
            bs, be = e1 + 0.2 * gap, s2 - 0.2 * gap
            i0, i1 = int(bs * sr), int(be * sr)
            if i1 - i0 < 10:
                continue
            nb = signal.sosfilt(b_sos, rng.standard_normal(i1 - i0))
            nb *= _syllable_envelope(i1 - i0)
            nb *= 0.1 * 10 ** (spec.breath_db / 20) / (np.sqrt(np.mean(nb**2)) + 1e-12)
            speech[i0:i1] += nb

    # 5) Background noise at the requested SNR (relative to speech RMS).
    noise = rng.standard_normal(n_total)
    noise *= 0.1 * 10 ** (-spec.snr_db / 20)
    audio = (speech + noise).astype(np.float32)

    pauses = [s2 - e1 for (_, e1), (s2, _) in zip(phrases[:-1], phrases[1:])]
    return SynthResult(audio, sr, phrases, pauses)


def tone_with_gaps(
    bursts_s: list[float], gaps_s: list[float], sr: int = 8000, freq: float = 1000.0,
    lead_s: float = 0.5, tail_s: float = 0.5, snr_db: float = 40.0, seed: int = 0,
) -> tuple[np.ndarray, list[tuple[float, float]]]:
    """Pure tones separated by silences of known length (for exact pause tests)."""
    rng = np.random.default_rng(seed)
    parts = [np.zeros(int(lead_s * sr))]
    truth: list[tuple[float, float]] = []
    t = lead_s
    for i, b in enumerate(bursts_s):
        n = int(round(b * sr))
        tt = np.arange(n) / sr
        parts.append(0.3 * np.sin(2 * np.pi * freq * tt) * _syllable_envelope(n) ** 0.1)
        truth.append((t, t + b))
        t += b
        if i < len(gaps_s):
            parts.append(np.zeros(int(round(gaps_s[i] * sr))))
            t += gaps_s[i]
    parts.append(np.zeros(int(tail_s * sr)))
    x = np.concatenate(parts)
    x = x + rng.standard_normal(len(x)) * 0.3 / np.sqrt(2) * 10 ** (-snr_db / 20)
    return x.astype(np.float32), truth


# ---------------------------------------------------------------------------
# Telephone channel simulation
# ---------------------------------------------------------------------------

def mulaw_roundtrip(x: np.ndarray, mu: float = 255.0) -> np.ndarray:
    """G.711-style mu-law companding with 8-bit quantization."""
    x = np.clip(x, -1, 1)
    y = np.sign(x) * np.log1p(mu * np.abs(x)) / np.log1p(mu)
    q = np.round(y * 127) / 127
    return (np.sign(q) * ((1 + mu) ** np.abs(q) - 1) / mu).astype(np.float32)


def apply_channel(x: np.ndarray, sr: int, channel: str, seed: int = 0) -> tuple[np.ndarray, int]:
    """Simulate a recording channel. Returns (audio, sample_rate).

    landline          8 kHz, 300-3400 Hz, G.711 mu-law, mild line noise
    cell              8 kHz, narrowband, mu-law, 2% frame loss with crude concealment, AGC, more noise
    smartphone_local  16 kHz wideband, light room noise (local recording, no codec)
    """
    rng = np.random.default_rng(seed)
    if channel == "smartphone_local":
        y = signal.resample_poly(x, 16000, sr) if sr != 16000 else x.copy()
        y = y + rng.standard_normal(len(y)) * 0.002
        return y.astype(np.float32), 16000

    y = signal.resample_poly(x, 8000, sr) if sr != 8000 else x.copy()
    sos = signal.butter(6, [300, 3400], btype="bandpass", fs=8000, output="sos")
    y = signal.sosfilt(sos, y)
    if channel == "landline":
        y = 0.8 * y + rng.standard_normal(len(y)) * 0.003
        return mulaw_roundtrip(y), 8000
    if channel == "cell":
        y = y + rng.standard_normal(len(y)) * 0.005
        # crude AGC: compress dynamics
        y = np.tanh(2.5 * y) / 2.5
        frame = 160  # 20 ms
        for i in range(1, len(y) // frame):
            if rng.random() < 0.02:  # lost frame -> attenuated repeat of previous frame
                y[i * frame : (i + 1) * frame] = 0.5 * y[(i - 1) * frame : i * frame]
        return mulaw_roundtrip(y), 8000
    raise ValueError(f"unknown channel {channel!r}")
