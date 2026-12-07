// The deployed demo (EXPO_PUBLIC_READ_ONLY=1) never changes the recordings:
// replies, overrides, consent, enrolment and "read" marks are kept on this
// phone, in memory, and laid over what the API returns. Restarting the app
// resets them. On the local stack (flag unset) writes go to the API as before.
import type { Alert, Consent, Enrolment, Offer } from './types';

export const READ_ONLY = process.env.EXPO_PUBLIC_READ_ONLY === '1';

type Write = { path: string; body: unknown; params: Record<string, string | null | undefined>; at: string };
const writes: Write[] = [];
let nextId = -1;

const HOUSEHOLD = /^(\/api\/household\/[^/]+)\/(.+)$/;

/** Keep a write instead of sending it. Returns what the screens treat as success. */
export function recordLocal(path: string, body: unknown, params: Write['params']): { ok: true } {
  writes.push({ path, body, params, at: new Date().toISOString() });
  return { ok: true };
}

/** Apply the kept writes to a GET answer for the same household (and run, for run-scoped data). */
export function applyLocal<T>(path: string, params: Write['params'], data: T): T {
  if (!READ_ONLY || !writes.length || !Array.isArray(data)) return data;
  const m = path.match(HOUSEHOLD);
  if (!m) return data;
  const [, base, what] = m;
  const mine = writes.filter((w) => w.path.startsWith(`${base}/`));
  const sameRun = (w: Write) => !params.run_id || !w.params.run_id || w.params.run_id === params.run_id;

  if (what === 'consent') {
    let rows = data as unknown as Consent[];
    for (const w of mine) {
      const c = w.path.match(/\/consent\/([^/]+)$/);
      if (c) rows = rows.map((r) => (r.purpose === c[1] ? { ...r, granted: w.params.granted === 'true', changed_at: w.at } : r));
    }
    return rows as unknown as T;
  }
  if (what === 'enrolments') {
    let rows = data as unknown as Enrolment[];
    for (const w of mine) {
      if (!w.path.endsWith('/enrol')) continue;
      const b = w.body as { programme: Enrolment['programme']; channel: string };
      rows = [{ id: nextId--, programme: b.programme, channel: b.channel, status: 'requested', requested_at: w.at, updated_at: w.at }, ...rows];
    }
    return rows as unknown as T;
  }
  if (what === 'alerts') {
    const read = new Set(mine.map((w) => w.path.match(/\/alerts\/(\d+)\/read$/)?.[1]).filter(Boolean));
    return (data as unknown as Alert[]).map((a) => (read.has(String(a.id)) ? { ...a, read: true } : a)) as unknown as T;
  }
  if (what === 'offers') {
    let rows = data as unknown as Offer[];
    for (const w of mine.filter(sameRun)) {
      const reply = w.path.match(/\/offers\/([^/]+)\/reply$/);
      const over = w.path.match(/\/events\/([^/]+)\/override$/);
      rows = rows.map((o): Offer => {
        if (reply && o.event_id === reply[1] && o.kind === 'sms_offer' && o.status === 'open') {
          return { ...o, status: (w.body as { accept: boolean }).accept ? 'accepted' : 'declined' };
        }
        if (over && o.event_id === over[1] && o.kind !== 'sms_offer' && o.can_override) {
          return { ...o, status: 'overridden', overridden_at: w.at, can_override: false };
        }
        return o;
      });
    }
    return rows as unknown as T;
  }
  return data;
}
