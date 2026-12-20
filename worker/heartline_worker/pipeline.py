"""Process one call end to end: audio -> features -> baseline/risk -> alert."""

from __future__ import annotations

import logging
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from . import alerts as alerts_mod
from .audio_features import SpeechFeatures, extract_from_file
from .baseline import apply_update
from .config import RISK, Settings
from .db import Repo, parse_ts
from .risk import Assessment, assess, should_alert

log = logging.getLogger(__name__)


@dataclass
class ProcessResult:
    call_id: str
    status: str                       # processed | unusable | error | skipped
    assessment: Assessment | None = None
    features: SpeechFeatures | None = None
    alert_message: str | None = None
    error: str | None = None


def fetch_audio(repo: Repo, call: dict, recording: dict, settings: Settings) -> bytes:
    """Get recording bytes from Storage, or download from Twilio and archive to Storage."""
    if recording.get("storage_path"):
        return repo.download_file(settings.recordings_bucket, recording["storage_path"])
    url = recording.get("twilio_recording_url")
    if not url:
        raise RuntimeError("recording has neither storage_path nor twilio_recording_url")
    if not url.endswith(".wav"):
        url += ".wav"
    resp = requests.get(url, auth=(settings.twilio_account_sid, settings.twilio_auth_token), timeout=60)
    resp.raise_for_status()
    data = resp.content
    path = f"calls/{call['id']}.wav"
    repo.upload_file(settings.recordings_bucket, path, data, "audio/wav")
    repo.update_recording(recording["id"], {"storage_path": path})
    log.info("archived Twilio recording for call %s to %s", call["id"], path)
    return data


def local_day(ts: datetime, tz: str) -> datetime.date:
    return ts.astimezone(ZoneInfo(tz)).date()


def process_call(
    repo: Repo,
    call: dict,
    settings: Settings,
    sms_sender: alerts_mod.SmsSender | None = None,
    audio_bytes: bytes | None = None,
    vad_method: str = "auto",
    backdate_alerts: bool = False,
) -> ProcessResult:
    """Run the full pipeline for a claimed call. Never raises; errors mark the call 'error'."""
    call_id = call["id"]
    try:
        patient = repo.get_patient(call["patient_id"])
        started = parse_ts(call["started_at"])
        responses = repo.get_responses(call_id)

        # 1) Audio -> features (optional: a call can end before the recording step)
        features: SpeechFeatures | None = None
        recording = repo.get_recording(call_id)
        if audio_bytes is None and recording is not None:
            audio_bytes = fetch_audio(repo, call, recording, settings)
        if audio_bytes is not None:
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as fh:
                fh.write(audio_bytes)
                tmp = Path(fh.name)
            try:
                features = extract_from_file(tmp, vad_method=vad_method)
            finally:
                tmp.unlink(missing_ok=True)
            repo.save_features(call_id, features.db_row())

        audio_ok = bool(features and features.quality_ok)
        feats = features.to_dict() if features else None

        # 2) Baseline + risk
        baseline = repo.get_baseline(call["patient_id"], call["line_key"])
        history = repo.recent_usable_flags(call["patient_id"], started, RISK.persistence_window - 1)
        a = assess(responses, feats, audio_ok, baseline, history,
                   quality_reason=(features.quality_reason if features else "no recording"))
        if audio_ok and feats:
            new_bl, changed = apply_update(baseline, feats, a.level)
            if changed:
                repo.save_baseline(call["patient_id"], call["line_key"], new_bl)

        repo.save_assessment({
            "call_id": call_id,
            "patient_id": call["patient_id"],
            "line_key": call["line_key"],
            "level": a.level,
            "score": a.score,
            "keypad_score": a.keypad_score,
            "voice_score": a.voice_score,
            "reasons": a.reasons_json(),
            "feature_details": a.details_json(),
            "voice_flags": a.voice_flags,
            "audio_usable": a.audio_usable,
            "alert_sent": False,
            "assessed_at": started.isoformat(),
        })

        # 3) Alert
        msg = None
        if (should_alert(a.level, settings.alert_on_yellow) and not patient.get("is_study")
                and patient.get("nurse_phone")):
            day = local_day(started, settings.timezone)
            if repo.alert_exists(patient["id"], day):
                log.info("alert for patient %s already sent on %s; skipping", patient["id"], day)
            else:
                msg = alerts_mod.compose_message(
                    patient, a.alert_reasons, f"{settings.app_base_url}/patients/{patient['id']}")
                sender = sms_sender or alerts_mod.twilio_sender(settings)
                res = sender(patient["nurse_phone"], msg)
                row = {
                    "patient_id": patient["id"], "call_id": call_id, "alert_day": day.isoformat(),
                    "message": msg, "delivery": res.delivery, "twilio_message_sid": res.sid,
                    "error": res.error,
                }
                if backdate_alerts:  # seeding historical data: stamp the alert at call time
                    row["sent_at"] = started.isoformat()
                repo.save_alert(row)
                if res.delivery != "failed":
                    repo.set_alert_sent(call_id)

        status = "processed" if audio_ok else "unusable"
        repo.set_processing_status(call_id, status)
        log.info("call %s -> %s (level=%s score=%s)", call_id, status, a.level, a.score)
        return ProcessResult(call_id, status, a, features, msg)
    except Exception as exc:  # noqa: BLE001 - record and continue with other calls
        log.exception("processing call %s failed", call_id)
        repo.set_processing_status(call_id, "error", str(exc)[:500])
        return ProcessResult(call_id, "error", error=str(exc))
