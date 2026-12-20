"use server";
import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { requireNurse } from "@/lib/auth";
import { parseDigit, QUESTIONS } from "@/lib/keypad";
import { isE164, normalizePhone } from "@/lib/phone";

/** "Mark contacted": acknowledge all open alerts for the patient. */
export async function markContacted(patientId: string) {
  const { supabase, user } = await requireNurse();
  await supabase
    .from("alerts")
    .update({ acknowledged_at: new Date().toISOString(), acknowledged_by: user.id })
    .eq("patient_id", patientId)
    .is("acknowledged_at", null);
  revalidatePath(`/patients/${patientId}`);
  revalidatePath("/");
}

export type FormState = { error?: string; ok?: string };

export async function addPatient(_prev: FormState, formData: FormData): Promise<FormState> {
  const { supabase } = await requireNurse();
  const name = String(formData.get("name") ?? "").trim();
  const isStudy = formData.get("is_study") === "on";
  const rawPhone = String(formData.get("phone_number") ?? "").trim();
  const rawNurse = String(formData.get("nurse_phone") ?? "").trim();
  const phone = rawPhone ? normalizePhone(rawPhone) : null;
  const nurse = rawNurse ? normalizePhone(rawNurse) : null;
  const alt = String(formData.get("alt_phone_numbers") ?? "")
    .split(/[,\n]/)
    .map((s) => s.trim())
    .filter(Boolean)
    .map(normalizePhone);
  if (!name) return { error: "Name is required." };
  // Study volunteers are recorded by the coordinator and never called, so their phones are optional.
  if ((phone || !isStudy) && !isE164(phone ?? "")) return { error: "Patient phone must be a valid number, e.g. +14105551234." };
  if ((nurse || !isStudy) && !isE164(nurse ?? "")) return { error: "Nurse phone must be a valid number, e.g. +14105551234." };
  if (alt.some((a) => !isE164(a))) return { error: "Each alternate phone must be a valid number." };

  const { data, error } = await supabase
    .from("patients")
    .insert({
      name,
      phone_number: phone,
      alt_phone_numbers: alt,
      nurse_phone: nurse,
      discharge_date: String(formData.get("discharge_date") ?? "") || null,
      is_study: isStudy,
      is_demo: formData.get("is_demo") === "on",
    })
    .select("id")
    .single();
  if (error) return { error: friendlyPatientError(error.message) };
  revalidatePath("/");
  redirect(`/patients/${data.id}`);
}

type Supa = Awaited<ReturnType<typeof requireNurse>>["supabase"];

function friendlyPatientError(msg: string): string {
  if (msg.includes("patients_study_code_idx")) return "That participant code is already enrolled.";
  if (msg.includes("duplicate")) return "That phone number is already enrolled.";
  if (msg.includes("phone_number") && msg.includes("null"))
    return "Run supabase/migrations/0004_study_volunteers.sql in the Supabase SQL Editor first (it lets study volunteers skip phone numbers).";
  return msg;
}

/**
 * The browser has already uploaded the file to Storage (uploads/...). Create an 'upload' call
 * + recording (+ optional keypad answers), then queue it for the worker.
 */
async function createUploadCall(
  supabase: Supa,
  input: { patientId: string; storagePath: string; lineLabel: string; digits: Record<string, string> },
): Promise<{ callId?: string; error?: string }> {
  if (!input.storagePath.startsWith("uploads/")) return { error: "invalid storage path" };
  const label = input.lineLabel.replace(/[^a-z0-9_]/gi, "") || "smartphone_local";
  const { data: call, error } = await supabase
    .from("calls")
    .insert({
      patient_id: input.patientId,
      direction: "upload",
      line_key: `upload:${label}`,
      caller_number: null,
      status: "completed",
      ended_at: new Date().toISOString(),
      processing_status: "none",
    })
    .select("id")
    .single();
  if (error || !call) return { error: error?.message ?? "could not create call" };

  const responses = QUESTIONS.map((q) => ({ q, d: input.digits[q.key] ?? "" }))
    .filter(({ d }) => parseDigit(d) !== null)
    .map(({ q, d }) => ({ call_id: call.id, question_key: q.key, digit: d, parsed_value: parseDigit(d) }));
  if (responses.length) await supabase.from("responses").insert(responses);

  const { error: recErr } = await supabase
    .from("recordings")
    .insert({ call_id: call.id, task: "reading", storage_path: input.storagePath });
  if (recErr) return { error: recErr.message };

  // Queue for the worker only now that the recording row exists (avoids a race).
  const { error: qErr } = await supabase.from("calls").update({ processing_status: "pending" }).eq("id", call.id);
  if (qErr) return { error: qErr.message };
  return { callId: call.id };
}

