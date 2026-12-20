"""Data access for the worker.

`Repo` is the interface the pipeline uses. Two implementations:
  * SupabaseRepo  - production/demo, via supabase-py with the service-role key
                    (server-side only; bypasses RLS).
  * MemoryRepo    - in-process dicts, for tests and offline simulations.
"""

from __future__ import annotations

import logging
import re
import uuid
from datetime import date, datetime, timezone
from typing import Any, Protocol

from .baseline import Baseline, BaselineStat
from .config import QUESTION_KEYS, Settings

log = logging.getLogger(__name__)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def parse_ts(v: str | datetime | None) -> datetime | None:
    """Parse a Postgres/ISO timestamp into an aware datetime."""
    if v is None or isinstance(v, datetime):
        return v
    s = v.replace("Z", "+00:00")
    # Postgres can return 1-6 digit fractional seconds; normalize to exactly 6.
    m = re.match(r"^(.*?\.)(\d+)(.*)$", s)
    if m:
        s = f"{m.group(1)}{m.group(2)[:6].ljust(6, '0')}{m.group(3)}"
    dt = datetime.fromisoformat(s)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class Repo(Protocol):
    """Everything the processing pipeline needs from storage."""

    def reset_stuck_processing(self) -> int: ...
    def list_pending_calls(self, limit: int = 10) -> list[dict]: ...
    def claim_call(self, call_id: str) -> bool: ...
    def get_patient(self, patient_id: str) -> dict: ...
    def get_recording(self, call_id: str) -> dict | None: ...
    def update_recording(self, recording_id: str, values: dict) -> None: ...
    def get_responses(self, call_id: str) -> dict[str, str | None]: ...
    def get_baseline(self, patient_id: str, line_key: str) -> Baseline: ...
    def save_baseline(self, patient_id: str, line_key: str, baseline: Baseline) -> None: ...
    def recent_usable_flags(self, patient_id: str, before: datetime, limit: int) -> list[list[str]]: ...
    def save_features(self, call_id: str, row: dict) -> None: ...
    def save_assessment(self, row: dict) -> None: ...
    def set_alert_sent(self, call_id: str) -> None: ...
    def set_processing_status(self, call_id: str, status: str, error: str | None = None) -> None: ...
    def alert_exists(self, patient_id: str, day: date) -> bool: ...
    def save_alert(self, row: dict) -> None: ...
    def upload_file(self, bucket: str, path: str, data: bytes, content_type: str) -> None: ...
    def download_file(self, bucket: str, path: str) -> bytes: ...


# ---------------------------------------------------------------------------
# Supabase
# ---------------------------------------------------------------------------

