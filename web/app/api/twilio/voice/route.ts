import { findPatientByPhone } from "@/lib/calls";
import { env } from "@/lib/env";
import { firstName, normalizePhone } from "@/lib/phone";
import { createAdminClient } from "@/lib/supabase/admin";
import { readTwilioRequest, twimlResponse } from "@/lib/twilio";
import { greetingTwiml, unknownCallerTwiml } from "@/lib/twiml";

/**
 * Call entry point (Twilio "A call comes in" webhook AND outbound call url).
 *   outbound: ?callId=<id> created by /api/calls/start
 *   inbound:  no callId -> look the caller up by phone number
 */
export async function POST(req: Request) {
  const tw = await readTwilioRequest(req);
  if (!tw.ok) return tw.response;
  const { params } = tw;
  const admin = createAdminClient();
  const callId = new URL(req.url).searchParams.get("callId");
  const base = env.appBaseUrl();

  if (callId) {
    const { data: call } = await admin.from("calls").select("id, patients(name)").eq("id", callId).single();
    if (!call) return twimlResponse(unknownCallerTwiml());
    await admin.from("calls").update({ twilio_call_sid: params.CallSid, status: "in-progress" }).eq("id", callId);
    const patient = call.patients as unknown as { name: string } | null;
    return twimlResponse(greetingTwiml(base, callId, firstName(patient?.name ?? "")));
  }

  // Inbound call
  const from = params.From ?? "";
  const patient = await findPatientByPhone(admin, from);
  if (!patient) {
    console.info(`[voice] inbound call from unknown number`);
    return twimlResponse(unknownCallerTwiml());
  }
  const { data: created, error } = await admin
    .from("calls")
    .insert({
      patient_id: patient.id,
      direction: "inbound",
      caller_number: from,
      line_key: normalizePhone(from),
      twilio_call_sid: params.CallSid,
      status: "in-progress",
    })
    .select("id")
    .single();
  if (error || !created) {
    console.error("[voice] could not create inbound call", error);
    return twimlResponse(unknownCallerTwiml());
  }
  return twimlResponse(greetingTwiml(base, created.id, firstName(patient.name)));
}
