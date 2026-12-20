import "server-only";
import { redirect } from "next/navigation";
import { createClient } from "./supabase/server";

/**
 * Data-access-layer guard for dashboard pages and server actions.
 * Requires a signed-in user who is listed in public.nurses.
 */
export async function requireNurse() {
  const supabase = await createClient();
  const {
    data: { user },
  } = await supabase.auth.getUser();
  if (!user) redirect("/login");
  const { data: nurse } = await supabase.from("nurses").select("user_id, display_name").eq("user_id", user.id).maybeSingle();
  if (!nurse) redirect("/login?error=not_a_nurse");
  return { supabase, user, nurse };
}

/** Same check for route handlers: returns null instead of redirecting. */
export async function getNurseOrNull() {
  const supabase = await createClient();
  const {
    data: { user },
  } = await supabase.auth.getUser();
  if (!user) return null;
  const { data: nurse } = await supabase.from("nurses").select("user_id").eq("user_id", user.id).maybeSingle();
  return nurse ? { supabase, user } : null;
}