class SupabaseRepo:
    """Repo backed by Supabase Postgres + Storage (service-role key)."""

    def __init__(self, settings: Settings):
        from supabase import create_client  # imported lazily so tests need no network deps

        if not settings.supabase_url or not settings.supabase_service_key:
            raise RuntimeError("SUPABASE_URL and SUPABASE_SECRET_KEY (or SUPABASE_SERVICE_ROLE_KEY) must be set "
                               "(see .env.example)")
        self.client = create_client(settings.supabase_url, settings.supabase_service_key)
        if settings.supabase_service_key.startswith("sb_"):
            # New-style keys are not JWTs: send them only as `apikey` (like supabase-js does) and let
            # the Supabase gateway mint the service-role token. supabase-py would also send them as
            # `Authorization: Bearer`, which the gateway rejects. Sub-clients are built lazily from these headers.
            self.client.options.headers.pop("Authorization", None)
        self.settings = settings

    def t(self, name: str):
        return self.client.table(name)

    def reset_stuck_processing(self) -> int:
        res = self.t("calls").update({"processing_status": "pending"}).eq("processing_status", "processing").execute()
        return len(res.data or [])

    def list_pending_calls(self, limit: int = 10) -> list[dict]:
        res = (self.t("calls").select("*").eq("processing_status", "pending")
               .order("started_at").limit(limit).execute())
        return res.data or []

    def claim_call(self, call_id: str) -> bool:
        res = (self.t("calls").update({"processing_status": "processing", "processing_error": None})
               .eq("id", call_id).eq("processing_status", "pending").execute())
        return bool(res.data)

    def get_patient(self, patient_id: str) -> dict:
        return self.t("patients").select("*").eq("id", patient_id).single().execute().data

    def get_recording(self, call_id: str) -> dict | None:
        res = self.t("recordings").select("*").eq("call_id", call_id).eq("task", "reading").limit(1).execute()
        return res.data[0] if res.data else None

    def update_recording(self, recording_id: str, values: dict) -> None:
        self.t("recordings").update(values).eq("id", recording_id).execute()

    def get_responses(self, call_id: str) -> dict[str, str | None]:
        res = self.t("responses").select("question_key,parsed_value").eq("call_id", call_id).execute()
        out: dict[str, str | None] = {q: None for q in QUESTION_KEYS}
        for r in res.data or []:
            out[r["question_key"]] = r["parsed_value"]
        return out

    def get_baseline(self, patient_id: str, line_key: str) -> Baseline:
        res = self.t("baselines").select("*").eq("patient_id", patient_id).eq("line_key", line_key).execute()
        return {r["feature_name"]: BaselineStat(r["feature_name"], r["mean"], r["std"], r["n_samples"])
                for r in res.data or []}

    def save_baseline(self, patient_id: str, line_key: str, baseline: Baseline) -> None:
        rows = [{"patient_id": patient_id, "line_key": line_key, "feature_name": s.feature,
                 "mean": s.mean, "std": s.std, "n_samples": s.n, "updated_at": _now().isoformat()}
                for s in baseline.values()]
        if rows:
            self.t("baselines").upsert(rows, on_conflict="patient_id,line_key,feature_name").execute()

    def recent_usable_flags(self, patient_id: str, before: datetime, limit: int) -> list[list[str]]:
        if limit <= 0:
            return []
        res = (self.t("risk_assessments").select("voice_flags,assessed_at")
               .eq("patient_id", patient_id).eq("audio_usable", True)
               .lt("assessed_at", before.isoformat()).order("assessed_at", desc=True).limit(limit).execute())
        return [r["voice_flags"] or [] for r in res.data or []]

    def save_features(self, call_id: str, row: dict) -> None:
        self.t("speech_features").upsert({"call_id": call_id, **row}, on_conflict="call_id").execute()

    def save_assessment(self, row: dict) -> None:
        self.t("risk_assessments").upsert(row, on_conflict="call_id").execute()

    def set_alert_sent(self, call_id: str) -> None:
        self.t("risk_assessments").update({"alert_sent": True}).eq("call_id", call_id).execute()

    def set_processing_status(self, call_id: str, status: str, error: str | None = None) -> None:
        self.t("calls").update({"processing_status": status, "processing_error": error}).eq("id", call_id).execute()

    def alert_exists(self, patient_id: str, day: date) -> bool:
        res = (self.t("alerts").select("id").eq("patient_id", patient_id)
               .eq("alert_day", day.isoformat()).limit(1).execute())
        return bool(res.data)

    def save_alert(self, row: dict) -> None:
        self.t("alerts").insert(row).execute()

    def upload_file(self, bucket: str, path: str, data: bytes, content_type: str) -> None:
        self.client.storage.from_(bucket).upload(
            path, data, {"content-type": content_type, "upsert": "true"})

    def download_file(self, bucket: str, path: str) -> bytes:
        return self.client.storage.from_(bucket).download(path)

    # --- helpers used by scripts (seed, study export) -----------------------
    def insert(self, table: str, row: dict | list[dict]) -> list[dict]:
        return self.t(table).insert(row).execute().data or []


# ---------------------------------------------------------------------------
# In-memory
# ---------------------------------------------------------------------------

