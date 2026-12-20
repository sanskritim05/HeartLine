import { signIn } from "./actions";

const ERRORS: Record<string, string> = {
  invalid: "Email or password is incorrect.",
  not_a_nurse: "This account is not on the nurse list. Ask the administrator to add it (see README).",
};

export default async function LoginPage(props: PageProps<"/login">) {
  const sp = await props.searchParams;
  const error = typeof sp.error === "string" ? ERRORS[sp.error] ?? "Sign-in failed." : null;
  return (
    <main className="mx-auto mt-16 w-full max-w-sm px-4">
      <h1 className="mb-1 text-3xl font-bold">HeartLine</h1>
      <p className="mb-6 text-slate-700">Nurse dashboard sign-in</p>
      {error && (
        <p role="alert" className="mb-4 rounded-md border border-red-700 bg-red-50 p-3 text-sm text-red-800">
          {error}
        </p>
      )}
      <form action={signIn} className="card space-y-4">
        <div>
          <label htmlFor="email" className="label">Email</label>
          <input id="email" name="email" type="email" autoComplete="username" required className="field" />
        </div>
        <div>
          <label htmlFor="password" className="label">Password</label>
          <input id="password" name="password" type="password" autoComplete="current-password" required className="field" />
        </div>
        <button type="submit" className="btn-primary w-full justify-center">Sign in</button>
      </form>
    </main>
  );
}
