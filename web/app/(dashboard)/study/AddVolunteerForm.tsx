"use client";
import { useActionState } from "react";
import { addStudyVolunteer, type FormState } from "../actions";

/** Enroll a volunteer by participant code only: no name, no phone numbers. */
export function AddVolunteerForm() {
  const [state, action, pending] = useActionState<FormState, FormData>(addStudyVolunteer, {});
  return (
    <form action={action} className="card flex flex-wrap items-end gap-3">
      <div>
        <label className="label" htmlFor="participant_code">Add volunteer (participant code)</label>
        <input id="participant_code" name="participant_code" placeholder="P01" required pattern="[Pp][0-9]{2,3}" className="field w-32" />
      </div>
      <button className="btn-secondary" type="submit" disabled={pending}>{pending ? "Adding…" : "Add volunteer"}</button>
      <p className="text-sm text-slate-700">Never a real name. Keep the code-to-name key on paper, with the consent forms.</p>
      {state.error && <p role="alert" className="w-full text-sm text-red-700">{state.error}</p>}
      {state.ok && <p role="status" className="w-full text-sm text-green-800">{state.ok}</p>}
    </form>
  );
}
