import "server-only";
import twilio from "twilio";
import { env } from "./env";

export function twilioClient() {
  return twilio(env.twilioAccountSid(), env.twilioAuthToken());
}

/** Absolute public URL for a path, as Twilio sees it. */
export function publicUrl(pathAndQuery: string): string {
  return `${env.appBaseUrl()}${pathAndQuery}`;
}

/**
 * Parse the form-encoded Twilio webhook body and validate X-Twilio-Signature.
 * The signature covers the full public URL (with query string) plus POST params,
 * so we rebuild the URL from APP_BASE_URL rather than trusting proxy headers.
 * Validation is skipped only when DEMO_MODE=true.
 */
export async function readTwilioRequest(
  req: Request,
): Promise<{ ok: true; params: Record<string, string> } | { ok: false; response: Response }> {
  const form = await req.formData();
  const params: Record<string, string> = {};
  form.forEach((v, k) => {
    params[k] = typeof v === "string" ? v : "";
  });
  if (env.demoMode()) return { ok: true, params };

  const u = new URL(req.url);
  const url = publicUrl(`${u.pathname}${u.search}`);
  const signature = req.headers.get("x-twilio-signature") ?? "";
  const valid = twilio.validateRequest(env.twilioAuthToken(), signature, url, params);
  if (!valid) {
    console.warn(`[twilio] rejected request with invalid signature for ${url}`);
    return { ok: false, response: new Response("Invalid Twilio signature", { status: 403 }) };
  }
  return { ok: true, params };
}

export function twimlResponse(xml: string): Response {
  return new Response(xml, { headers: { "Content-Type": "text/xml; charset=utf-8" } });
}
