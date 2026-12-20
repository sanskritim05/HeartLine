import { requireNurse } from "@/lib/auth";
import { AutoRefresh } from "@/components/AutoRefresh";
import { one } from "@/lib/types";
import { AddVolunteerForm } from "./AddVolunteerForm";
import { LogSessionForm } from "./LogSessionForm";

interface SessionRow {
  id: string;
  participant_code: string;
  session_day: number;
  channel: string;
  state: string;
  call_id: string | null;
  upload_path: string | null;
  notes: string | null;
  borg_breathlessness: number | null;
  calls: { started_at: string; speech_features: Record<string, number> | Record<string, number>[] | null } | null;
}

export default async function StudyPage() {
  const { supabase } = await requireNurse();
  const [{ data: sessions }, { data: studyPatients }, { data: files }] = await Promise.all([
    supabase
      .from("study_sessions")
      .select("*, calls(started_at, speech_features(*))")
      .order("participant_code")
      .order("session_day"),
    supabase.from("patients").select("id, name").eq("is_study", true).order("name"),
    supabase.storage.from("study").list("figures", { limit: 100, sortBy: { column: "name", order: "asc" } }),
  ]);

  const studyIds = (studyPatients ?? []).map((p) => p.id);
  const { data: recentCalls } = studyIds.length
    ? await supabase
        .from("calls")
        .select("id, patient_id, started_at, direction, line_key, processing_status")
        .in("patient_id", studyIds)
        .order("started_at", { ascending: false })
        .limit(50)
    : { data: [] };

  const figureFiles = (files ?? []).filter((f) => /\.(png|csv|md)$/i.test(f.name));
  const signed = new Map<string, string>();
  if (figureFiles.length) {
    const { data } = await supabase.storage.from("study").createSignedUrls(
      figureFiles.map((f) => `figures/${f.name}`),
      3600,
    );
    data?.forEach((d) => d.path && d.signedUrl && signed.set(d.path, d.signedUrl));
  }
  const rows = (sessions ?? []) as SessionRow[];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Validation study</h1>
        <p className="text-slate-700">
          Consenting adult volunteers only (see <code>STUDY_PROTOCOL.md</code>). The volunteer calls the coordinator&apos;s
          phone, the coordinator records the call, and each recording is trimmed to the read sentence and logged here.
          Then run <code>python scripts/study_analysis.py --from-supabase</code> and{" "}
          <code>python scripts/make_figures.py --upload</code>.
        </p>
      </div>
      <AutoRefresh seconds={30} />

      <AddVolunteerForm />

      <LogSessionForm
        participants={(studyPatients ?? []) as { id: string; name: string }[]}
        calls={(recentCalls ?? []) as { id: string; patient_id: string; started_at: string; direction: string; line_key: string; processing_status: string }[]}
      />

      <section>
        <h2 className="mb-2 font-bold">Sessions ({rows.length})</h2>
        <div className="card overflow-x-auto p-0">
          <table className="data">
            <thead>
              <tr>
                <th className="pl-4">Participant</th>
                <th>Day</th>
                <th>Channel</th>
                <th>State</th>
                <th>Speech rate</th>
                <th>Mean pause</th>
                <th>Pause ratio</th>
                <th>Phrase length</th>
                <th>SNR</th>
                <th>Borg</th>
                <th>Notes</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((s) => {
                const f = one(s.calls?.speech_features ?? null);
                const n = (k: string, d = 2) => (f && f[k] != null ? Number(f[k]).toFixed(d) : "—");
                return (
                  <tr key={s.id}>
                    <td className="pl-4 font-semibold">{s.participant_code}</td>
                    <td>{s.session_day}</td>
                    <td>{s.channel.replace("_", " ")}</td>
                    <td>{s.state}</td>
                    <td>{n("speech_rate_wps")}</td>
                    <td>{n("mean_pause_s")}</td>
                    <td>{n("pause_ratio")}</td>
                    <td>{n("mean_phrase_len_s")}</td>
                    <td>{n("snr_estimate", 0)}</td>
                    <td>{s.borg_breathlessness ?? "—"}</td>
                    <td className="text-xs">{s.notes}</td>
                  </tr>
                );
              })}
              {rows.length === 0 && (
                <tr>
                  <td colSpan={11} className="pl-4 text-slate-600">No sessions logged yet.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      <section>
        <h2 className="mb-2 font-bold">Analysis outputs</h2>
        {figureFiles.length === 0 ? (
          <p className="text-slate-700">
            None uploaded yet. Run <code>python scripts/make_figures.py --upload</code> in <code>worker/</code>.
          </p>
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {figureFiles.map((f) => {
              const url = signed.get(`figures/${f.name}`);
              return (
                <figure key={f.name} className="card">
                  <figcaption className="mb-2 text-sm font-semibold">{f.name}</figcaption>
                  {/\.png$/i.test(f.name) && url ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img src={url} alt={`Study figure ${f.name}`} className="w-full" />
                  ) : (
                    url && <a className="underline" href={url}>Download</a>
                  )}
                </figure>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
