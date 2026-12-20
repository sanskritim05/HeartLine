"""End-to-end pipeline on an in-memory repo with synthetic recordings."""

import io
from datetime import datetime, timedelta, timezone

import pytest

from heartline_worker.alerts import SmsResult, compose_message
from heartline_worker.audio_io import write_wav
from heartline_worker.config import Settings
from heartline_worker.db import MemoryRepo
from heartline_worker.main import run_once
from heartline_worker.pipeline import process_call
from heartline_worker.synth import ReadingSpec, apply_channel, synth_reading

T0 = datetime(2026, 11, 1, 15, 0, tzinfo=timezone.utc)
NO = {"q1_breath": "no", "q2_swelling": "no", "q3_pillows": "no"}


def wav_bytes(spec: ReadingSpec, channel="landline") -> bytes:
    s = synth_reading(spec)
    y, sr = apply_channel(s.audio, s.sr, channel, seed=spec.seed)
    buf = io.BytesIO()
    import soundfile as sf
    sf.write(buf, y, sr, format="WAV", subtype="PCM_16")
    return buf.getvalue()


def normal(seed):
    return ReadingSpec(phrase_words=[6, 7], pauses_s=[0.30 + 0.02 * (seed % 3)], syllable_s=0.20, seed=seed)


def breathless(seed):
    return ReadingSpec(phrase_words=[3, 3, 4, 3], pauses_s=[0.75, 0.9, 0.8], syllable_s=0.235,
                       breath_db=-22, seed=seed)


class Sms:
    def __init__(self):
        self.sent = []

    def __call__(self, to, body):
        self.sent.append((to, body))
        return SmsResult("sent", sid="SMfake")


@pytest.fixture
def env():
    repo = MemoryRepo()
    p = repo.add_patient(name="Maria Lopez", phone_number="+14105550101", nurse_phone="+14105550199")
    settings = Settings(demo_mode=True, alert_on_yellow=False, app_base_url="https://hl.example")
    return repo, p, settings, Sms()


def do_call(repo, p, settings, sms, day, spec, responses=NO, line="+14105550101", channel="landline"):
    call = repo.add_call(patient_id=p["id"], direction="outbound", line_key=line,
                         started_at=(T0 + timedelta(days=day)).isoformat())
    repo.set_responses(call["id"], responses)
    data = wav_bytes(spec, channel) if spec is not None else None
    if data is not None:
        path = f"calls/{call['id']}.wav"
        repo.upload_file("recordings", path, data, "audio/wav")
        repo.add_recording(call["id"], storage_path=path)
    assert repo.claim_call(call["id"])
    return process_call(repo, call, settings, sms_sender=sms)


def test_calibration_then_green(env):
    repo, p, s, sms = env
    levels = [do_call(repo, p, s, sms, d, normal(d)).assessment.level for d in range(7)]
    assert levels[:5] == ["calibrating"] * 5
    assert levels[5:] == ["green", "green"]
    assert not sms.sent


def test_decompensation_trend_alerts_once_per_day(env):
    repo, p, s, sms = env
    for d in range(6):
        do_call(repo, p, s, sms, d, normal(d))
    r1 = do_call(repo, p, s, sms, 6, breathless(60))
    assert r1.assessment.level == "yellow"           # voice only, first day: half points
    r2 = do_call(repo, p, s, sms, 7, breathless(70), {**NO, "q1_breath": "yes"})
    assert r2.assessment.level == "red"              # persistent voice + YES
    assert len(sms.sent) == 1
    to, body = sms.sent[0]
    assert to == "+14105550199"
    assert body.startswith("HeartLine: Call Maria (+14105550101) today.")
    assert "Pressed YES for more short of breath" in body
    assert "https://hl.example/patients/" in body
    # second red call the same day -> no second SMS
    do_call(repo, p, s, sms, 7.1, breathless(71), {**NO, "q1_breath": "yes"})
    assert len(sms.sent) == 1
    # baseline was not updated by non-green days
    bl = repo.get_baseline(p["id"], "+14105550101")
    assert bl["mean_pause_s"].mean < 0.45


def test_phone_switch_starts_new_baseline_and_does_not_alarm(env):
    repo, p, s, sms = env
    for d in range(6):
        do_call(repo, p, s, sms, d, normal(d), channel="landline")
    # same healthy voice, but now from a different phone (cell) -> separate calibration
    r = do_call(repo, p, s, sms, 6, normal(66), line="+14105550222", channel="cell")
    assert r.assessment.level == "calibrating"
    assert not sms.sent
    assert repo.get_baseline(p["id"], "+14105550101")  # landline baseline intact


def test_low_snr_call_is_unusable_and_silent(env):
    repo, p, s, sms = env
    for d in range(6):
        do_call(repo, p, s, sms, d, normal(d))
    r = do_call(repo, p, s, sms, 6, ReadingSpec(snr_db=3, seed=5))
    assert r.status == "unusable" and r.assessment.level == "unusable"
    assert repo.calls[r.call_id]["processing_status"] == "unusable"
    assert not sms.sent


def test_call_without_recording_is_scored_on_keypad(env):
    repo, p, s, sms = env
    r = do_call(repo, p, s, sms, 0, None, {"q1_breath": "yes", "q2_swelling": "yes", "q3_pillows": "yes"})
    assert r.assessment.level == "red"
    assert len(sms.sent) == 1


def test_study_participants_never_alert(env):
    repo, _, s, sms = env
    vol = repo.add_patient(name="P01", phone_number="+14105550300", is_study=True)
    r = do_call(repo, vol, s, sms, 0, normal(1), {"q1_breath": "yes", "q2_swelling": "yes", "q3_pillows": "yes"},
                line="+14105550300")
    assert r.assessment.level == "red"
    assert not sms.sent


def test_errors_mark_call_error(env):
    repo, p, s, sms = env
    call = repo.add_call(patient_id=p["id"], direction="upload", line_key="upload:x", started_at=T0.isoformat())
    repo.add_recording(call["id"], storage_path="missing.wav")
    repo.claim_call(call["id"])
    r = process_call(repo, call, s, sms_sender=sms)
    assert r.status == "error"
    assert repo.calls[call["id"]]["processing_status"] == "error"


def test_run_once_waits_for_recording_grace_period(env):
    repo, p, s, sms = env
    now = datetime.now(timezone.utc)
    call = repo.add_call(patient_id=p["id"], direction="outbound", line_key="+14105550101",
                         started_at=now.isoformat(), ended_at=now.isoformat())
    assert run_once(repo, s, sms) == 0                      # recording may still arrive
    call["ended_at"] = (now - timedelta(minutes=5)).isoformat()
    assert run_once(repo, s, sms) == 1                      # give up waiting; score keypad only


def test_compose_message_trims_reasons():
    p = {"name": "Maria Lopez", "phone_number": "+14105550101"}
    reasons = [f"Reason number {i} with quite a lot of descriptive text here" for i in range(12)]
    msg = compose_message(p, reasons, "https://hl.example/patients/abc")
    assert len(msg) <= 320
    assert "more)" in msg and msg.endswith("https://hl.example/patients/abc")


def test_compose_message_without_phone_on_file():
    msg = compose_message({"name": "P01 volunteer", "phone_number": None}, ["Keypad: breathless"], "https://hl.example/p/1")
    assert "no phone on file" in msg and "None" not in msg
