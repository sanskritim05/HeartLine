"use client";
import { useActionState } from "react";
import { addPatient, type FormState } from "../../actions";

export default function NewPatientPage() {
  const [state, action, pending] = useActionState<FormState, FormData>(addPatient, {});
  return (
    <div className="max-w-xl space-y-4">
      <h1 className="text-2xl font-bold">Add patient</h1>
      <p className="text-slate-700">
        Fake patients and consenting adult volunteers only. On a Twilio trial account, the patient and nurse numbers
        must be verified in the Twilio console before HeartLine can call or text them.
      </p>
      <form action={action} className="card space-y-4">
        <div>
          <label htmlFor="name" className="label">Name (or participant code for study volunteers, e.g. P01)</label>
          <input id="name" name="name" required className="field" />
        </div>
        <div>
          <label htmlFor="phone_number" className="label">Patient phone (E.164, e.g. +14105551234; leave blank for study volunteers)</label>
          <input id="phone_number" name="phone_number" type="tel" className="field" />
        </div>
        <div>
          <label htmlFor="alt_phone_numbers" className="label">Other phones the patient may call from (optional, comma separated)</label>
          <input id="alt_phone_numbers" name="alt_phone_numbers" className="field" />
        </div>
        <div>
          <label htmlFor="nurse_phone" className="label">Nurse phone for SMS alerts (leave blank for study volunteers)</label>
          <input id="nurse_phone" name="nurse_phone" type="tel" className="field" />
        </div>
        <div>
          <label htmlFor="discharge_date" className="label">Discharge date (optional)</label>
          <input id="discharge_date" name="discharge_date" type="date" className="field" />
        </div>
        <fieldset className="space-y-2">
          <legend className="label">Type</legend>
          <label className="flex items-center gap-2">
            <input type="checkbox" name="is_study" className="h-5 w-5" /> Study volunteer (never triggers nurse alerts)
          </label>
          <label className="flex items-center gap-2">
            <input type="checkbox" name="is_demo" className="h-5 w-5" /> Demo patient (skipped by the daily cron)
          </label>
        </fieldset>
        {state.error && (
          <p role="alert" className="rounded-md border border-red-700 bg-red-50 p-3 text-sm text-red-800">
            {state.error}
          </p>
        )}
        <button className="btn-primary" type="submit" disabled={pending}>
          {pending ? "Saving…" : "Add patient"}
        </button>
      </form>
    </div>
  );
}
