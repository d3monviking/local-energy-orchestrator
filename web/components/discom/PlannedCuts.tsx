"use client";

/**
 * components/discom/PlannedCuts.tsx — the DISCOM tells LEO about a planned cut; the gateway confirms it holds it.
 * POST /api/discom/notices/load-shedding. The gateway pulls the notice (so a link that is down when it is posted does not lose it)
 * and acknowledges it; that confirmation is the line "Gateway confirmed" below.
 */

import { useCallback, useEffect, useState } from "react";
import { ist } from "@/components/discom/bits";
import { READ_ONLY } from "@/lib/readOnly";

const API = process.env.NEXT_PUBLIC_CLOUD_API_URL ?? "http://localhost:8030";
type Notice = { id: number; start: string; end: string; reason: string; cancelled_at: string | null; gateway: { id: string | null; acked_at: string | null; cancel_acked_at: string | null } };

export default function PlannedCuts() {
  const [notices, setNotices] = useState<Notice[]>([]);
  const [form, setForm] = useState({ start: "", end: "", reason: "", issued: "" });
  const [msg, setMsg] = useState<string | null>(null);
  // READ_ONLY: cuts announced or cancelled here stay in this page.
  const [added, setAdded] = useState<Notice[]>([]);
  const [cancelled, setCancelled] = useState<Record<number, string>>({});
  const load = useCallback(async () => {
    try {
      const r = await fetch(`${API}/api/discom/notices`);
      if (r.ok) setNotices(await r.json());
    } catch { /* offline */ }
  }, []);
  useEffect(() => { load(); const t = setInterval(load, 10_000); return () => clearInterval(t); }, [load]);

  const toIso = (local: string) => (local ? new Date(`${local}:00+05:30`).toISOString() : undefined);   // the form is in IST
  const post = async () => {
    setMsg(null);
    if (READ_ONLY) {
      const start = toIso(form.start), end = toIso(form.end);
      if (!start || !end || end <= start) { setMsg("end must be after start"); return; }
      setAdded((a) => [{ id: -(a.length + 1), start, end, reason: form.reason, cancelled_at: null, gateway: { id: null, acked_at: null, cancel_acked_at: null } }, ...a]);
      setForm({ start: "", end: "", reason: "", issued: "" });
      return;
    }
    const r = await fetch(`${API}/api/discom/notices/load-shedding`, {
      method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ start: toIso(form.start), end: toIso(form.end), reason: form.reason, notice_ts: toIso(form.issued), source: "operator" }),
    });
    if (r.ok) { setForm({ start: "", end: "", reason: "", issued: "" }); load(); }
    else setMsg((await r.json().catch(() => ({ detail: r.statusText }))).detail?.toString() ?? "could not be saved");
  };
  const cancel = async (id: number) => { if (READ_ONLY) { setCancelled((c) => ({ ...c, [id]: new Date().toISOString() })); return; } await fetch(`${API}/api/discom/notices/${id}/cancel`, { method: "POST", headers: { "content-type": "application/json" }, body: "{}" }); load(); };

  const shown = [...added, ...notices].map((n) => (cancelled[n.id] && !n.cancelled_at ? { ...n, cancelled_at: cancelled[n.id] } : n));
  const input = "mt-1.5 block h-9 w-full rounded-md border border-[var(--leo-border)] bg-[var(--leo-bg)] px-2.5 text-sm placeholder:text-[var(--leo-text-dim)]";
  const label = "block text-sm font-medium";
  return (
    <div>
      <div className="grid items-end gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <label className={label}>Cut starts (IST)<input type="datetime-local" className={input} value={form.start} onChange={(e) => setForm({ ...form, start: e.target.value })} /></label>
        <label className={label}>Cut ends (IST)<input type="datetime-local" className={input} value={form.end} onChange={(e) => setForm({ ...form, end: e.target.value })} /></label>
        <label className={label}>Reason<input className={input} placeholder="e.g. feeder maintenance" value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} /></label>
        <label className={label}>Issued at <span className="font-normal text-[var(--leo-text-dim)]">(simulated)</span><input type="datetime-local" className={input} value={form.issued} onChange={(e) => setForm({ ...form, issued: e.target.value })} /></label>
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <button onClick={post} disabled={!form.start || !form.end} className="h-9 rounded-md bg-[var(--leo-accent)] px-4 text-sm font-semibold text-[var(--leo-on-accent)] transition-[filter] duration-150 hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-50">Announce planned cut</button>
        <span className="text-xs text-[var(--leo-text-dim)]">Start and end are required.</span>
      </div>
      {msg && <p className="mt-2 text-xs text-[var(--leo-bad)]">{msg}</p>}
      <ul className="mt-4 space-y-2">
        {shown.length === 0 && <li className="text-sm text-[var(--leo-text-dim)]">No planned cuts posted yet.</li>}
        {shown.map((n) => (
          <li key={n.id} className="border-t border-[var(--leo-border)] pt-2 text-sm">
            <span className="font-medium">{ist(n.start)} to {ist(n.end)} IST</span>{n.reason && <span className="text-[var(--leo-text-dim)]"> · {n.reason}</span>}
            {n.cancelled_at && <span className="ml-2 rounded-full border border-[var(--leo-border)] px-2 py-0.5 text-xs">cancelled</span>}
            <p className="mt-1 text-xs" style={{ color: n.gateway.acked_at ? "var(--leo-ok)" : "var(--leo-warn)" }}>
              {n.gateway.acked_at ? `Gateway confirmed at ${ist(n.gateway.acked_at)} IST` : "Waiting for the gateway to confirm (it collects notices when its link is up)"}
              {n.cancelled_at && (n.gateway.cancel_acked_at ? `, cancellation confirmed ${ist(n.gateway.cancel_acked_at)}` : "; cancellation not yet confirmed")}
            </p>
            {!n.cancelled_at && <button onClick={() => cancel(n.id)} className="mt-1 text-xs underline underline-offset-2 hover:text-[var(--leo-text)]">Cancel this cut</button>}
          </li>
        ))}
      </ul>
    </div>
  );
}
