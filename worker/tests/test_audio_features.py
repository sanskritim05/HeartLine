"""Feature extraction on synthetic audio with known timing."""

import numpy as np
import pytest

from heartline_worker import audio_features as af
from heartline_worker import vad
from heartline_worker.audio_io import prepare
from heartline_worker.synth import ReadingSpec, apply_channel, synth_reading, tone_with_gaps

# 40 ms timing tolerance: 10 ms VAD grid plus the synthetic syllable ramps, whose
# near-silent edges count as "speech" in the ground truth but fall below any VAD threshold.
# The bias is constant, so it cancels out against a per-line baseline.
TOL_S = 0.04


def test_tone_pauses_exact_energy_vad():
    x, truth = tone_with_gaps([1.0, 0.8, 1.2], [0.4, 0.8], sr=8000)
    f = af.extract_from_array(x, 8000, vad_method="energy")
    assert f.pause_count == 2
    assert f.mean_pause_s == pytest.approx(0.6, abs=TOL_S)
    assert f.longest_pause_s == pytest.approx(0.8, abs=TOL_S)
    assert f.mean_phrase_len_s == pytest.approx(1.0, abs=TOL_S)
    speaking = truth[-1][1] - truth[0][0]
    assert f.speech_rate_wps == pytest.approx(13 / speaking, rel=0.02)
    assert f.pause_ratio == pytest.approx(1.2 / speaking, abs=0.02)
    assert f.quality_ok


def test_gaps_shorter_than_150ms_are_not_pauses():
    x, _ = tone_with_gaps([0.6, 0.6, 0.6], [0.10, 0.30], sr=8000)
    f = af.extract_from_array(x, 8000, vad_method="energy")
    assert f.pause_count == 1
    assert f.mean_pause_s == pytest.approx(0.30, abs=TOL_S)


def test_wideband_input_is_resampled():
    x, _ = tone_with_gaps([1.0, 1.0], [0.5], sr=44100)
    f = af.extract_from_array(x, 44100, vad_method="energy")
    assert f.pause_count == 1
    assert f.mean_pause_s == pytest.approx(0.5, abs=TOL_S)


@pytest.mark.parametrize("channel", ["smartphone_local", "landline", "cell"])
@pytest.mark.parametrize("method", ["energy", "webrtc"])
def test_synthetic_reading_matches_ground_truth(channel, method):
    if method == "webrtc" and not vad.HAVE_WEBRTC:
        pytest.skip("webrtcvad not installed")
    spec = ReadingSpec(phrase_words=[3, 3, 4, 3], pauses_s=[0.6, 0.9, 0.7], syllable_s=0.22, seed=7)
    s = synth_reading(spec)
    y, sr = apply_channel(s.audio, s.sr, channel, seed=3)
    f = af.extract_from_array(y, sr, vad_method=method)
    assert f.quality_ok, f.quality_reason
    assert f.pause_count == 3
    assert f.mean_pause_s == pytest.approx(np.mean(s.pauses), abs=TOL_S)
    assert f.longest_pause_s == pytest.approx(max(s.pauses), abs=TOL_S)
    assert f.speech_rate_wps == pytest.approx(13 / s.speaking_s, rel=0.03)
    assert f.mean_phrase_len_s == pytest.approx(np.mean([e - b for b, e in s.phrases]), abs=TOL_S)


@pytest.mark.parametrize("breath_db", [-25, -20, -15])
def test_breath_noise_in_pauses_is_not_speech(breath_db):
    spec = ReadingSpec(phrase_words=[3, 3, 4, 3], pauses_s=[0.7, 0.9, 0.8], syllable_s=0.23,
                       breath_db=breath_db, seed=2)
    s = synth_reading(spec)
    f = af.extract_from_array(s.audio, s.sr, vad_method="auto")
    assert f.pause_count == 3
    assert f.mean_pause_s == pytest.approx(np.mean(s.pauses), abs=TOL_S)


def test_silence_is_unusable():
    x = np.random.default_rng(0).standard_normal(8000 * 5).astype(np.float32) * 1e-4
    f = af.extract_from_array(x, 8000)
    assert not f.quality_ok
    assert f.quality_reason in {"no_speech", "too_short", "low_snr"}


def test_digital_zeros_are_unusable():
    f = af.extract_from_array(np.zeros(8000 * 4, dtype=np.float32), 8000)
    assert not f.quality_ok


def test_low_snr_is_unusable():
    s = synth_reading(ReadingSpec(snr_db=3, seed=3))
    f = af.extract_from_array(s.audio, s.sr)
    assert not f.quality_ok
    assert f.quality_reason == "low_snr"


def test_too_short_is_unusable():
    x, _ = tone_with_gaps([0.5, 0.5], [0.2], sr=8000)
    f = af.extract_from_array(x, 8000, vad_method="energy")
    assert not f.quality_ok


def test_snr_estimate_tracks_noise_level():
    clean = af.extract_from_array(*_reading(snr=35), vad_method="energy").snr_estimate
    noisy = af.extract_from_array(*_reading(snr=15), vad_method="energy").snr_estimate
    assert clean > noisy + 10


def test_prepare_band_limits_and_resamples():
    sr = 16000
    t = np.arange(sr) / sr
    x = np.sin(2 * np.pi * 100 * t) + np.sin(2 * np.pi * 1000 * t) + np.sin(2 * np.pi * 6000 * t)
    y = prepare(x.astype(np.float32), sr)
    assert len(y) == 8000
    spec = np.abs(np.fft.rfft(y))
    freqs = np.fft.rfftfreq(len(y), 1 / 8000)
    p = lambda f0: spec[np.argmin(np.abs(freqs - f0))]  # noqa: E731
    assert p(1000) > 10 * p(100)


def _reading(snr):
    s = synth_reading(ReadingSpec(snr_db=snr, seed=11))
    return s.audio, s.sr


@pytest.mark.skipif(__import__("shutil").which("ffmpeg") is None, reason="ffmpeg not installed")
def test_iphone_style_m4a_call_recording_matches_wav(tmp_path):
    """Study recordings come from a phone's call recorder as AAC .m4a; features must match the WAV."""
    import subprocess

    import soundfile as sf

    spec = ReadingSpec(phrase_words=[3, 3, 4, 3], pauses_s=[0.6, 0.9, 0.7], syllable_s=0.22, seed=7)
    s = synth_reading(spec)
    y, sr = apply_channel(s.audio, s.sr, "cell", seed=3)
    wav, m4a = tmp_path / "rec.wav", tmp_path / "rec.m4a"
    sf.write(wav, y, sr)
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(wav),
                    "-ar", "48000", "-c:a", "aac", "-b:a", "64k", str(m4a)], check=True)
    fw = af.extract_from_file(wav, vad_method="energy")
    fm = af.extract_from_file(m4a, vad_method="energy")
    assert fm.quality_ok, fm.quality_reason
    assert fm.pause_count == fw.pause_count == 3
    # AAC adds ~20-50 ms of priming delay/padding; timing features must not move meaningfully.
    assert fm.mean_pause_s == pytest.approx(fw.mean_pause_s, abs=TOL_S)
    assert fm.speech_rate_wps == pytest.approx(fw.speech_rate_wps, rel=0.03)
    assert fm.mean_phrase_len_s == pytest.approx(fw.mean_phrase_len_s, abs=TOL_S)
