/**
 * Normalize a phone number to E.164-ish form used as the line key.
 * Mirrors worker/heartline_worker/baseline.py:line_key_for.
 *   "+1 (410) 555-1234" -> "+14105551234"; "4105551234" -> "+14105551234"
 */
export function normalizePhone(raw: string | null | undefined): string {
  if (!raw) return "unknown";
  if (raw.startsWith("upload:")) return raw;
  let digits = raw.replace(/\D/g, "");
  if (digits.length === 10) digits = "1" + digits;
  return digits ? "+" + digits : raw.trim();
}

export function isE164(raw: string): boolean {
  return /^\+[1-9]\d{7,14}$/.test(raw);
}

/** Human-friendly label for a line key. */
export function lineLabel(lineKey: string | null): string {
  if (!lineKey) return "no phone on file";
  if (lineKey.startsWith("upload:")) return `Upload (${lineKey.slice(7).replace("_", " ")})`;
  const m = lineKey.match(/^\+1(\d{3})(\d{3})(\d{4})/);
  return m ? `(${m[1]}) ${m[2]}-${m[3]}` : lineKey;
}

export function firstName(name: string): string {
  return (name || "there").trim().split(/\s+/)[0];
}
