import { LEVEL_META } from "@/lib/status";
import type { Level } from "@/lib/types";

export function StatusChip({ level, size = "md" }: { level: Level | null; size?: "sm" | "md" }) {
  const meta = LEVEL_META[level ?? "none"];
  const pad = size === "sm" ? "px-2 py-0.5 text-xs" : "px-2.5 py-1 text-sm";
  return (
    <span
      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full font-semibold ${pad} ${meta.className}`}
      title={meta.hint}
    >
      <span aria-hidden="true">{meta.icon}</span>
      {meta.label}
    </span>
  );
}
