"""Central configuration for the HeartLine worker.

Every threshold and weight used for scoring lives here so the rules stay
transparent and auditable. Environment variables only cover deployment
settings (credentials, URLs, timing); clinical-rule parameters are plain
constants reviewed in code.

Research prototype. Not a medical device. Not clinically validated.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

try:  # optional: load ../.env or ./.env when running locally
    from dotenv import load_dotenv

    _here = Path(__file__).resolve()
    for candidate in (_here.parents[2] / ".env", _here.parents[1] / ".env"):
        if candidate.exists():
            load_dotenv(candidate, override=False)
except ImportError:  # pragma: no cover
    pass


# ---------------------------------------------------------------------------
# Reading task
# ---------------------------------------------------------------------------
READING_SENTENCE = "Today is a good day to take a walk outside with my family."
READING_WORD_COUNT = 13
# To-day is a good day to take a walk out-side with my fam-i-ly
READING_SYLLABLE_COUNT = 17

QUESTION_KEYS: tuple[str, ...] = ("q1_breath", "q2_swelling", "q3_pillows")
QUESTION_LABELS: dict[str, str] = {
    "q1_breath": "more short of breath",
    "q2_swelling": "more ankle/leg swelling",
    "q3_pillows": "needed extra pillows to sleep",
}


@dataclass(frozen=True)
class AudioConfig:
    """Audio preparation and voice-activity parameters."""

    target_sr: int = 8000          # telephone band; wideband uploads are downsampled
    band_low_hz: float = 300.0
    band_high_hz: float = 3400.0
    frame_ms: int = 30             # webrtcvad accepts 10/20/30 ms
    min_pause_s: float = 0.150     # gaps longer than this are pauses
    min_voiced_run_s: float = 0.060  # shorter voiced blips are treated as clicks/noise
    webrtc_aggressiveness: int = 2
    # Energy VAD: threshold = noise floor + max(min_margin_db, frac * dynamic range)
    energy_min_margin_db: float = 9.0
    energy_range_frac: float = 0.35
    # Frames must also clear this margin over the noise floor when webrtcvad is used,
    # which stops breath noise / hiss in pauses being counted as speech.
    webrtc_energy_gate_db: float = 6.0
    # Frames more than this many dB below the speech level (90th percentile of
    # candidate speech frames) are rejected: removes inhalation noise in pauses.
    rel_speech_floor_db: float = 20.0
    # Periodicity check: a candidate run is kept only if it contains at least
    # min_periodic_frames frames whose normalized autocorrelation peak (pitch
    # lags 2.5-16 ms) exceeds periodicity_threshold. Breath noise is aperiodic.
    periodicity_threshold: float = 0.45
    min_periodic_frames: int = 3


@dataclass(frozen=True)
class QualityConfig:
    """Quality gate: calls failing any check are 'unusable' (not scored on voice, no voice alert)."""

    min_snr_db: float = 10.0
    min_speaking_s: float = 1.5
    min_voiced_s: float = 1.0
    min_speech_rate_wps: float = 0.6
    max_speech_rate_wps: float = 6.0


# Direction in which a change is concerning: +1 = increase is bad, -1 = decrease is bad.
SCORED_VOICE_FEATURES: dict[str, int] = {
    "mean_pause_s": +1,
    "pause_ratio": +1,
    "speech_rate_wps": -1,
    "mean_phrase_len_s": -1,
}

# All numeric features we keep baselines for (charts); only SCORED_VOICE_FEATURES score.
BASELINE_FEATURES: tuple[str, ...] = (
    "speech_rate_wps",
    "articulation_rate",
    "mean_pause_s",
    "pause_count",
    "pause_ratio",
    "longest_pause_s",
    "mean_phrase_len_s",
    "voiced_ratio",
)


@dataclass(frozen=True)
class BaselineConfig:
    """Per-patient, per-line baseline parameters."""

    calibration_calls: int = 5     # usable calls on a line before voice scoring starts
    ewma_alpha: float = 0.10       # weight of a new green-day sample
    rel_std_floor: float = 0.10    # std floor as a fraction of |mean|
    # Absolute std floors (units of each feature) so tiny calibration variance
    # does not turn normal day-to-day wobble into big z-scores.
    abs_std_floor: dict[str, float] = field(
        default_factory=lambda: {
            "speech_rate_wps": 0.15,
            "articulation_rate": 0.25,
            "mean_pause_s": 0.06,
            "pause_count": 0.75,
            "pause_ratio": 0.03,
            "longest_pause_s": 0.10,
            "mean_phrase_len_s": 0.25,
            "voiced_ratio": 0.04,
        }
    )
    default_abs_floor: float = 1e-3


@dataclass(frozen=True)
class RiskConfig:
    """Rule-based scoring. Transparent by design: every point has a reason."""

    keypad_yes_points: dict[str, float] = field(
        default_factory=lambda: {"q1_breath": 2.0, "q2_swelling": 1.0, "q3_pillows": 1.0}
    )
    keypad_unsure_points: float = 0.5
    voice_z_threshold: float = 2.0
    voice_points_per_feature: float = 1.0
    voice_points_cap: float = 3.0
    # Persistence: a voice deviation counts fully only if the same feature also
    # deviated on >= persistence_min_hits of the last persistence_window usable
    # calls (including today). Otherwise it earns the partial weight.
    persistence_window: int = 3
    persistence_min_hits: int = 2
    persistence_partial_weight: float = 0.5
    yellow_min: float = 2.0
    red_min: float = 4.0


@dataclass(frozen=True)
class Settings:
    """Deployment settings read from the environment."""

    supabase_url: str = field(default_factory=lambda: os.getenv("SUPABASE_URL", os.getenv("NEXT_PUBLIC_SUPABASE_URL", "")))
    # Legacy service_role JWT or new-style secret key (sb_secret_...); either name works.
    supabase_service_key: str = field(
        default_factory=lambda: os.getenv("SUPABASE_SECRET_KEY") or os.getenv("SUPABASE_SERVICE_ROLE_KEY", ""))
    twilio_account_sid: str = field(default_factory=lambda: os.getenv("TWILIO_ACCOUNT_SID", ""))
    twilio_auth_token: str = field(default_factory=lambda: os.getenv("TWILIO_AUTH_TOKEN", ""))
    twilio_phone_number: str = field(default_factory=lambda: os.getenv("TWILIO_PHONE_NUMBER", ""))
    app_base_url: str = field(default_factory=lambda: os.getenv("APP_BASE_URL", "http://localhost:3000").rstrip("/"))
    demo_mode: bool = field(default_factory=lambda: os.getenv("DEMO_MODE", "false").lower() == "true")
    alert_on_yellow: bool = field(default_factory=lambda: os.getenv("ALERT_ON_YELLOW", "false").lower() == "true")
    send_sms: bool = field(default_factory=lambda: os.getenv("SEND_SMS", "true").lower() == "true")
    timezone: str = field(default_factory=lambda: os.getenv("HEARTLINE_TIMEZONE", "America/New_York"))
    poll_interval_s: float = field(default_factory=lambda: float(os.getenv("WORKER_POLL_INTERVAL_S", "15")))
    recording_grace_s: float = field(default_factory=lambda: float(os.getenv("RECORDING_GRACE_S", "90")))
    recordings_bucket: str = "recordings"
    study_bucket: str = "study"


AUDIO = AudioConfig()
QUALITY = QualityConfig()
BASELINE = BaselineConfig()
RISK = RiskConfig()


def get_settings() -> Settings:
    """Return deployment settings (read fresh from the environment)."""
    return Settings()
