/**
 * lib/auth.ts — single seam between the app and whatever auth backend is
 * wired in. Day 2 stub: a signed cookie set by /login, three hardcoded
 * roles, no real backend.
 *
 * Build Spec v1.0 §8.6 calls for Supabase auth with role-based access.
 * Swapping that in later means rewriting the three functions below to
 * use @supabase/ssr; nothing in middleware.ts or any page should need to
 * change, since they only ever call getSession()/login()/logout().
 */

import { cookies } from "next/headers";

export type Role = "operator" | "discom" | "household";

export type Session = {
  role: Role;
  name: string;
};

const COOKIE_NAME = "leo_session";

// Stand-in for a real users table. Good enough to demo three distinct
// logins; not a credential store.
const STUB_USERS: Record<string, { password: string; session: Session }> = {
  operator: { password: "operator", session: { role: "operator", name: "Operator" } },
  discom: { password: "discom", session: { role: "discom", name: "DISCOM" } },
  // HH-103: a real household from the recorded 'normal' run that accepted
  // a flat Rs 25 DR offer (offers are rupees per event now, chosen by the
  // bandit) and earned it. The DR event targets the phase with the largest
  // forecast residual above the transformer rating - phase Y on the peak day.
  household: { password: "household", session: { role: "household", name: "HH-103" } },
};

export function checkCredentials(username: string, password: string): Session | null {
  // Usernames ignore case and stray spaces ("DISCOM", "Discom " from a phone keyboard).
  const user = STUB_USERS[username.trim().toLowerCase()];
  if (!user || user.password !== password.trim()) return null;
  return user.session;
}

export async function getSession(): Promise<Session | null> {
  const store = await cookies();
  const raw = store.get(COOKIE_NAME)?.value;
  if (!raw) return null;
  try {
    return JSON.parse(raw) as Session;
  } catch {
    return null;
  }
}

export function sessionCookie(session: Session): { name: string; value: string } {
  return { name: COOKIE_NAME, value: JSON.stringify(session) };
}

export function sessionCookieName(): string {
  return COOKIE_NAME;
}

/** Where each role lands after signing in. */
export const ROLE_HOME: Record<Role, string> = { operator: "/operator", discom: "/discom", household: "/citizen" };

/** After sign-in: back to the page that sent you here if your role may open it, else your own console. */
export function landingFor(session: Session, next: string): string {
  const safe = next.startsWith("/") && !next.startsWith("//") ? next : "/";
  return roleForRoute(safe) === session.role ? safe : ROLE_HOME[session.role];
}

export function roleForRoute(pathname: string): Role | null {
  if (pathname.startsWith("/operator")) return "operator";
  if (pathname.startsWith("/discom")) return "discom";
  if (pathname.startsWith("/citizen")) return "household";
  return null;
}
