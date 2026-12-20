import { createAdminClient } from "@/lib/supabase/admin";
import { readTwilioRequest } from "@/lib/twilio";

const FINAL = new Set(["completed", "busy", "no-answer", "failed", "canceled"]);

/**
 * Twilio call statusCallback (final status). Records the outcome and, if the
 * patient answered at least one question, queues the call so keypad answers
 * are scored even if they hung up before the reading task. The worker waits a
 * short grace period for a late recording callback.
 * Also configure it as the phone number's "Call status changes" webhook for inbound calls.
 */
export async function POST(req: Request) {
  const tw = await readTwilioRequest(req);
  if (!tw.ok) return tw.response;
  const p = tw.params;
  const admin = createAdminClient();
  const callId = new URL(req.url).searchParams.get("callId");

  const query = admin.from("calls").select("id, processing_status");
  const { data: call } = callId
    ? await query.eq("id", callId).maybeSingle()
    : await query.eq("twilio_call_sid", p.CallSid ?? "").maybeSingle();
  if (!call) return new Response(null, { status: 204 });

  const status = p.CallStatus ?? "unknown";
  const update: Record<string, unknown> = { status };
  if (FINAL.has(status)) update.ended_at = new Date().toISOString();
  await admin.from("calls").update(update).eq("id", call.id);

  if (FINAL.has(status) && call.processing_status === "none") {
    const { count } = await admin
      .from("responses")
      .select("id", { count: "exact", head: true })
      .eq("call_id", call.id);
    if ((count ?? 0) > 0) {
      await admin.from("calls").update({ processing_status: "pending" }).eq("id", call.id).eq("processing_status", "none");
    }
  }
  return new Response(null, { status: 204 });
}
