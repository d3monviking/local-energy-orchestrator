"use client";

/**
 * components/discom/PlannedCuts.tsx — the DISCOM tells LEO about a planned cut; the gateway confirms it holds it.
 * POST /api/discom/notices/load-shedding. The gateway pulls the notice (so a link that is down when it is posted does not lose it)
 * and acknowledges it; that confirmation is the line "Gateway confirmed" below.
 */

import { useCallback, useEffect, useState } from "react";
import { ist } from "@/components/discom/bits";

const API = process.env.NEXT_PUBLIC_CLOUD_API_URL ?? "http://localhost:8030";
type Notice = { id: number; start: string; end: string; reason: string; cancelled_at: string | null; gateway: { id: string | null; acked_at: string | null; cancel_acked_at: string | null } };

export default function PlannedCuts() {
  const [notices, setNotices] = useState<Notice[]>([]);
  const [form, setForm] = useState({ start: "", end: "", reason: "", issued: "" });
  const [msg, setMsg] = useState<string | null>(null);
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
    const r = await fetch(`${API}/api/discom/notices/load-shedding`, {
      method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ start: toIso(form.start), end: toIso(form.end), reason: form.reason, notice_ts: toIso(form.issued), source: "operator" }),
    });
    if (r.ok) { setForm({ start: "", end: "", reason: "", issued: "" }); load(); }
    else setMsg((await r.json().catch(() => ({ detail: r.statusText }))).detail?.toString() ?? "could not be saved");
  };
  const cancel = async (id: number) => { await fetch(`${API}/api/discom/notices/${id}/cancel`, { method: "POST", headers: { "content-type": "application/json" }, body: "{}" }); load(); };

  const input = "rounded-md border border-[var(--leo-border)] bg-[var(--leo-panel)] px-2 py-1 text-sm";
  return (
    <div>
      <div className="flex flex-wrap items-end gap-2">
        <label className="text-xs">Cut starts (IST)<br /><input type="datetime-local" className={input} value={form.start} onChange={(e) => setForm({ ...form, start: e.target.value })} /></label>
        <label className="text-xs">Cut ends (IST)<br /><input type="datetime-local" className={input} value={form.end} onChange={(e) => setForm({ ...form, end: e.target.value })} /></label>
        <label className="text-xs">Reason<br /><input className={input} value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} /></label>
        <label className="text-xs">Issued at (IST, only when time is simulated)<br /><input type="datetime-local" className={input} value={form.issued} onChange={(e) => setForm({ ...form, issued: e.target.value })} /></label>
        <button onClick={post} disabled={!form.start || !form.end} className="rounded-md bg-[var(--leo-accent)] px-3 py-1 text-sm text-black disabled:opacity-50">Announce planned cut</button>
      </div>
      {msg && <p className="mt-2 text-xs text-[var(--leo-bad)]">{msg}</p>}
      <ul className="mt-3 space-y-2">
        {notices.length === 0 && <li className="text-xs text-[var(--leo-text-dim)]">No planned cuts posted.</li>}
        {notices.map((n) => (
          <li key={n.id} className="rounded-lg border border-[var(--leo-border)] bg-[var(--leo-panel)] p-3 text-sm">
            <span className="font-medium">{ist(n.start)} to {ist(n.end)} IST</span>{n.reason && <span className="text-[var(--leo-text-dim)]"> · {n.reason}</span>}
            {n.cancelled_at && <span className="ml-2 rounded-full border border-[var(--leo-border)] px-2 py-0.5 text-xs">cancelled</span>}
            <p className="mt-1 text-xs" style={{ color: n.gateway.acked_at ? "var(--leo-ok)" : "var(--leo-warn)" }}>
              {n.gateway.acked_at ? `Gateway confirmed at ${ist(n.gateway.acked_at)} IST` : "Waiting for the gateway to confirm (it collects notices when its link is up)"}
              {n.cancelled_at && (n.gateway.cancel_acked_at ? `, cancellation confirmed ${ist(n.gateway.cancel_acked_at)}` : "; cancellation not yet confirmed")}
            </p>
            {!n.cancelled_at && <button onClick={() => cancel(n.id)} className="mt-1 text-xs underline">Cancel this cut</button>}
          </li>
        ))}
      </ul>
    </div>
  );
}
