import { NextResponse } from "next/server";
import { getNurseOrNull } from "@/lib/auth";
import { startOutboundCall } from "@/lib/calls";
import { env } from "@/lib/env";
import { createAdminClient } from "@/lib/supabase/admin";
import type { Patient } from "@/lib/types";

/**
 * POST /api/calls/start/{patientId}: place an outbound check-in call now.
 * Allowed for a signed-in nurse ("Call now" button) or with `Authorization: Bearer $CRON_SECRET`.
 */
export async function POST(req: Request, ctx: RouteContext<"/api/calls/start/[patientId]">) {
  const secret = env.cronSecret();
  const bearerOk = secret !== "" && req.headers.get("authorization") === `Bearer ${secret}`;
  if (!bearerOk && !(await getNurseOrNull())) {
    return NextResponse.json({ error: "unauthorized" }, { status: 401 });
  }
  const { patientId } = await ctx.params;
  const admin = createAdminClient();
  const { data: patient } = await admin.from("patients").select("*").eq("id", patientId).maybeSingle();
  if (!patient) return NextResponse.json({ error: "patient not found" }, { status: 404 });
  if (!patient.active) return NextResponse.json({ error: "patient is not active" }, { status: 409 });
  if (!patient.phone_number) return NextResponse.json({ error: "patient has no phone number" }, { status: 409 });

  try {
    const res = await startOutboundCall(admin, patient as Patient);
    return NextResponse.json({ ok: true, ...res });
  } catch (e) {
    const msg = e instanceof Error ? e.message : String(e);
    console.error("[calls/start] failed", msg);
    return NextResponse.json({ error: msg }, { status: 502 });
  }
}
