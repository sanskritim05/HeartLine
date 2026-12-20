import { createAdminClient } from "@/lib/supabase/admin";
import { readTwilioRequest } from "@/lib/twilio";

/**
 * Twilio recordingStatusCallback. Stores the recording URL and queues the call
 * for the Python worker (processing_status = 'pending'). The worker downloads
 * the audio with Twilio credentials and archives it to Supabase Storage.
 */
export async function POST(req: Request) {
  const tw = await readTwilioRequest(req);
  if (!tw.ok) return tw.response;
  const p = tw.params;
  const callId = new URL(req.url).searchParams.get("callId");
  if (!callId) return new Response("missing callId", { status: 400 });
  if (p.RecordingStatus && p.RecordingStatus !== "completed") return new Response(null, { status: 204 });

  const admin = createAdminClient();
  const { error } = await admin.from("recordings").upsert(
    {
      call_id: callId,
      task: "reading",
      twilio_recording_sid: p.RecordingSid,
      twilio_recording_url: p.RecordingUrl,
      duration_s: p.RecordingDuration ? Number(p.RecordingDuration) : null,
    },
    { onConflict: "call_id,task" },
  );
  if (error) {
    console.error("[recording] upsert failed", error);
    return new Response("db error", { status: 500 }); // Twilio will retry
  }
  // Re-queue unless already processed with audio.
  await admin
    .from("calls")
    .update({ processing_status: "pending" })
    .eq("id", callId)
    .in("processing_status", ["none", "pending", "unusable"]);
  return new Response(null, { status: 204 });
}
