"use client";
import { useState } from "react";
import { RecordingTrimmer } from "@/components/RecordingTrimmer";
import { createClient } from "@/lib/supabase/browser";
import { checkStudySession, logStudySession, type FormState, type StudySessionInput } from "../actions";

interface CallOpt {
  id: string;
  patient_id: string;
  started_at: string;
  direction: string;
  line_key: string;
  processing_status: string;
}

const DEVICE_HINT: Record<string, string> = {
  landline: "e.g. cordless landline → coordinator iPhone call recording",
  cell: "e.g. Android cell call → coordinator iPhone call recording",
  smartphone_local: "e.g. volunteer iPhone Voice Memos",
};

/**
 * Log one study session. Default: upload a recording (a phone call recorded on the
 * coordinator's phone, or the volunteer's voice memo), trimmed to the read sentence.
 * Alternative: pick a call that came through HeartLine's own phone line.
 */
export function LogSessionForm({ participants, calls }: { participants: { id: string; name: string }[]; calls: CallOpt[] }) {
  const [pid, setPid] = useState(participants[0]?.id ?? "");
  const [day, setDay] = useState("1");
  const [state, setState] = useState("rest");
  const [channel, setChannel] = useState("landline");
  const [source, setSource] = useState<"upload" | "call">("upload");
  const [file, setFile] = useState<File | null>(null);
  const [callId, setCallId] = useState("");
  const [device, setDevice] = useState("");
  const [borg, setBorg] = useState("");
  const [secs, setSecs] = useState("");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<FormState>({});
  const [trimKey, setTrimKey] = useState(0);
  const participant = participants.find((p) => p.id === pid);
  const myCalls = calls.filter((c) => c.patient_id === pid && c.direction !== "upload");

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setResult({});
    const input: StudySessionInput = {
      patientId: pid,
      participantCode: participant?.name ?? "",
      sessionDay: Number(day),
      channel,
      state,
      device,
      notes,
      borg: borg === "" ? null : Number(borg),
      secsAfterExertion: secs === "" ? null : Number(secs),
    };
    if (source === "upload" && !file) return setResult({ error: "Choose the recording file first." });
    if (source === "call" && !callId) return setResult({ error: "Choose the HeartLine call." });
    setBusy(true);
    try {
      // Check for mistakes (e.g. already logged) before uploading anything.
      const check = await checkStudySession(input);
      if (check.error) return setResult(check);
      if (source === "upload" && file) {
        const ext = (file.name.split(".").pop() || "wav").toLowerCase().replace(/[^a-z0-9]/g, "");
        const path = `uploads/${pid}/${crypto.randomUUID()}.${ext}`;
        const { error } = await createClient()
          .storage.from("recordings")
          .upload(path, file, { contentType: file.type || "audio/wav" });
        if (error) return setResult({ error: `Upload failed: ${error.message}` });
        input.storagePath = path;
      } else {
        input.callId = callId;
      }
      const res = await logStudySession(input);
      setResult(res);
      if (res.ok) {
        // Ready for the next recording: keep volunteer/day/state, clear the per-recording fields.
        setFile(null);
        setCallId("");
        setBorg("");
        setSecs("");
        setNotes("");
        setTrimKey((k) => k + 1);
      }
    } catch (err) {
      setResult({ error: err instanceof Error ? err.message : String(err) });
    } finally {
      setBusy(false);
    }
  }

  if (participants.length === 0) {
    return (
      <p className="card text-slate-700">
        Enroll each volunteer first with <strong>Add volunteer</strong> above (participant code only, e.g. P01).
      </p>
    );
  }

  return (
    <form onSubmit={onSubmit} className="card grid gap-4 md:grid-cols-3">
      <h2 className="font-bold md:col-span-3">Log a recording</h2>
      <div>
        <label className="label" htmlFor="pid">Volunteer</label>
        <select id="pid" className="field" value={pid} onChange={(e) => setPid(e.target.value)}>
          {participants.map((p) => (
            <option key={p.id} value={p.id}>{p.name}</option>
          ))}
        </select>
      </div>
      <div>
        <label className="label" htmlFor="session_day">Session day</label>
        <input id="session_day" type="number" min={1} value={day} onChange={(e) => setDay(e.target.value)} className="field" />
      </div>
      <div>
        <label className="label" htmlFor="state">State</label>
        <select id="state" className="field" value={state} onChange={(e) => setState(e.target.value)}>
          <option value="rest">Rest</option>
          <option value="exertion">After ~2 min stair climbing</option>
        </select>
      </div>
      <div>
        <label className="label" htmlFor="channel">Channel</label>
        <select id="channel" className="field" value={channel} onChange={(e) => setChannel(e.target.value)}>
          <option value="landline">Landline / basic phone call</option>
          <option value="cell">Cell phone call</option>
          <option value="smartphone_local">Smartphone voice memo</option>
        </select>
      </div>
      <fieldset className="md:col-span-2">
        <legend className="label">Recording source</legend>
        <div className="flex flex-wrap gap-4 pt-1 text-sm">
          <label className="flex items-center gap-2">
            <input type="radio" name="source" checked={source === "upload"} onChange={() => setSource("upload")} />
            Upload a recording file (call recording or voice memo)
          </label>
          <label className="flex items-center gap-2">
            <input type="radio" name="source" checked={source === "call"} onChange={() => setSource("call")} />
            A call through HeartLine&apos;s phone line
          </label>
        </div>
      </fieldset>
      <div className="md:col-span-3">
        {source === "upload" ? (
          <>
            <label className="label" htmlFor="sfile">Recording file</label>
            <RecordingTrimmer key={trimKey} id="sfile" onChange={setFile} />
          </>
        ) : (
          <>
            <label className="label" htmlFor="call_id">Call</label>
            <select id="call_id" className="field" value={callId} onChange={(e) => setCallId(e.target.value)}>
              <option value="">{myCalls.length ? "Choose the call…" : "No HeartLine calls for this volunteer"}</option>
              {myCalls.map((c) => (
                <option key={c.id} value={c.id}>
                  {new Date(c.started_at).toLocaleString()} · {c.direction} · {c.processing_status}
                </option>
              ))}
            </select>
          </>
        )}
      </div>
      <div>
        <label className="label" htmlFor="device">Device</label>
        <input id="device" className="field" value={device} placeholder={DEVICE_HINT[channel]} onChange={(e) => setDevice(e.target.value)} />
      </div>
      <div>
        <label className="label" htmlFor="borg">Breathlessness, Borg 0–10</label>
        <input id="borg" type="number" min={0} max={10} value={borg} onChange={(e) => setBorg(e.target.value)} className="field" />
      </div>
      <div>
        <label className="label" htmlFor="secs">Seconds after stairs (exertion only)</label>
        <input id="secs" type="number" min={0} value={secs} disabled={state !== "exertion"} onChange={(e) => setSecs(e.target.value)} className="field" />
      </div>
      <div className="md:col-span-3">
        <label className="label" htmlFor="notes">Notes (no personal information)</label>
        <input id="notes" className="field" value={notes} onChange={(e) => setNotes(e.target.value)} />
      </div>
      <div className="flex items-center gap-3 md:col-span-3">
        <button className="btn-primary" type="submit" disabled={busy}>{busy ? "Saving…" : "Log recording"}</button>
        {result.error && <span role="alert" className="text-sm text-red-700">{result.error}</span>}
        {result.ok && <span role="status" className="text-sm text-green-800">{result.ok} Features appear below once the worker has processed it.</span>}
      </div>
    </form>
  );
}
