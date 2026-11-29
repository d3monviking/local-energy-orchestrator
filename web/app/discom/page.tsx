"use client";

import Link from "next/link";
import DayChart from "@/components/operator/DayChart";
import RunSelect, { LoadState, useRunParam } from "@/components/operator/RunSelect";
import { ReplayBar, useReplay } from "@/components/replay/Replay";
import { useState } from "react";
import { DISCOM_RUNS, Section, Tile, ist, useApi } from "@/components/discom/bits";

type Summary = { peak_loading_pct: number; hours_above_rating: number; hot_spot_max_c: number; ageing_equivalent_hours: number };
type Transformer = {
  transformer_kva: number; baseline_run: string | null; ambient_c: number; run: Summary; baseline: Summary | null;
  avoided?: { hours_above_rating: number; peak_loading_pct: number; ageing_equivalent_hours: number };
  intervals: { ts_end: string; loading_pct: number; baseline_loading_pct: number | null }[];
};
type Tomorrow = {
  worst_severity: string;
  events: { title: string; severity: string; start: string; end: string; why: string[]; missed?: boolean; actual: { worst: number | null } | null }[];
};
type Rec = { status: string };

const SEV: Record<string, string> = { high: "var(--leo-bad)", medium: "var(--leo-warn)", low: "var(--leo-ok)" };

export default function Overview() {
  const [run, setRun] = useRunParam(DISCOM_RUNS);
  const [follow, setFollow] = useState(false);
  const replay = useReplay(run, follow);
  const t = useApi<Transformer>(`/api/discom/${run}/transformer`);
  const tm = useApi<Tomorrow>(`/api/discom/${run}/tomorrow`);
  const recs = useApi<Rec[]>(`/api/recommendations/${run}`);

  const d = t.data;
  const pts = (key: "loading_pct" | "baseline_loading_pct") =>
    (d?.intervals ?? []).map((i) => ({ t: new Date(i.ts_end).getTime(), v: i[key] }));
  const open = (recs.data ?? []).filter((r) => r.status !== "resolved").length;

  return (
    <main id="main-content" className="max-w-5xl p-6">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold">Transformer overview</h1>
          <p className="text-sm text-[var(--leo-text-dim)]">How loaded the distribution transformer is, how fast it is ageing, and what LEO changed.</p>
        </div>
        <RunSelect runs={DISCOM_RUNS} value={run} onChange={setRun} />
      </div>

      <ReplayBar follow={follow} setFollow={setFollow} replay={replay} />
      <LoadState error={t.error} loading={t.loading} onRetry={t.reload} />

      {d && (
        <>
          <div className="mb-8 grid grid-cols-2 gap-3 md:grid-cols-4">
            <Tile label="Peak loading" value={`${d.run.peak_loading_pct.toFixed(0)}%`} tone={d.run.peak_loading_pct > 100 ? "bad" : "ok"}
              sub={d.baseline ? `${d.baseline.peak_loading_pct.toFixed(0)}% without LEO` : `${d.transformer_kva} kVA transformer`} />
            <Tile label="Hours above rating" value={d.run.hours_above_rating.toFixed(2)} tone={d.run.hours_above_rating > 0 ? "bad" : "ok"}
              sub={d.baseline ? `${d.baseline.hours_above_rating.toFixed(2)} without LEO` : undefined} />
            <Tile label="Ageing (equivalent hours)" value={d.run.ageing_equivalent_hours.toFixed(1)}
              sub={d.avoided ? `${d.avoided.ageing_equivalent_hours.toFixed(1)} h avoided vs no LEO` : "24 h of life = 24 at rated temperature"} />
            <Tile label="Hot-spot peak" value={`${d.run.hot_spot_max_c.toFixed(0)} °C`} sub={`ambient ${d.ambient_c.toFixed(0)} °C, IEEE C57.91 model`} />
          </div>

          <Section title="Loading through the day" note="Worst phase, % of the transformer's per-phase rating. Above the red line the transformer is overloaded.">
            <DayChart
              label="Transformer loading with and without LEO"
              series={[
                ...(d.baseline ? [{ key: "base", label: "Without LEO", color: "#93a1b0", dash: "5 4", points: pts("baseline_loading_pct") }] : []),
                { key: "leo", label: run === "baseline" ? "Run" : "With LEO", color: "#3ba9ff", points: pts("loading_pct") },
              ]}
              t0={pts("loading_pct")[0]?.t ?? 0} t1={pts("loading_pct").at(-1)?.t ?? 1}
              yMin={0} yMax={Math.max(150, Math.ceil(Math.max(d.run.peak_loading_pct, d.baseline?.peak_loading_pct ?? 0) / 25) * 25)}
              yStep={25} unit="%" refs={[{ v: 100, label: "rating" }]} nowT={replay.simMs}
            />
          </Section>
        </>
      )}

      <Section title="Day-ahead forecast" note="What the forecast, issued the evening before, expected for this day.">
        <LoadState error={tm.error} loading={false} onRetry={tm.reload} />
        {tm.data && tm.data.events.length === 0 && <p className="text-sm text-[var(--leo-text-dim)]">No stress events forecast.</p>}
        <ul className="flex flex-col gap-2">
          {tm.data?.events.map((e, i) => (
            <li key={i} className="rounded-lg border border-[var(--leo-border)] bg-[var(--leo-panel)] p-3 text-sm">
              <div className="flex items-center gap-2">
                <span className="inline-block h-2 w-2 rounded-full" style={{ background: SEV[e.severity] ?? "var(--leo-warn)" }} aria-hidden />
                <span className="font-medium">{e.title}</span>
                <span className="text-xs text-[var(--leo-text-dim)]">{ist(e.start)} to {ist(e.end)} IST</span>
              </div>
              {e.why.length > 0 && <p className="mt-1 text-xs text-[var(--leo-text-dim)]">{e.why.join(". ")}</p>}
            </li>
          ))}
        </ul>
      </Section>

      <p className="text-sm">
        <Link className="underline" href={`/discom/actions?run=${run}`}>{open} open recommendation{open === 1 ? "" : "s"}</Link>
        <span className="text-[var(--leo-text-dim)]"> need a DISCOM decision.</span>
      </p>
    </main>
  );
}
