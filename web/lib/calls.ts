import "server-only";
import type { SupabaseClient } from "@supabase/supabase-js";
import { normalizePhone } from "./phone";
import { publicUrl, twilioClient } from "./twilio";
import { env } from "./env";
import type { Patient } from "./types";

/**
 * Create a call row, then place the outbound Twilio call that runs the TwiML flow.
 * Used by the "Call now" button and the daily cron. Uses the service-role client.
 * Twilio TRIAL accounts can only call verified numbers.
 */
export async function startOutboundCall(admin: SupabaseClient, patient: Patient): Promise<{ callId: string; sid: string }> {
  if (!patient.phone_number) throw new Error("This patient has no phone number (study volunteer).");
  const lineKey = normalizePhone(patient.phone_number);
  const { data: call, error } = await admin
    .from("calls")
    .insert({
      patient_id: patient.id,
      direction: "outbound",
      caller_number: patient.phone_number,
      line_key: lineKey,
      status: "initiated",
    })
    .select("id")
    .single();
  if (error || !call) throw new Error(`could not create call row: ${error?.message}`);

  try {
    const tw = await twilioClient().calls.create({
      to: patient.phone_number,
      from: env.twilioPhoneNumber(),
      url: publicUrl(`/api/twilio/voice?callId=${call.id}`),
      method: "POST",
      statusCallback: publicUrl(`/api/twilio/status?callId=${call.id}`),
      statusCallbackMethod: "POST",
      statusCallbackEvent: ["completed"],
      timeout: 30,
    });
    await admin.from("calls").update({ twilio_call_sid: tw.sid }).eq("id", call.id);
    return { callId: call.id, sid: tw.sid };
  } catch (e) {
    const msg = e instanceof Error ? e.message : String(e);
    await admin.from("calls").update({ status: "failed", processing_error: msg.slice(0, 500) }).eq("id", call.id);
    throw e;
  }
}

/** Find an active patient by any of their phone numbers (for inbound calls). */
export async function findPatientByPhone(admin: SupabaseClient, raw: string): Promise<Patient | null> {
  const n = normalizePhone(raw);
  const { data } = await admin
    .from("patients")
    .select("*")
    .eq("active", true)
    .or(`phone_number.eq.${n},alt_phone_numbers.cs.{${n}}`)
    .limit(1);
  return (data?.[0] as Patient | undefined) ?? null;
}
