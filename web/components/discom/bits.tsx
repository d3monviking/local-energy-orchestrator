"use client";

import { useCallback, useEffect, useState } from "react";
import { getJSON } from "@/components/operator/RunSelect";

export const DISCOM_RUNS = ["normal", "outage", "load_shedding", "surplus"];

export function Tile({ label, value, sub, tone }: { label: string; value: string; sub?: string; tone?: "ok" | "bad" | "warn" }) {
  const color = tone ? `var(--leo-${tone})` : "var(--leo-text)";
  return (
    <div className="rounded-lg border border-[var(--leo-border)] bg-[var(--leo-panel)] p-4">
      <p className="text-xs text-[var(--leo-text-dim)]">{label}</p>
      <p className="mt-1 text-xl font-semibold" style={{ color }}>{value}</p>
      {sub && <p className="mt-1 text-xs text-[var(--leo-text-dim)]">{sub}</p>}
    </div>
  );
}

export function Section({ title, children, note }: { title: string; children: React.ReactNode; note?: string }) {
  return (
    <section className="mb-8">
      <h2 className="text-sm font-medium text-[var(--leo-text-dim)]">{title}</h2>
      {note && <p className="mb-2 text-xs text-[var(--leo-text-dim)]">{note}</p>}
      <div className="mt-2">{children}</div>
    </section>
  );
}

export const ist = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", hour12: false, day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }) : "-";

/** One GET against the DISCOM API, refetched when the path changes. */
export function useApi<T>(path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const load = useCallback(() => {
    if (!path) return;
    setLoading(true);
    setError(null);
    getJSON<T>(path).then(setData).catch((e) => setError(String(e.message ?? e))).finally(() => setLoading(false));
  }, [path]);
  useEffect(load, [load]);
  return { data, error, loading, reload: load };
}
