import { env } from "@/lib/env";
import { QUESTIONS, parseDigit } from "@/lib/keypad";
import { firstName } from "@/lib/phone";
import { createAdminClient } from "@/lib/supabase/admin";
import { readTwilioRequest, twimlResponse } from "@/lib/twilio";
import { answerTwiml, askTwiml, closingTwiml, readingTwiml } from "@/lib/twiml";

/** Call flow steps: ask | answer | reading | done. */
export async function POST(req: Request, ctx: RouteContext<"/api/twilio/voice/[step]">) {
  const tw = await readTwilioRequest(req);
  if (!tw.ok) return tw.response;
  const { step } = await ctx.params;
  const sp = new URL(req.url).searchParams;
  const callId = sp.get("callId") ?? "";
  const q = Math.max(0, Math.min(QUESTIONS.length - 1, Number(sp.get("q") ?? 0)));
  const attempt = Math.max(1, Number(sp.get("attempt") ?? 1));
  const base = env.appBaseUrl();

  switch (step) {
    case "ask":
      return twimlResponse(askTwiml(base, callId, q, attempt));

    case "answer": {
      const digit = tw.params.Digits ?? "";
      const parsed = parseDigit(digit);
      if (parsed) {
        const { error } = await createAdminClient()
          .from("responses")
          .upsert(
            { call_id: callId, question_key: QUESTIONS[q].key, digit, parsed_value: parsed },
            { onConflict: "call_id,question_key" },
          );
        if (error) console.error("[voice] saving response failed", error);
      }
      return twimlResponse(answerTwiml(base, callId, q, attempt, parsed !== null));
    }

    case "reading":
      return twimlResponse(readingTwiml(base, callId));

    case "done": {
      const { data } = await createAdminClient().from("calls").select("patients(name)").eq("id", callId).single();
      const patient = data?.patients as unknown as { name: string } | null;
      return twimlResponse(closingTwiml(firstName(patient?.name ?? "")));
    }

    default:
      return new Response("Unknown step", { status: 404 });
  }
}
