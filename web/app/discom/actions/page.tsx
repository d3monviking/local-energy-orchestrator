"use client";

import { useEffect, useState } from "react";
import RecommendationCard, { Recommendation } from "@/components/recommendations/RecommendationCard";
import { DISCOM_RUNS, Section } from "@/components/discom/bits";

const CLOUD_API_URL = process.env.NEXT_PUBLIC_CLOUD_API_URL ?? "http://localhost:8030";
type RecWithRun = Recommendation & { runId: string };

export default function Actions() {
  const [recs, setRecs] = useState<RecWithRun[]>([]);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);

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
  useEffect(() => { load(); }, []);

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
            {rows.map((r) => <RecommendationCard key={`${r.runId}-${r.rec_id}`} runId={r.runId} rec={r} onAdvance={dim ? undefined : load} />)}
          </div>
        </Section>
      ))}
    </main>
  );
}
