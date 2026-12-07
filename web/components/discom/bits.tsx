"use client";

import { useCallback, useEffect, useState } from "react";
import { getJSON } from "@/components/operator/RunSelect";

export const DISCOM_RUNS = ["normal", "outage", "load_shedding", "surplus", "price_day", "night_charge"];

/** Every DISCOM page's main column. */
export const PAGE = "mx-auto flex w-full max-w-[1200px] flex-col gap-6 px-5 pb-16 pt-6 lg:px-10 lg:pt-9";

/** Title, one line of purpose, and the page's controls, ruled off from the content. */
export function PageHeader({ title, description, children }: { title: string; description: string; children?: React.ReactNode }) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3 border-b border-[var(--leo-border)] pb-5">
      <div className="min-w-0 max-w-[80ch]">
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        <p className="mt-1 text-[var(--leo-text-dim)]">{description}</p>
      </div>
      {children && <div className="flex w-full min-w-0 flex-wrap items-center gap-3 sm:w-auto">{children}</div>}
    </header>
  );
}

/** A row of figures in one ruled strip. `flush` drops the outer frame, for the top of a panel. */
export function Metrics({ children, flush }: { children: React.ReactNode; flush?: boolean }) {
  return (
    <div className={`grid grid-cols-2 gap-px bg-[var(--leo-border)] md:grid-cols-4 ${flush
      ? "border-b border-[var(--leo-border)]"
      : "overflow-hidden rounded-lg border border-[var(--leo-border)]"}`}>
      {children}
    </div>
  );
}

export function Tile({ label, value, sub, tone }: { label: string; value: string; sub?: string; tone?: "ok" | "bad" | "warn" }) {
  const color = tone ? `var(--leo-${tone})` : "var(--leo-text)";
  return (
    <div className="flex flex-col bg-[var(--leo-panel)] px-5 py-4 min-h-[6.5rem]">
      <p className="min-h-[2rem] text-xs font-medium text-[var(--leo-text-dim)] md:min-h-0">{label}</p>
      <p className="mt-2 text-[1.75rem] font-semibold leading-none tracking-tight tabular-nums" style={{ color }}>{value}</p>
      {sub && <p className="mt-2 text-xs text-[var(--leo-text-dim)]">{sub}</p>}
    </div>
  );
}

/** A titled panel. `flush` lets a table or row list run to its edges. */
export function Section({ title, children, note, action, flush, footer }: {
  title: string; children: React.ReactNode; note?: string; action?: React.ReactNode; flush?: boolean; footer?: React.ReactNode;
}) {
  return (
    <section className="overflow-hidden rounded-lg border border-[var(--leo-border)] bg-[var(--leo-panel)]">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-b border-[var(--leo-border)] px-5 py-3">
        <div className="min-w-0 max-w-[80ch]">
          <h2 className="text-base font-semibold">{title}</h2>
          {note && <p className="mt-0.5 text-xs text-[var(--leo-text-dim)]">{note}</p>}
        </div>
        {action}
      </div>
      <div className={flush ? "" : "p-5"}>{children}</div>
      {footer && <p className="border-t border-[var(--leo-border)] bg-[var(--leo-bg)] px-5 py-3 text-xs leading-relaxed text-[var(--leo-text-dim)]">{footer}</p>}
    </section>
  );
}

const SEVERITY: Record<string, [string, string]> = {
  high: ["High", "var(--leo-bad)"], medium: ["Medium", "var(--leo-warn)"], low: ["Low", "var(--leo-ok)"],
};

/** A written severity with its colour, as on the action queue's cards. */
export function Severity({ level }: { level: string }) {
  const [label, color] = SEVERITY[level] ?? [level, "var(--leo-warn)"];
  return (
    <span className="inline-flex shrink-0 items-center gap-1.5 rounded-full border border-[var(--leo-border)] px-2 py-0.5 text-xs font-normal">
      <span className="h-2 w-2 rounded-full" style={{ background: color }} aria-hidden />
      {label}
    </span>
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
