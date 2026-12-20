import { requireNurse } from "@/lib/auth";
import { UploadForm } from "./UploadForm";

export default async function UploadPage() {
  const { supabase } = await requireNurse();
  const { data } = await supabase.from("patients").select("id, name, is_study").eq("active", true).order("name");
  return (
    <div className="max-w-2xl space-y-4">
      <h1 className="text-2xl font-bold">Demo upload</h1>
      <p className="text-slate-700">
        Upload a recording of the reading sentence to run the full pipeline without a phone call. The worker
        processes it within about 15 seconds. Each upload label gets its own baseline, like a separate phone line, so
        the first 5 uploads under a label are calibration.
      </p>
      <p className="text-slate-700">
        Sentence: <em>&ldquo;Today is a good day to take a walk outside with my family.&rdquo;</em> Synthetic sample files:
        run <code>python scripts/make_demo_wavs.py</code> in <code>worker/</code>.
      </p>
      <UploadForm patients={(data ?? []) as { id: string; name: string; is_study: boolean }[]} />
    </div>
  );
}
