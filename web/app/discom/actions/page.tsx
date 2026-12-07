"use client";

import { useEffect, useState } from "react";
import RecommendationCard, { Recommendation } from "@/components/recommendations/RecommendationCard";
import DayChart from "@/components/operator/DayChart";
import { RUN_LABEL } from "@/components/operator/RunSelect";
import { DISCOM_RUNS, PAGE, PageHeader, Section } from "@/components/discom/bits";
import { READ_ONLY } from "@/lib/readOnly";

const NEXT_STATUS: Partial<Record<Recommendation["status"], Recommendation["status"]>> = { open: "acknowledged", acknowledged: "dispatched", dispatched: "resolved" };

const SEV_COLOR: Record<string, string> = { high: "var(--leo-bad)", medium: "var(--leo-warn)", low: "var(--leo-ok)" };

const CLOUD_API_URL = process.env.NEXT_PUBLIC_CLOUD_API_URL ?? "http://localhost:8030";
type RecWithRun = Recommendation & { runId: string };
type Loading = Record<string, { ts: number; leo: number; base: number | null }[]>;

/** The evidence a card rests on: transformer loading in the recommendation's window, an hour either side. */
function Evidence({ rec, series }: { rec: RecWithRun; series: Loading[string] | undefined }) {
  if (!series?.length) return null;
  const t0 = new Date(rec.window[0]).getTime() - 3_600_000, t1 = new Date(rec.window[1]).getTime() + 3_600_000;
  const inRange = series.filter((p) => p.ts >= t0 && p.ts <= t1);
  if (inRange.length < 2) return null;
  const max = Math.max(120, ...inRange.map((p) => Math.max(p.leo, p.base ?? 0)));
  return (
    <details className="mt-2">
      <summary className="cursor-pointer text-xs text-[var(--leo-text-dim)] hover:text-[var(--leo-text)]">Transformer loading around this window</summary>
      <div className="mt-2">
        <DayChart label="Transformer loading around the recommendation window" height={170} t0={t0} t1={t1}
          yMin={0} yMax={Math.ceil(max / 50) * 50} yStep={50} unit="%" refs={[{ v: 100, label: "rating" }]}
          series={[
            ...(inRange.some((p) => p.base != null) ? [{ key: "b", label: "Without LEO", color: "var(--leo-text-dim)", dash: "5 4", points: inRange.map((p) => ({ t: p.ts, v: p.base })) }] : []),
            { key: "l", label: "With LEO", color: "var(--leo-accent)", points: inRange.map((p) => ({ t: p.ts, v: p.leo })) },
          ]} />
      </div>
    </details>
  );
}

