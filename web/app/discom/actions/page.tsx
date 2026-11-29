"use client";

import { useEffect, useState } from "react";
import RecommendationCard, { Recommendation } from "@/components/recommendations/RecommendationCard";
import DayChart from "@/components/operator/DayChart";
import { RUN_LABEL } from "@/components/operator/RunSelect";
import { DISCOM_RUNS, Section } from "@/components/discom/bits";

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
    <details className="mt-1 rounded-b-lg border border-t-0 border-[var(--leo-border)] bg-[var(--leo-panel)] px-4 py-2">
      <summary className="cursor-pointer text-xs text-[var(--leo-text-dim)]">Evidence: transformer loading around this window</summary>
      <div className="mt-2">
        <DayChart label="Transformer loading around the recommendation window" height={170} t0={t0} t1={t1}
          yMin={0} yMax={Math.ceil(max / 50) * 50} yStep={50} unit="%" refs={[{ v: 100, label: "rating" }]}
          series={[
            ...(inRange.some((p) => p.base != null) ? [{ key: "b", label: "Without LEO", color: "#93a1b0", dash: "5 4", points: inRange.map((p) => ({ t: p.ts, v: p.base })) }] : []),
            { key: "l", label: "With LEO", color: "#3ba9ff", points: inRange.map((p) => ({ t: p.ts, v: p.leo })) },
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

  return (
    <main id="main-content" className="max-w-3xl p-6">
      <h1 className="text-lg font-semibold">Action queue</h1>
      <p className="mb-2 text-sm text-[var(--leo-text-dim)]">
        What LEO could not fix locally. The operator recommends; the DISCOM decides. Each step is recorded.
      </p>
      <p className="mb-6 text-sm">
        <a className="underline" href={`${CLOUD_API_URL}/api/recommendations/normal/export`}>Export JSON</a>
        <span className="text-[var(--leo-text-dim)]"> (peak day; use another run id in the URL for the others)</span>
      </p>
      {failed && (
        <div role="alert" className="mb-4 rounded-md bg-[var(--leo-bad)]/15 px-3 py-2 text-sm text-[var(--leo-bad)]">
          Some runs failed to load. <button onClick={load} className="underline">Retry</button>
        </div>
      )}
      {loading && <p className="text-sm text-[var(--leo-text-dim)]">Loading…</p>}
      {!loading && recs.length === 0 && !failed && (
        <p className="text-sm text-[var(--leo-text-dim)]">No recommendations yet. Run <code>python -m cloud.recommendations</code> after a recorded run.</p>
      )}
      {groups.map(([title, rows, dim]) => rows.length > 0 && (
        <Section key={title} title={`${title} (${rows.length})`}>
          <div className={`flex flex-col gap-3 ${dim ? "opacity-60" : ""}`}>
            {rows.map((r) => (
              <div key={`${r.runId}-${r.rec_id}`}>
                <p className="mb-1 text-xs text-[var(--leo-text-dim)]">{RUN_LABEL[r.runId] ?? r.runId}</p>
                <RecommendationCard runId={r.runId} rec={r} onAdvance={dim ? undefined : load} />
                <Evidence rec={r} series={loading2[r.runId]} />
              </div>
            ))}
          </div>
        </Section>
      ))}
    </main>
  );
}
