"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";

/** Places an outbound check-in call via POST /api/calls/start/{patientId}. */
export function CallNowButton({ patientId, disabled }: { patientId: string; disabled?: boolean }) {
  const router = useRouter();
  const [state, setState] = useState<"idle" | "calling" | "ok" | "error">("idle");
  const [msg, setMsg] = useState("");

  async function onClick() {
    setState("calling");
    setMsg("");
    const res = await fetch(`/api/calls/start/${patientId}`, { method: "POST" });
    const body = await res.json().catch(() => ({}));
    if (res.ok) {
      setState("ok");
      setMsg("Calling now. Results appear after the call and processing.");
      router.refresh();
    } else {
      setState("error");
      setMsg(body.error ?? `Failed (${res.status})`);
    }
  }

  return (
    <div className="flex flex-col gap-1">
      <button type="button" className="btn-primary" onClick={onClick} disabled={disabled || state === "calling"}>
        <span aria-hidden="true">📞</span> {state === "calling" ? "Calling…" : "Call now"}
      </button>
      {msg && (
        <p role="status" className={`text-sm ${state === "error" ? "text-red-700" : "text-slate-700"}`}>
          {msg}
        </p>
      )}
    </div>
  );
}
