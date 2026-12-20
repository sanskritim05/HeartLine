import { notFound } from "next/navigation";
import { AutoRefresh } from "@/components/AutoRefresh";
import { CallNowButton } from "@/components/CallNowButton";
import { FeatureChart, LINE_COLORS, type FeaturePoint } from "@/components/FeatureChart";
import { StatusChip } from "@/components/StatusChip";
import { requireNurse } from "@/lib/auth";
import { QUESTIONS } from "@/lib/keypad";
import { lineLabel } from "@/lib/phone";
import { FEATURE_META, LEVEL_META } from "@/lib/status";
import { one, type Alert, type CallWithDetails, type Patient } from "@/lib/types";
import { markContacted } from "../../actions";

const ANSWER_TEXT = { yes: "Yes", no: "No", unsure: "Not sure" } as const;

export default async function PatientPage(props: PageProps<"/patients/[id]">) {
  const { id } = await props.params;
  const { supabase } = await requireNurse();

  const [{ data: patient }, { data: callsData }, { data: alertsData }] = await Promise.all([
    supabase.from("patients").select("*").eq("id", id).maybeSingle(),
    supabase
      .from("calls")
      .select("*, responses(*), recordings(*), risk_assessments(*), speech_features(*)")
      .eq("patient_id", id)
      .order("started_at", { ascending: false })
      .limit(60),
    supabase.from("alerts").select("*").eq("patient_id", id).order("sent_at", { ascending: false }).limit(20),
  ]);
  if (!patient) notFound();
  const p = patient as Patient;
  const calls = (callsData ?? []) as CallWithDetails[];
  const alerts = (alertsData ?? []) as Alert[];
  const openAlerts = alerts.filter((a) => !a.acknowledged_at);

  // Signed URLs for audio playback (nurse storage policy).
  const paths = calls.map((c) => c.recordings?.[0]?.storage_path).filter((x): x is string => !!x);
  const signed = new Map<string, string>();
  if (paths.length) {
    const { data } = await supabase.storage.from("recordings").createSignedUrls(paths, 60 * 60);
    data?.forEach((d) => d.signedUrl && d.path && signed.set(d.path, d.signedUrl));
  }

  // Phone lines in order of first use -> fixed color slot per line.
  const lineKeys: string[] = [];
  [...calls].reverse().forEach((c) => {
    if (!lineKeys.includes(c.line_key)) lineKeys.push(c.line_key);
  });
  const lineNames = lineKeys.map(lineLabel);

  const latest = calls.map((c) => one(c.risk_assessments)).find(Boolean) ?? null;

  const featurePoints: Record<string, FeaturePoint[]> = {};
  for (const f of Object.keys(FEATURE_META)) featurePoints[f] = [];
  for (const c of calls) {
    const sf = one(c.speech_features);
    const ra = one(c.risk_assessments);
    if (!sf || !sf.quality_ok) continue;
    for (const f of Object.keys(FEATURE_META)) {
      const d = ra?.feature_details?.[f];
      featurePoints[f].push({
        t: Date.parse(c.started_at),
        lineIndex: lineKeys.indexOf(c.line_key),
        value: Number((sf as unknown as Record<string, number>)[f]),
        mean: d ? d.mean : null,
        stdEff: d ? d.std_eff ?? d.std : null,
        z: d ? d.z : null,
        deviated: d ? d.deviated : false,
      });
    }
  }

  const timeline = [...calls].reverse().filter((c) => one(c.risk_assessments));

  return (
    <div className="space-y-6">
      <section className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold">{p.name}</h1>
          <p className="text-slate-700">
            {lineLabel(p.phone_number)}
            {p.alt_phone_numbers.length > 0 && <> · also {p.alt_phone_numbers.map(lineLabel).join(", ")}</>}
            {p.discharge_date && <> · discharged {p.discharge_date}</>}
            {p.is_demo && " · demo patient"}
            {p.is_study && " · study volunteer (no alerts)"}
          </p>
          <div className="mt-2 flex items-center gap-2">
            <StatusChip level={latest?.level ?? null} />
            {latest && <span className="text-sm text-slate-700">{LEVEL_META[latest.level].hint}</span>}
          </div>
        </div>
        <div className="flex flex-wrap items-start gap-2">
          <CallNowButton patientId={p.id} disabled={!p.active || !p.phone_number} />
          <form action={markContacted.bind(null, p.id)}>
            <button type="submit" className="btn-secondary" disabled={openAlerts.length === 0}>
              <span aria-hidden="true">✓</span> Mark contacted{openAlerts.length ? ` (${openAlerts.length})` : ""}
            </button>
          </form>
        </div>
      </section>
      <AutoRefresh seconds={30} />

      {latest && latest.reasons.length > 0 && (
        <section className="card">
          <h2 className="mb-2 font-bold">Latest reasons (score {latest.score ?? "—"})</h2>
          <ul className="space-y-1">
            {latest.reasons.map((r) => (
              <li key={r.text} className={r.points > 0 ? "font-semibold" : "text-slate-700"}>
                {r.points !== 0 ? `[${r.points > 0 ? "+" : ""}${r.points}] ` : ""}
                {r.text}
              </li>
            ))}
          </ul>
        </section>
      )}

      <section>
        <h2 className="mb-2 font-bold">Status timeline</h2>
        <ol className="flex flex-wrap gap-1.5" aria-label="Daily status, oldest first">
          {timeline.map((c) => {
            const ra = one(c.risk_assessments)!;
            return (
              <li key={c.id} className="flex flex-col items-center gap-0.5 text-xs">
                <StatusChip level={ra.level} size="sm" />
                <span className="text-slate-600">
                  {new Date(c.started_at).toLocaleDateString(undefined, { month: "numeric", day: "numeric" })}
                </span>
              </li>
            );
          })}
          {timeline.length === 0 && <li className="text-slate-600">No processed check-ins yet.</li>}
        </ol>
      </section>

      <section>
        <h2 className="mb-1 font-bold">Speech timing by phone line</h2>
        <p className="mb-2 flex flex-wrap gap-4 text-sm text-slate-700">
          {lineNames.map((n, i) => (
            <span key={n} className="inline-flex items-center gap-1.5">
              <span aria-hidden="true" className="inline-block h-2.5 w-4 rounded-sm" style={{ background: LINE_COLORS[i % LINE_COLORS.length] }} />
              {n}
            </span>
          ))}
        </p>
        <div className="grid gap-4 md:grid-cols-2">
          {Object.entries(FEATURE_META).map(([f, m]) => (
            <FeatureChart key={f} title={m.label} unit={m.unit} worse={m.worse} digits={m.digits} lines={lineNames} points={featurePoints[f]} />
          ))}
        </div>
      </section>

      <section>
        <h2 className="mb-2 font-bold">Check-ins</h2>
        <div className="card overflow-x-auto p-0">
          <table className="data">
            <thead>
              <tr>
                <th className="pl-4">When</th>
                <th>Line</th>
                {QUESTIONS.map((q) => (
                  <th key={q.key}>{q.short}</th>
                ))}
                <th>Status</th>
                <th>Reading</th>
                <th>Reasons</th>
              </tr>
            </thead>
            <tbody>
              {calls.map((c) => {
                const ra = one(c.risk_assessments);
                const sf = one(c.speech_features);
                const path = c.recordings?.[0]?.storage_path;
                const url = path ? signed.get(path) : undefined;
                return (
                  <tr key={c.id}>
                    <td className="pl-4 whitespace-nowrap">
                      {new Date(c.started_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}
                      <div className="text-xs text-slate-600">{c.direction}</div>
                    </td>
                    <td className="whitespace-nowrap">{lineLabel(c.line_key)}</td>
                    {QUESTIONS.map((q) => {
                      const r = c.responses.find((x) => x.question_key === q.key);
                      const v = r?.parsed_value;
                      return (
                        <td key={q.key} className={v === "yes" ? "font-bold text-[#b42324]" : ""}>
                          {v ? ANSWER_TEXT[v] : "—"}
                        </td>
                      );
                    })}
                    <td>
                      {ra ? (
                        <StatusChip level={ra.level} size="sm" />
                      ) : (
                        <span className="text-xs text-slate-600">
                          {c.processing_status === "none" ? c.status : c.processing_status}
                          {c.processing_error ? `: ${c.processing_error}` : ""}
                        </span>
                      )}
                    </td>
                    <td className="min-w-48">
                      {url ? <audio controls preload="none" src={url} className="h-8 w-48" aria-label="Reading recording" /> : "—"}
                      {sf && !sf.quality_ok && <div className="text-xs">unusable: {sf.quality_reason?.replace("_", " ")}</div>}
                    </td>
                    <td className="max-w-sm text-xs">
                      {(ra?.reasons ?? [])
                        .filter((r) => r.points > 0)
                        .map((r) => (
                          <div key={r.text}>• {r.text}</div>
                        ))}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      <section>
        <h2 className="mb-2 font-bold">Nurse alerts</h2>
        {alerts.length === 0 ? (
          <p className="text-slate-700">No alerts sent.</p>
        ) : (
          <ul className="space-y-2">
            {alerts.map((a) => (
              <li key={a.id} className="card text-sm">
                <div className="mb-1 flex flex-wrap gap-2 text-xs text-slate-600">
                  <span>{new Date(a.sent_at).toLocaleString()}</span>
                  <span>· {a.delivery === "simulated" ? "SMS simulated (demo)" : a.delivery === "failed" ? "SMS FAILED" : "SMS sent"}</span>
                  <span>· {a.acknowledged_at ? `contacted ${new Date(a.acknowledged_at).toLocaleString()}` : "not yet contacted"}</span>
                </div>
                {a.message}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
