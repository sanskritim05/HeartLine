"""Rule-based, transparent triage scoring -> calibrating / green / yellow / red / unusable.

HeartLine is a nurse TRIAGE aid. It never outputs a diagnosis: it only says
"this patient's answers or voice timing changed; consider calling today",
with plain-English reasons for every point.

Scoring (weights in config.RiskConfig):
  keypad  Q1 breath YES +2, Q2 swelling YES +1, Q3 pillows YES +1, any UNSURE +0.5
  voice   for each of mean_pause_s up, pause_ratio up, speech_rate down,
          mean_phrase_len_s down with directional z >= 2: +1 if the same feature also
          deviated on >= 2 of the last 3 usable calls, else +0.5. Voice total capped at 3.
  level   green < 2 <= yellow < 4 <= red

Safety choices:
  * Keypad answers are always scored, even while the voice baseline is calibrating
    or the recording is unusable. A YES to breathlessness must never be dropped.
  * Voice is not scored while calibrating or when the recording fails the quality gate.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from .baseline import Baseline, is_calibrated, n_calls, std_floor, zscore
from .config import BASELINE, QUESTION_KEYS, QUESTION_LABELS, RISK, SCORED_VOICE_FEATURES, BaselineConfig, RiskConfig


@dataclass
class Reason:
    text: str
    points: float


@dataclass
class FeatureDetail:
    value: float
    mean: float
    std: float
    std_eff: float   # max(std, floor): the std actually used for z (chart band = mean +/- 2*std_eff)
    z: float
    deviated: bool


@dataclass
class Assessment:
    level: str
    score: float | None
    keypad_score: float
    voice_score: float | None
    reasons: list[Reason] = field(default_factory=list)
    feature_details: dict[str, FeatureDetail] = field(default_factory=dict)
    voice_flags: list[str] = field(default_factory=list)
    audio_usable: bool = False

    def reasons_json(self) -> list[dict]:
        return [asdict(r) for r in self.reasons]

    def details_json(self) -> dict:
        return {k: asdict(v) for k, v in self.feature_details.items()}

    @property
    def alert_reasons(self) -> list[str]:
        return [r.text for r in self.reasons if r.points > 0]


def level_from_score(score: float, cfg: RiskConfig = RISK) -> str:
    if score >= cfg.red_min:
        return "red"
    if score >= cfg.yellow_min:
        return "yellow"
    return "green"


def keypad_points(responses: dict[str, str | None], cfg: RiskConfig = RISK) -> tuple[float, list[Reason]]:
    """Score keypad answers. responses: question_key -> 'yes'|'no'|'unsure'|None."""
    total, reasons = 0.0, []
    for q in QUESTION_KEYS:
        v = responses.get(q)
        label = QUESTION_LABELS[q]
        if v == "yes":
            pts = cfg.keypad_yes_points[q]
            reasons.append(Reason(f"Pressed YES for {label}", pts))
            total += pts
        elif v == "unsure":
            reasons.append(Reason(f"Not sure about {label}", cfg.keypad_unsure_points))
            total += cfg.keypad_unsure_points
        elif v is None:
            reasons.append(Reason(f"No keypad answer for {label}", 0.0))
    return total, reasons


def _pct(x: float, mean: float) -> float | None:
    if abs(mean) < 1e-6:
        return None
    return abs(x - mean) / abs(mean) * 100.0


def voice_reason_text(feature: str, value: float, mean: float) -> str:
    """Plain-English description of a concerning voice-timing change."""
    pct = _pct(value, mean)
    where = "this patient's baseline on this phone"
    if pct is None or pct > 999:
        units = {"mean_pause_s": "s", "mean_phrase_len_s": "s", "speech_rate_wps": " words/s"}.get(feature, "")
        names = {
            "mean_pause_s": "Pauses averaged",
            "pause_ratio": "Pause time fraction was",
            "speech_rate_wps": "Speech rate was",
            "mean_phrase_len_s": "Phrases averaged",
        }
        return f"{names.get(feature, feature)} {value:.2f}{units} vs {mean:.2f}{units} on {where}"
    p = round(pct)
    return {
        "mean_pause_s": f"Pauses {p}% longer than {where}",
        "pause_ratio": f"Time spent pausing {p}% higher than {where}",
        "speech_rate_wps": f"Speaking {p}% slower than {where}",
        "mean_phrase_len_s": f"Phrases (words per breath) {p}% shorter than {where}",
    }.get(feature, f"{feature} changed {p}% from {where}")


def assess(
    responses: dict[str, str | None],
    features: dict[str, float] | None,
    audio_usable: bool,
    baseline: Baseline,
    history_flags: list[list[str]],
    quality_reason: str | None = None,
    cfg: RiskConfig = RISK,
    bcfg: BaselineConfig = BASELINE,
) -> Assessment:
    """Score one call.

    history_flags: voice_flags of the patient's previous usable calls, most recent
    first (any line; flags are already relative to each line's own baseline).
    """
    kp, reasons = keypad_points(responses, cfg)
    kp_level = level_from_score(kp, cfg)

    if not audio_usable or features is None:
        why = quality_reason or "no recording"
        reasons.append(Reason(f"Recording not usable ({why.replace('_', ' ')}); voice not checked", 0.0))
        level = kp_level if kp_level in ("yellow", "red") else "unusable"
        return Assessment(level, kp if level != "unusable" else None, kp, None, reasons, audio_usable=False)

    if not is_calibrated(baseline, bcfg):
        k = n_calls(baseline) + 1
        reasons.append(Reason(
            f"Voice baseline still calibrating on this phone (usable call {k} of {bcfg.calibration_calls})", 0.0))
        level = kp_level if kp_level in ("yellow", "red") else "calibrating"
        return Assessment(level, kp, kp, None, reasons, audio_usable=True)

    details: dict[str, FeatureDetail] = {}
    flags: list[str] = []
    voice = 0.0
    recent = history_flags[: cfg.persistence_window - 1]
    for feat, direction in SCORED_VOICE_FEATURES.items():
        stat = baseline.get(feat)
        if stat is None or feat not in features:
            continue
        x = float(features[feat])
        z = zscore(stat, x, bcfg)
        deviated = direction * z >= cfg.voice_z_threshold
        std_eff = max(stat.std, std_floor(feat, stat.mean, bcfg))
        details[feat] = FeatureDetail(x, stat.mean, stat.std, std_eff, z, deviated)
        if not deviated:
            continue
        flags.append(feat)
        hits = 1 + sum(1 for h in recent if feat in h)
        persistent = hits >= cfg.persistence_min_hits
        pts = cfg.voice_points_per_feature * (1.0 if persistent else cfg.persistence_partial_weight)
        text = voice_reason_text(feat, x, stat.mean)
        if not persistent:
            text += " (first day seen; watching)"
        reasons.append(Reason(text, pts))
        voice += pts
    if voice > cfg.voice_points_cap:
        reasons.append(Reason(f"Voice points capped at +{cfg.voice_points_cap:g}", cfg.voice_points_cap - voice))
        voice = cfg.voice_points_cap
    score = kp + voice
    return Assessment(level_from_score(score, cfg), score, kp, voice, reasons, details, flags, audio_usable=True)


def should_alert(level: str, alert_on_yellow: bool) -> bool:
    return level == "red" or (alert_on_yellow and level == "yellow")
