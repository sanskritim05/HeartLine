import { NextResponse } from "next/server";
import { startOutboundCall } from "@/lib/calls";
import { env } from "@/lib/env";
import { createAdminClient } from "@/lib/supabase/admin";
import type { Patient } from "@/lib/types";

export const maxDuration = 60;

/** Start of "today" in the program's timezone, as a UTC ISO string. */
function startOfLocalDayIso(tz: string): string {
  const now = new Date();
  const local = new Date(now.toLocaleString("en-US", { timeZone: tz }));
  const offsetMs = now.getTime() - local.getTime();
  local.setHours(0, 0, 0, 0);
  return new Date(local.getTime() + offsetMs).toISOString();
}

/**
 * Vercel Cron entry point (see vercel.json). Calls every active, non-demo,
 * non-study patient who has not already completed a call today.
 * Vercel sends `Authorization: Bearer $CRON_SECRET`.
 */
export async function GET(req: Request) {
  const secret = env.cronSecret();
  if (!secret || req.headers.get("authorization") !== `Bearer ${secret}`) {
    return NextResponse.json({ error: "unauthorized" }, { status: 401 });
  }
  const admin = createAdminClient();
  const { data: patients, error } = await admin
    .from("patients")
    .select("*")
    .eq("active", true)
    .eq("is_demo", false)
    .eq("is_study", false);
  if (error) return NextResponse.json({ error: error.message }, { status: 500 });

  const since = startOfLocalDayIso(env.timezone());
  const results: { patientId: string; ok: boolean; detail: string }[] = [];
  for (const p of (patients ?? []) as Patient[]) {
    const { count } = await admin
      .from("calls")
      .select("id", { count: "exact", head: true })
      .eq("patient_id", p.id)
      .gte("started_at", since)
      .in("processing_status", ["pending", "processing", "processed"]);
    if ((count ?? 0) > 0) {
      results.push({ patientId: p.id, ok: true, detail: "already checked in today" });
      continue;
    }
    try {
      const r = await startOutboundCall(admin, p);
      results.push({ patientId: p.id, ok: true, detail: r.sid });
    } catch (e) {
      results.push({ patientId: p.id, ok: false, detail: e instanceof Error ? e.message : String(e) });
    }
  }
  console.info(`[cron] daily calls`, results);
  return NextResponse.json({ ran_at: new Date().toISOString(), results });
}