class MemoryRepo:
    """Repo kept in Python dicts (tests, offline simulation)."""

    def __init__(self) -> None:
        self.patients: dict[str, dict] = {}
        self.calls: dict[str, dict] = {}
        self.recordings: dict[str, dict] = {}         # call_id -> row
        self.responses: dict[str, dict[str, str | None]] = {}
        self.baselines: dict[tuple[str, str], Baseline] = {}
        self.features: dict[str, dict] = {}
        self.assessments: dict[str, dict] = {}        # call_id -> row
        self.alerts: list[dict] = []
        self.files: dict[tuple[str, str], bytes] = {}

    # creation helpers
    def add_patient(self, **row: Any) -> dict:
        row.setdefault("id", str(uuid.uuid4()))
        row.setdefault("is_study", False)
        row.setdefault("is_demo", True)
        row.setdefault("nurse_phone", "+15550000000")
        self.patients[row["id"]] = row
        return row

    def add_call(self, **row: Any) -> dict:
        row.setdefault("id", str(uuid.uuid4()))
        row.setdefault("processing_status", "pending")
        row.setdefault("started_at", _now())
        self.calls[row["id"]] = row
        return row

    def add_recording(self, call_id: str, **row: Any) -> dict:
        row.setdefault("id", str(uuid.uuid4()))
        row["call_id"] = call_id
        self.recordings[call_id] = row
        return row

    def set_responses(self, call_id: str, responses: dict[str, str | None]) -> None:
        self.responses[call_id] = {q: responses.get(q) for q in QUESTION_KEYS}

    # Repo interface
    def reset_stuck_processing(self) -> int:
        n = 0
        for c in self.calls.values():
            if c["processing_status"] == "processing":
                c["processing_status"] = "pending"
                n += 1
        return n

    def list_pending_calls(self, limit: int = 10) -> list[dict]:
        pend = [c for c in self.calls.values() if c["processing_status"] == "pending"]
        return sorted(pend, key=lambda c: parse_ts(c["started_at"]))[:limit]

    def claim_call(self, call_id: str) -> bool:
        c = self.calls[call_id]
        if c["processing_status"] != "pending":
            return False
        c["processing_status"] = "processing"
        return True

    def get_patient(self, patient_id: str) -> dict:
        return self.patients[patient_id]

    def get_recording(self, call_id: str) -> dict | None:
        return self.recordings.get(call_id)

    def update_recording(self, recording_id: str, values: dict) -> None:
        for r in self.recordings.values():
            if r["id"] == recording_id:
                r.update(values)

    def get_responses(self, call_id: str) -> dict[str, str | None]:
        return dict(self.responses.get(call_id, {q: None for q in QUESTION_KEYS}))

    def get_baseline(self, patient_id: str, line_key: str) -> Baseline:
        return dict(self.baselines.get((patient_id, line_key), {}))

    def save_baseline(self, patient_id: str, line_key: str, baseline: Baseline) -> None:
        self.baselines[(patient_id, line_key)] = dict(baseline)

    def recent_usable_flags(self, patient_id: str, before: datetime, limit: int) -> list[list[str]]:
        rows = [a for a in self.assessments.values()
                if a["patient_id"] == patient_id and a["audio_usable"] and parse_ts(a["assessed_at"]) < before]
        rows.sort(key=lambda a: parse_ts(a["assessed_at"]), reverse=True)
        return [list(a["voice_flags"]) for a in rows[:limit]]

    def save_features(self, call_id: str, row: dict) -> None:
        self.features[call_id] = dict(row)

    def save_assessment(self, row: dict) -> None:
        self.assessments[row["call_id"]] = dict(row)

    def set_alert_sent(self, call_id: str) -> None:
        self.assessments[call_id]["alert_sent"] = True

    def set_processing_status(self, call_id: str, status: str, error: str | None = None) -> None:
        self.calls[call_id]["processing_status"] = status
        self.calls[call_id]["processing_error"] = error

    def alert_exists(self, patient_id: str, day: date) -> bool:
        return any(a["patient_id"] == patient_id and a["alert_day"] == day.isoformat() for a in self.alerts)

    def save_alert(self, row: dict) -> None:
        self.alerts.append(dict(row))

    def upload_file(self, bucket: str, path: str, data: bytes, content_type: str) -> None:
        self.files[(bucket, path)] = data

    def download_file(self, bucket: str, path: str) -> bytes:
        return self.files[(bucket, path)]
