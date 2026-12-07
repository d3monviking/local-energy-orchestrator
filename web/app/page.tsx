import Link from "next/link";
import { getSession, ROLE_HOME, type Role } from "@/lib/auth";
import { logout } from "@/app/login/actions";

/** The two ways in (households use the Android app). Each link opens the console; sign-in happens on the way if needed. */
const SURFACES: { role: Role; title: string; who: string; shows: string[]; user: string; password: string }[] = [
  {
    role: "operator",
    title: "Operator console",
    who: "For the company that runs LEO on a transformer.",
    shows: ["Map and replay of the day", "Tomorrow's plan, to approve or reject", "Live battery and voltage", "Demand response, settlement and members"],
    user: "operator",
    password: "operator",
  },
  {
    role: "discom",
    title: "DISCOM dashboard",
    who: "For BESCOM's engineers.",
    shows: ["Transformer loading with and without LEO", "Actions LEO could not take itself", "Outages and critical premises", "Verified flexibility (DFPO)"],
    user: "discom",
    password: "discom",
  },
];

/** The Android app (APK) download link, set on the deployed site. */
const APK_URL = process.env.NEXT_PUBLIC_APK_URL;

export default async function Home() {
  const session = await getSession();

  return (
    <main id="main-content" className="mx-auto flex min-h-screen w-full max-w-[1100px] flex-col px-5 py-10 lg:px-10 lg:py-16">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <p className="text-lg"><span className="font-bold tracking-tight">LEO</span><span className="text-[var(--leo-text-dim)]"> · Local Energy Orchestrator</span></p>
        {session ? (
          <div className="flex items-center gap-3 text-sm">
            <span className="text-[var(--leo-text-dim)]">Signed in as <span className="text-[var(--leo-text)]">{session.name}</span></span>
            <form action={logout}>
              <button type="submit" className="rounded-md border border-[var(--leo-border)] px-3 py-1 hover:bg-[var(--leo-panel-raised)]">Sign out</button>
            </form>
          </div>
        ) : (
          <Link href="/login" className="rounded-md border border-[var(--leo-border)] px-3 py-1.5 text-sm hover:bg-[var(--leo-panel-raised)]">Sign in</Link>
        )}
      </header>

      <section className="mt-16 max-w-[46rem] lg:mt-24">
        <h1 className="text-balance text-3xl font-semibold leading-tight tracking-tight sm:text-[2.6rem]">
          A shared battery and smart plugs that take the evening peak off a neighbourhood transformer.
        </h1>
        <p className="mt-5 max-w-[62ch] text-[17px] leading-relaxed text-[var(--leo-text-dim)]">
          LEO forecasts tomorrow&apos;s load the evening before, plans when the battery charges and discharges, moves pumps,
          washers and EVs to midday solar, and pays rooftop-solar homes ₹2 for each unit the battery stores.
          What it cannot fix locally goes to BESCOM as a recommendation.
        </p>
        {session && (
          <Link href={ROLE_HOME[session.role]}
            className="mt-8 inline-flex h-11 items-center rounded-md bg-[var(--leo-accent)] px-5 font-semibold text-[var(--leo-on-accent)] transition-[filter] duration-150 hover:brightness-110">
            Continue to your {session.role === "discom" ? "DISCOM dashboard" : "operator console"}
          </Link>
        )}
      </section>

      <section aria-labelledby="ways-in" className="mt-16 lg:mt-20">
        <h2 id="ways-in" className="text-base font-semibold">Open a view</h2>
        <ul className="mt-4 divide-y divide-[var(--leo-border)] border-y border-[var(--leo-border)]">
          {SURFACES.map((s) => (
            <li key={s.role}>
              <Link href={ROLE_HOME[s.role]}
                className="group grid gap-x-8 gap-y-2 py-5 transition-colors duration-150 hover:bg-[var(--leo-panel)] md:grid-cols-[16rem_minmax(0,1fr)_auto] md:items-center md:px-3">
                <span>
                  <span className="block font-semibold">{s.title}</span>
                  <span className="mt-0.5 block text-sm text-[var(--leo-text-dim)]">{s.who}</span>
                  <span className="mt-2 inline-flex items-center gap-1.5 rounded-md border border-[var(--leo-border)] bg-[var(--leo-panel-raised)] px-2 py-1 text-[13px]">
                    <span className="text-[var(--leo-text-dim)]">Sign in:</span>
                    <code className="font-mono font-semibold">{s.user}</code>
                    <span className="text-[var(--leo-text-dim)]">/</span>
                    <code className="font-mono font-semibold">{s.password}</code>
                  </span>
                </span>
                <span className="text-sm text-[var(--leo-text-dim)]">{s.shows.join(" · ")}</span>
                <span className="inline-flex items-center text-sm font-medium text-[var(--leo-accent)]">
                  {session?.role === s.role ? "Open" : "Sign in and open"}
                  <svg aria-hidden viewBox="0 0 16 16" className="ml-1.5 inline-block h-3.5 w-3.5 transition-transform duration-150 group-hover:translate-x-0.5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M3 8h9M8.5 4.5 12 8l-3.5 3.5" /></svg>
                </span>
              </Link>
            </li>
          ))}
        </ul>
        <p className="mt-4 text-sm text-[var(--leo-text-dim)]">
          Households use the LEO Android app: tonight&apos;s busy hours, offers and earnings, usage, and power cuts with backup.
          {APK_URL && <> <a href={APK_URL} className="font-medium text-[var(--leo-accent)] underline-offset-4 hover:underline">Download the app</a></>}
        </p>
      </section>

      <footer className="mt-auto pt-16 text-xs leading-relaxed text-[var(--leo-text-dim)]">
        <p>Recorded days on a simulated, overloaded 100 kVA transformer (DT-0417, Hoskote) with 180 homes. Prototype sign-in: the username and password for each view are shown above.</p>
      </footer>
    </main>
  );
}
