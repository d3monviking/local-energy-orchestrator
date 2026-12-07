"use client";

/**
 * components/discom/LineClear.tsx — BESCOM takes a line clearance on this DT's LV network; LEO confirms it will not
 * island the network (energise it from the batteries) until the clearance is returned.
 * POST /api/discom/line-clear, POST /api/discom/line-clear/{id}/release. The gateway pulls these, like planned cuts.
 */

import { useCallback, useEffect, useState } from "react";
import { ist } from "@/components/discom/bits";
import { READ_ONLY } from "@/lib/readOnly";

const API = process.env.NEXT_PUBLIC_CLOUD_API_URL ?? "http://localhost:8030";
type Clearance = {
  id: number; ref: string; requested_by: string | null; reason: string; requested_at: string; released_at: string | null;
  active: boolean; islanding: string; gateway: { acked_at: string | null; release_acked_at: string | null };
};

export default function LineClear() {
  const [rows, setRows] = useState<Clearance[]>([]);
  const [form, setForm] = useState({ ref: "", by: "", reason: "", at: "" });
  const [msg, setMsg] = useState<string | null>(null);
  // READ_ONLY (the deployed demo): clearances taken or returned here stay in this page; no gateway is attached.
  const [local, setLocal] = useState<Clearance[]>([]);
  const load = useCallback(async () => {
    try {
      const r = await fetch(`${API}/api/discom/line-clear`);
      if (r.ok) setRows(await r.json());
    } catch { /* offline */ }
  }, []);
  useEffect(() => { load(); const t = setInterval(load, 10_000); return () => clearInterval(t); }, [load]);

  const toIso = (local: string) => (local ? new Date(`${local}:00+05:30`).toISOString() : undefined);
  const take = async () => {
    setMsg(null);
    if (READ_ONLY) {
      const at = toIso(form.at) ?? new Date().toISOString();
      setLocal((l) => [{ id: -(l.length + 1), ref: form.ref, requested_by: form.by || null, reason: form.reason, requested_at: at,
        released_at: null, active: true, islanding: "blocking (waiting for the gateway)", gateway: { acked_at: null, release_acked_at: null } }, ...l]);
      setForm({ ref: "", by: "", reason: "", at: "" });
      return;
    }
    const r = await fetch(`${API}/api/discom/line-clear`, {
      method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ ref: form.ref, requested_by: form.by || null, reason: form.reason, requested_at: toIso(form.at) }),
    });
    if (r.ok) { setForm({ ref: "", by: "", reason: "", at: "" }); load(); }
    else setMsg((await r.json().catch(() => ({ detail: r.statusText }))).detail?.toString() ?? "could not be saved");
  };
  const release = async (id: number) => {
    if (READ_ONLY || id < 0) {
      const at = toIso(form.at) ?? new Date().toISOString();
      setLocal((l) => l.map((r) => (r.id === id ? { ...r, released_at: at, active: false, islanding: "allowing (waiting for the gateway)" } : r)));
      return;
    }
    const r = await fetch(`${API}/api/discom/line-clear/${id}/release`, {
      method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ released_at: toIso(form.at) ?? null }),
    });
    if (!r.ok) setMsg((await r.json().catch(() => ({ detail: r.statusText }))).detail?.toString() ?? "could not be saved");
    load();
  };

  const input = "mt-1.5 block h-9 w-full rounded-md border border-[var(--leo-border)] bg-[var(--leo-bg)] px-2.5 text-sm placeholder:text-[var(--leo-text-dim)]";
  const label = "block text-sm font-medium";
  const all = [...local, ...rows];
  const active = all.find((r) => r.active);
  return (
    <div>
      <p className="mb-3 text-sm" style={{ color: active ? "var(--leo-warn)" : "var(--leo-text-dim)" }}>
        {active
          ? `Line clearance ${active.ref || `#${active.id}`} in force: ${active.islanding === "blocked" ? "LEO has confirmed it will not island this LV network." : "waiting for the gateway to confirm."}`
          : "No line clearance in force: in an outage LEO islands this LV network and gives every home an essential supply."}
      </p>
      <div className="grid items-end gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <label className={label}>Permit number<input className={input} placeholder="e.g. LC/HSK/0412" value={form.ref} onChange={(e) => setForm({ ...form, ref: e.target.value })} /></label>
        <label className={label}>Taken by<input className={input} placeholder="e.g. AE, Hosakote O&M" value={form.by} onChange={(e) => setForm({ ...form, by: e.target.value })} /></label>
        <label className={label}>Work<input className={input} placeholder="e.g. LT line repair, pole 14" value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} /></label>
        <label className={label}>At <span className="font-normal text-[var(--leo-text-dim)]">(simulated)</span><input type="datetime-local" className={input} value={form.at} onChange={(e) => setForm({ ...form, at: e.target.value })} /></label>
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <button onClick={take} disabled={!!active} className="h-9 rounded-md bg-[var(--leo-accent)] px-4 text-sm font-semibold text-[var(--leo-on-accent)] transition-[filter] duration-150 hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-50">Take line clearance</button>
        <span className="text-xs text-[var(--leo-text-dim)]">Linemen still test and earth the line as usual: this removes the battery as a source, nothing more.</span>
      </div>
      {msg && <p className="mt-2 text-xs text-[var(--leo-bad)]">{msg}</p>}
      <ul className="mt-4 space-y-2">
        {READ_ONLY && <li className="text-xs text-[var(--leo-text-dim)]">Read-only demo: a clearance taken here stays in this page, and no gateway is attached to confirm it.</li>}
        {all.map((r) => (
          <li key={r.id} className="border-t border-[var(--leo-border)] pt-2 text-sm">
            <span className="font-medium">{r.ref || `Clearance #${r.id}`}</span>
            <span className="text-[var(--leo-text-dim)]"> · taken {ist(r.requested_at)} IST{r.requested_by && ` by ${r.requested_by}`}{r.reason && ` · ${r.reason}`}</span>
            {r.released_at && <span className="ml-2 rounded-full border border-[var(--leo-border)] px-2 py-0.5 text-xs">returned {ist(r.released_at)}</span>}
            <p className="mt-1 text-xs" style={{ color: r.islanding === "blocked" || r.islanding === "allowed" ? "var(--leo-ok)" : "var(--leo-warn)" }}>
              {r.active
                ? (r.gateway.acked_at ? `Islanding blocked: gateway confirmed at ${ist(r.gateway.acked_at)} IST` : "Waiting for the gateway to confirm islanding is blocked")
                : (r.gateway.release_acked_at ? `Islanding allowed again: gateway confirmed at ${ist(r.gateway.release_acked_at)} IST` : "Returned; waiting for the gateway to confirm")}
            </p>
            {r.active && <button onClick={() => release(r.id)} className="mt-1 text-xs underline underline-offset-2 hover:text-[var(--leo-text)]">Return this clearance</button>}
          </li>
        ))}
      </ul>
    </div>
  );
}
