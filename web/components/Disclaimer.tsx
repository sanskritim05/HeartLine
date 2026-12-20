export const DISCLAIMER = "Research prototype. Not a medical device. Not clinically validated. No real patient data.";

export function Disclaimer() {
  return (
    <div role="note" className="bg-slate-900 px-4 py-2 text-center text-sm font-semibold text-white">
      ⚠ {DISCLAIMER} HeartLine is a nurse triage aid and never gives a diagnosis.
    </div>
  );
}