export default function Actions() {
  const [recs, setRecs] = useState<RecWithRun[]>([]);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [loading2, setLoading2] = useState<Loading>({});

  const load = async () => {
    setFailed(false);
    const all = await Promise.all(
      DISCOM_RUNS.map((runId) =>
        fetch(`${CLOUD_API_URL}/api/recommendations/${runId}`)
          .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
          .then((rows: Recommendation[]) => rows.map((r): RecWithRun => ({ ...r, runId })))
          .catch(() => { setFailed(true); return [] as RecWithRun[]; })
      )
    );
    setRecs(all.flat());
    setLoading(false);
  };
  // READ_ONLY: the status moves on in this browser only (open → acknowledged → dispatched → resolved, as the API does).
  const advanceLocal = (runId: string, recId: string) => setRecs((rs) => rs.map((r) => (r.runId === runId && r.rec_id === recId && NEXT_STATUS[r.status]
    ? { ...r, status: NEXT_STATUS[r.status]! } : r)));
  useEffect(() => {
    load();
    DISCOM_RUNS.forEach((runId) =>
      fetch(`${CLOUD_API_URL}/api/discom/${runId}/transformer`).then((r) => (r.ok ? r.json() : null)).then((d) => {
        if (d) setLoading2((m) => ({ ...m, [runId]: d.intervals.map((i: { ts_end: string; loading_pct: number; baseline_loading_pct: number | null }) => ({ ts: new Date(i.ts_end).getTime(), leo: i.loading_pct, base: i.baseline_loading_pct })) }));
      }).catch(() => {}));
  }, []);

  const groups: [string, RecWithRun[], boolean][] = [
    ["Open", recs.filter((r) => r.status === "open"), false],
    ["In progress", recs.filter((r) => r.status === "acknowledged" || r.status === "dispatched"), false],
    ["Resolved", recs.filter((r) => r.status === "resolved"), true],
  ];
  const SEV_ORDER = { high: 0, medium: 1, low: 2 } as const;
  const open = groups[0][1];

  return (
    <main id="main-content" className={PAGE}>
      <PageHeader title="Action queue" description="What LEO could not fix locally. The operator recommends; the DISCOM decides. Each step is recorded." />
      {!loading && open.length > 0 && (
        <div className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-[var(--leo-border)] bg-[var(--leo-border)] md:grid-cols-4">
          {([["Waiting for a decision", open.length, undefined], ...(["high", "medium", "low"] as const).map((k) => [`${k[0].toUpperCase()}${k.slice(1)} severity`, open.filter((r) => r.severity === k).length, k])] as [string, number, string | undefined][]).map(([label, n, k]) => (
            <div key={label} className="bg-[var(--leo-panel)] px-5 py-4">
              <p className="flex items-center gap-1.5 text-xs font-medium text-[var(--leo-text-dim)]">
                {k && <span className="h-2 w-2 rounded-full" style={{ background: SEV_COLOR[k] }} aria-hidden />}{label}
              </p>
              <p className="mt-2 text-[1.75rem] font-semibold leading-none tabular-nums">{n}</p>
            </div>
          ))}
        </div>
      )}
      {failed && (
        <div role="alert" className="rounded-lg border border-[var(--leo-bad)]/30 bg-[var(--leo-bad)]/10 px-5 py-3 text-sm text-[var(--leo-bad)]">
          {recs.length === 0 ? "Could not reach the cloud API, so the queue is empty. Check that it is running." : "Some recordings failed to load, so the queue may be incomplete."}{" "}
          <button onClick={load} className="font-semibold underline underline-offset-2">Try again</button>
        </div>
      )}
      {loading && <p className="text-sm text-[var(--leo-text-dim)]">Loading…</p>}
      {!loading && recs.length === 0 && !failed && (
        <p className="rounded-lg border border-dashed border-[var(--leo-border)] px-5 py-6 text-sm text-[var(--leo-text-dim)]">No recommendations yet. Run <code>python -m cloud.recommendations</code> after a recorded run.</p>
      )}
      {groups.map(([title, rows, dim]) => rows.length > 0 && (
        <section key={title} className="flex flex-col gap-4">
          <h2 className="text-base font-semibold">{title} <span className="font-normal text-[var(--leo-text-dim)]">· {rows.length}</span></h2>
          <div className={`flex flex-col gap-4 ${dim ? "opacity-70" : ""}`}>
            {DISCOM_RUNS.filter((run) => rows.some((r) => r.runId === run)).map((run) => (
              <Section key={run} title={RUN_LABEL[run] ?? run} flush
                action={<a className="text-sm font-medium text-[var(--leo-accent)] underline-offset-4 hover:underline" href={`${CLOUD_API_URL}/api/recommendations/${run}/export`}>Export JSON</a>}>
                <div className="divide-y divide-[var(--leo-border)]">
                  {rows.filter((r) => r.runId === run)
                    .sort((a, b) => SEV_ORDER[a.severity] - SEV_ORDER[b.severity] || a.window[0].localeCompare(b.window[0]))
                    .map((r) => (
                      <RecommendationCard key={r.rec_id} runId={r.runId} rec={r} onAdvance={dim ? undefined : READ_ONLY ? () => advanceLocal(r.runId, r.rec_id) : load}>
                        <Evidence rec={r} series={loading2[r.runId]} />
                      </RecommendationCard>
                    ))}
                </div>
              </Section>
            ))}
          </div>
        </section>
      ))}
    </main>
  );
}
