"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { RecordingTrimmer } from "@/components/RecordingTrimmer";
import { StatusChip } from "@/components/StatusChip";
import { QUESTIONS } from "@/lib/keypad";
import { createClient } from "@/lib/supabase/browser";
import type { Level, Reason } from "@/lib/types";
import { getCallResult, registerUpload } from "../actions";

type Result = Awaited<ReturnType<typeof getCallResult>>;

export function UploadForm({ patients }: { patients: { id: string; name: string; is_study: boolean }[] }) {
  const [patientId, setPatientId] = useState(patients[0]?.id ?? "");
  const [label, setLabel] = useState("smartphone_local");
  const [digits, setDigits] = useState<Record<string, string>>({ q1_breath: "2", q2_swelling: "2", q3_pillows: "2" });
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [callId, setCallId] = useState<string | null>(null);
  const [result, setResult] = useState<Result>(null);

  useEffect(() => {
    if (!callId) return;
    let stop = false;
    const tick = async () => {
      const r = await getCallResult(callId);
      if (stop) return;
      setResult(r);
      if (r && ["pending", "processing", "none"].includes(r.processing_status)) setTimeout(tick, 3000);
    };
    tick();
    return () => {
      stop = true;
    };
  }, [callId]);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!file || !patientId) return;
    setBusy(true);
    setError("");
    setResult(null);
    setCallId(null);
    try {
      const ext = (file.name.split(".").pop() || "wav").toLowerCase().replace(/[^a-z0-9]/g, "");
      const path = `uploads/${patientId}/${crypto.randomUUID()}.${ext}`;
      const { error: upErr } = await createClient()
        .storage.from("recordings")
        .upload(path, file, { contentType: file.type || "audio/wav" });
      if (upErr) throw new Error(upErr.message);
      const res = await registerUpload({ patientId, storagePath: path, lineLabel: label, digits });
      if (res.error || !res.callId) throw new Error(res.error ?? "upload failed");
      setCallId(res.callId);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  const ra = result ? (Array.isArray(result.risk_assessments) ? result.risk_assessments[0] : result.risk_assessments) : null;
  const sf = result ? (Array.isArray(result.speech_features) ? result.speech_features[0] : result.speech_features) : null;

  return (
    <>
      <form onSubmit={onSubmit} className="card space-y-4">
        <div>
          <label htmlFor="patient" className="label">Patient</label>
          <select id="patient" className="field" value={patientId} onChange={(e) => setPatientId(e.target.value)}>
            {patients.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
                {p.is_study ? " (study)" : ""}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="label" className="label">Recording channel (separate baseline per label)</label>
          <select id="label" className="field" value={label} onChange={(e) => setLabel(e.target.value)}>
            <option value="smartphone_local">Smartphone local recording</option>
            <option value="landline">Landline (recorded file)</option>
            <option value="cell">Cell (recorded file)</option>
          </select>
        </div>
        <fieldset className="grid gap-3 sm:grid-cols-3">
          <legend className="label">Keypad answers to include</legend>
          {QUESTIONS.map((q) => (
            <div key={q.key}>
              <label htmlFor={q.key} className="text-sm">{q.short}</label>
              <select
                id={q.key}
                className="field"
                value={digits[q.key]}
                onChange={(e) => setDigits({ ...digits, [q.key]: e.target.value })}
              >
                <option value="2">2 = No</option>
                <option value="1">1 = Yes</option>
                <option value="3">3 = Not sure</option>
                <option value="">No answer</option>
              </select>
            </div>
          ))}
        </fieldset>
        <div>
          <label htmlFor="file" className="label">Audio file (trim it to the read sentence)</label>
          <RecordingTrimmer id="file" onChange={setFile} />
        </div>
        {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
        <button type="submit" className="btn-primary" disabled={busy || !file}>
          {busy ? "Uploading…" : "Upload and analyze"}
        </button>
      </form>

      {callId && (
        <section className="card" aria-live="polite">
          <h2 className="mb-2 font-bold">Result</h2>
          {!result || ["pending", "processing", "none"].includes(result.processing_status) ? (
            <p>Waiting for the worker… (is <code>python -m heartline_worker.main</code> running?)</p>
          ) : (
            <div className="space-y-2">
              {ra && <StatusChip level={ra.level as Level} />}
              {result.processing_status === "error" && <p className="text-red-700">Error: {result.processing_error}</p>}
              {sf && (
                <p className="text-sm">
                  Speech rate {Number(sf.speech_rate_wps).toFixed(2)} words/s · mean pause {Number(sf.mean_pause_s).toFixed(2)} s ·
                  pauses {sf.pause_count} · phrase {Number(sf.mean_phrase_len_s).toFixed(2)} s · SNR {Number(sf.snr_estimate).toFixed(0)} dB
                </p>
              )}
              <ul className="text-sm">
                {((ra?.reasons ?? []) as Reason[]).map((r) => (
                  <li key={r.text}>• {r.text}</li>
                ))}
              </ul>
              <Link className="font-semibold underline" href={`/patients/${patientId}`}>Open patient</Link>
            </div>
          )}
        </section>
      )}
    </>
  );
}
