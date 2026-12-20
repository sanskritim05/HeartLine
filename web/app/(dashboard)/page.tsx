import Link from "next/link";
import { AutoRefresh } from "@/components/AutoRefresh";
import { StatusChip } from "@/components/StatusChip";
import { requireNurse } from "@/lib/auth";
import { lineLabel } from "@/lib/phone";
import { sortByUrgency } from "@/lib/status";
import type { PatientOverview } from "@/lib/types";

function ago(iso: string | null): string {
  if (!iso) return "never";
  const mins = Math.round((Date.now() - Date.parse(iso)) / 60000);
  if (mins < 60) return `${mins} min ago`;
  const h = Math.round(mins / 60);
  if (h < 36) return `${h} h ago`;
  return `${Math.round(h / 24)} days ago`;
}

export default async function PatientListPage() {
  const { supabase } = await requireNurse();
  const { data, error } = await supabase.from("patient_overview").select("*").eq("active", true);
  const patients = sortByUrgency((data ?? []) as PatientOverview[]);
  const study = patients.filter((p) => p.is_study);
  const monitored = patients.filter((p) => !p.is_study);
  const counts = monitored.reduce<Record<string, number>>((acc, p) => {
    const k = p.latest_level ?? "none";
    acc[k] = (acc[k] ?? 0) + 1;
    return acc;
  }, {});

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h1 className="text-2xl font-bold">Patients</h1>
          <p className="text-slate-700">
            Most urgent first. {counts.red ?? 0} red · {counts.yellow ?? 0} yellow · {counts.calibrating ?? 0} calibrating ·{" "}
            {counts.green ?? 0} green
          </p>
        </div>
        <AutoRefresh seconds={30} />
      </div>
      {error && <p role="alert" className="text-red-700">Could not load patients: {error.message}</p>}
      <PatientTable rows={monitored} />
      {study.length > 0 && (
        <>
          <h2 className="pt-4 text-lg font-bold">Study volunteers (no alerts)</h2>
          <PatientTable rows={study} />
        </>
      )}
    </div>
  );
}

function PatientTable({ rows }: { rows: PatientOverview[] }) {
  if (rows.length === 0) {
    return (
      <p className="card text-slate-700">
        No patients yet. <Link className="font-semibold underline" href="/patients/new">Add a patient</Link> or run{" "}
        <code>python scripts/seed_demo.py</code>.
      </p>
    );
  }
  return (
    <div className="card overflow-x-auto p-0">
      <table className="data">
        <thead>
          <tr>
            <th className="pl-4">Status</th>
            <th>Patient</th>
            <th>Last check-in</th>
            <th>Top reasons</th>
            <th>Alerts</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((p) => {
            const reasons = (p.latest_reasons ?? []).filter((r) => r.points > 0).slice(0, 2);
            return (
              <tr key={p.id} className="hover:bg-slate-50">
                <td className="pl-4">
                  <StatusChip level={p.latest_level} />
                </td>
                <td>
                  <Link href={`/patients/${p.id}`} className="font-semibold text-[#0f4a96] underline-offset-2 hover:underline">
                    {p.name}
                  </Link>
                  <div className="text-xs text-slate-600">
                    {lineLabel(p.phone_number)}
                    {p.is_demo && " · demo"}
                  </div>
                </td>
                <td>
                  <time dateTime={p.last_call_at ?? undefined} title={p.last_call_at ?? ""}>
                    {ago(p.last_call_at)}
                  </time>
                  {p.last_processing_status === "pending" || p.last_processing_status === "processing" ? (
                    <div className="text-xs text-slate-600">processing…</div>
                  ) : null}
                </td>
                <td className="max-w-md text-slate-800">
                  {reasons.length ? reasons.map((r) => <div key={r.text}>• {r.text}</div>) : <span className="text-slate-500">—</span>}
                </td>
                <td>{p.open_alerts > 0 ? <strong className="text-[#b42324]">{p.open_alerts} open</strong> : "—"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