/** Demo upload page. */
export async function registerUpload(input: {
  patientId: string;
  storagePath: string;
  lineLabel: string;
  digits: Record<string, string>;
}): Promise<{ callId?: string; error?: string }> {
  const { supabase } = await requireNurse();
  return createUploadCall(supabase, input);
}

export async function getCallResult(callId: string) {
  const { supabase } = await requireNurse();
  const { data } = await supabase
    .from("calls")
    .select("id, processing_status, processing_error, risk_assessments(level, score, reasons), speech_features(*)")
    .eq("id", callId)
    .single();
  return data;
}

const CHANNELS = ["landline", "cell", "smartphone_local"];

export interface StudySessionInput {
  patientId: string;
  participantCode: string;
  sessionDay: number;
  channel: string;
  state: string;
  /** Either an existing HeartLine call ... */
  callId?: string;
  /** ... or a recording the browser already uploaded to Storage (uploads/...). */
  storagePath?: string;
  device?: string;
  secsAfterExertion?: number | null;
  borg?: number | null;
  notes?: string;
}

/** Validate a study session without writing anything (lets the browser check before uploading). */
export async function checkStudySession(input: StudySessionInput): Promise<FormState> {
  const { supabase } = await requireNurse();
  return validateSession(supabase, input);
}

async function validateSession(supabase: Supa, input: StudySessionInput): Promise<FormState> {
  const code = input.participantCode.trim().toUpperCase();
  if (!/^P\d{2,3}$/.test(code)) return { error: "Participant code must look like P01." };
  if (!Number.isInteger(input.sessionDay) || input.sessionDay < 1) return { error: "Session day must be 1 or more." };
  if (!CHANNELS.includes(input.channel)) return { error: "Choose a channel." };
  if (!["rest", "exertion"].includes(input.state)) return { error: "Choose rest or exertion." };
  if (input.borg != null && (!Number.isInteger(input.borg) || input.borg < 0 || input.borg > 10))
    return { error: "Borg rating must be a whole number from 0 to 10." };
  const { data: dup } = await supabase
    .from("study_sessions")
    .select("id")
    .eq("participant_code", code)
    .eq("session_day", input.sessionDay)
    .eq("channel", input.channel)
    .eq("state", input.state)
    .maybeSingle();
  if (dup) return { error: `${code} day ${input.sessionDay} ${input.channel} ${input.state} is already logged.` };
  return {};
}

export async function logStudySession(input: StudySessionInput): Promise<FormState> {
  const { supabase } = await requireNurse();
  const check = await validateSession(supabase, input);
  if (check.error) return check;
  if (!input.callId && !input.storagePath) return { error: "Choose a recording file (or a HeartLine call)." };

  let callId = input.callId || null;
  if (!callId && input.storagePath) {
    const up = await createUploadCall(supabase, {
      patientId: input.patientId,
      storagePath: input.storagePath,
      lineLabel: input.channel, // separate per-channel baseline label
      digits: {},
    });
    if (up.error || !up.callId) return { error: up.error ?? "could not register the recording" };
    callId = up.callId;
  }

  const code = input.participantCode.trim().toUpperCase();
  const { error } = await supabase.from("study_sessions").insert({
    participant_code: code,
    session_day: input.sessionDay,
    channel: input.channel,
    state: input.state,
    call_id: callId,
    upload_path: input.storagePath || null,
    device: input.device?.trim() || null,
    secs_after_exertion: input.state === "exertion" ? (input.secsAfterExertion ?? null) : null,
    borg_breathlessness: input.borg ?? null,
    notes: input.notes?.trim() || null,
  });
  if (error) return { error: error.message };
  revalidatePath("/study");
  return { ok: `Logged ${code} day ${input.sessionDay} ${input.channel.replace("_", " ")} ${input.state}.` };
}

/** Enroll a study volunteer by participant code only (no name, no phone numbers). */
export async function addStudyVolunteer(_prev: FormState, formData: FormData): Promise<FormState> {
  const { supabase } = await requireNurse();
  const code = String(formData.get("participant_code") ?? "").trim().toUpperCase();
  if (!/^P\d{2,3}$/.test(code)) return { error: "Participant code must look like P01 (never a real name)." };
  const { error } = await supabase
    .from("patients")
    .insert({ name: code, phone_number: null, nurse_phone: null, is_study: true });
  if (error) return { error: friendlyPatientError(error.message) };
  revalidatePath("/study");
  return { ok: `Enrolled ${code}.` };
}
