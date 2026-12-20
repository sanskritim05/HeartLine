import type { Level } from "./types";

/** Sort order for the patient list: most urgent first. */
export const LEVEL_ORDER: Record<Level | "none", number> = {
  red: 0,
  yellow: 1,
  calibrating: 2,
  green: 3,
  unusable: 4,
  none: 5,
};

/**
 * Status styling. Colors come from a fixed status palette and are always paired
 * with an icon and a text label, so color never carries meaning alone.
 */
export const LEVEL_META: Record<Level | "none", { label: string; icon: string; className: string; hint: string }> = {
  red: {
    label: "Red",
    icon: "▲",
    className: "bg-[#dc3c3d] text-white",
    hint: "Call this patient today",
  },
  yellow: {
    label: "Yellow",
    icon: "◆",
    className: "bg-[#fbb315] text-black",
    hint: "Changes worth watching",
  },
  calibrating: {
    label: "Calibrating",
    icon: "◌",
    className: "bg-slate-200 text-slate-900 ring-1 ring-inset ring-slate-400",
    hint: "Learning this patient's voice on this phone",
  },
  green: {
    label: "Green",
    icon: "●",
    className: "bg-[#0aac23] text-white",
    hint: "No meaningful change",
  },
  unusable: {
    label: "Unusable",
    icon: "✕",
    className: "bg-white text-slate-900 ring-1 ring-inset ring-slate-500",
    hint: "Recording could not be analyzed",
  },
  none: {
    label: "No calls yet",
    icon: "–",
    className: "bg-white text-slate-700 ring-1 ring-inset ring-slate-300",
    hint: "",
  },
};

export function sortByUrgency<T extends { latest_level: Level | null; last_call_at: string | null; name: string }>(
  rows: T[],
): T[] {
  return [...rows].sort((a, b) => {
    const d = LEVEL_ORDER[a.latest_level ?? "none"] - LEVEL_ORDER[b.latest_level ?? "none"];
    if (d !== 0) return d;
    const ta = a.last_call_at ? Date.parse(a.last_call_at) : 0;
    const tb = b.last_call_at ? Date.parse(b.last_call_at) : 0;
    if (ta !== tb) return tb - ta;
    return a.name.localeCompare(b.name);
  });
}

export const FEATURE_META: Record<string, { label: string; unit: string; worse: "up" | "down"; digits: number }> = {
  mean_pause_s: { label: "Mean pause", unit: "s", worse: "up", digits: 2 },
  pause_ratio: { label: "Pause ratio", unit: "", worse: "up", digits: 2 },
  speech_rate_wps: { label: "Speech rate", unit: "words/s", worse: "down", digits: 2 },
  mean_phrase_len_s: { label: "Phrase length (words per breath)", unit: "s", worse: "down", digits: 2 },
};
