import Link from "next/link";
import { requireNurse } from "@/lib/auth";
import { signOut } from "../login/actions";

const NAV = [
  { href: "/", label: "Patients" },
  { href: "/patients/new", label: "Add patient" },
  { href: "/upload", label: "Demo upload" },
  { href: "/study", label: "Study" },
];

export default async function DashboardLayout({ children }: LayoutProps<"/">) {
  const { user, nurse } = await requireNurse();
  return (
    <div className="flex flex-1 flex-col">
      <header className="border-b border-slate-300 bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3">
          <Link href="/" className="text-xl font-bold text-[#0f4a96]">
            <span aria-hidden="true">♥</span> HeartLine
          </Link>
          <nav aria-label="Main" className="flex flex-wrap gap-1">
            {NAV.map((n) => (
              <Link key={n.href} href={n.href} className="rounded-md px-3 py-1.5 text-sm font-semibold text-slate-800 hover:bg-slate-100">
                {n.label}
              </Link>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-3 text-sm text-slate-700">
            <span>{nurse.display_name ?? user.email}</span>
            <form action={signOut}>
              <button className="btn-secondary" type="submit">Sign out</button>
            </form>
          </div>
        </div>
      </header>
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6">{children}</main>
    </div>
  );
}
