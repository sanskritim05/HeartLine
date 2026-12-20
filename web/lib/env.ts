import "server-only";

function required(name: string): string {
  const v = process.env[name];
  if (!v) throw new Error(`Missing environment variable ${name} (see .env.example)`);
  return v;
}

/** Literal names so Next.js can inline NEXT_PUBLIC_ values. */
export function publicKey(): string {
  return process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY || process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY || "";
}

export const env = {
  supabaseUrl: () => required("NEXT_PUBLIC_SUPABASE_URL"),
  /** Publishable key (sb_publishable_...) or legacy anon key. Public; RLS protects data. */
  supabaseAnonKey: () => publicKey() || required("NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY"),
  /** Secret key (sb_secret_...) or legacy service_role key. SERVER ONLY. */
  supabaseServiceKey: () => process.env.SUPABASE_SECRET_KEY || required("SUPABASE_SERVICE_ROLE_KEY"),
  twilioAccountSid: () => required("TWILIO_ACCOUNT_SID"),
  twilioAuthToken: () => required("TWILIO_AUTH_TOKEN"),
  twilioPhoneNumber: () => required("TWILIO_PHONE_NUMBER"),
  /** Public https base URL Twilio uses to reach this app (no trailing slash). */
  appBaseUrl: () => required("APP_BASE_URL").replace(/\/$/, ""),
  cronSecret: () => process.env.CRON_SECRET ?? "",
  demoMode: () => process.env.DEMO_MODE === "true",
  timezone: () => process.env.HEARTLINE_TIMEZONE ?? "America/New_York",
};
