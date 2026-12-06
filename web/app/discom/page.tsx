"use client";

import Link from "next/link";
import DayChart from "@/components/operator/DayChart";
import RunSelect, { LoadState, useRunParam } from "@/components/operator/RunSelect";
import { ReplayBar, useReplay } from "@/components/replay/Replay";
import { useEffect, useRef, useState } from "react";
import { DISCOM_RUNS, Metrics, PAGE, PageHeader, Section, Severity, Tile, ist, useApi } from "@/components/discom/bits";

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


const PLAY_MS = 15_000; // the whole day plays back in 15 s

/** A local clock that sweeps t0..t1 for the playback; independent of the shared replay. */
function usePlayback(t0: number, t1: number) {
  const [now, setNow] = useState<number | null>(null);
  const [playing, setPlaying] = useState(false);
  const [reduced, setReduced] = useState(false);
  const [played, setPlayed] = useState(false);
  const from = useRef(t0);
  useEffect(() => { setReduced(window.matchMedia("(prefers-reduced-motion: reduce)").matches); }, []);
  useEffect(() => { setPlaying(false); setNow(null); setPlayed(false); }, [t0, t1]);
  useEffect(() => {
    if (!playing) return;
    let raf = 0, start = 0;
    const step = (ts: number) => {
      if (!start) start = ts;
      const v = from.current + ((ts - start) * (t1 - t0)) / PLAY_MS;
      if (v >= t1) { setNow(null); setPlaying(false); setPlayed(true); return; }
      setNow(v);
      raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [playing, t0, t1]);
  return {
    now, playing, reduced, played,
    play: () => { from.current = now == null || now >= t1 ? t0 : now; setPlaying(true); },
    pause: () => setPlaying(false),
    seek: (v: number) => { setPlaying(false); setNow(v); },
    reset: () => { setPlaying(false); setNow(null); },
  };
}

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
  const t0 = pts("loading_pct")[0]?.t ?? 0, t1 = pts("loading_pct").at(-1)?.t ?? 1;
  const pb = usePlayback(t0, t1);
  const cursor = follow ? replay.simMs : pb.now;
  const live = cursor != null && cursor < t1; // part way through the day: figures are "so far"

  // Figures up to the cursor, from the same 15-minute intervals the chart draws.
  const upto = (d?.intervals ?? []).filter((i) => cursor == null || new Date(i.ts_end).getTime() <= cursor);
  const stepH = d && d.intervals.length > 1 ? (new Date(d.intervals[1].ts_end).getTime() - new Date(d.intervals[0].ts_end).getTime()) / 3_600_000 : 0.25;
  const soFar = {
    peak: Math.max(0, ...upto.map((i) => i.loading_pct)),
    basePeak: Math.max(0, ...upto.map((i) => i.baseline_loading_pct ?? 0)),
    hours: upto.filter((i) => i.loading_pct > 100).length * stepH,
    baseHours: upto.filter((i) => (i.baseline_loading_pct ?? 0) > 100).length * stepH,
  };
  const peak = live ? soFar.peak : d?.run.peak_loading_pct ?? 0;
  const hours = live ? soFar.hours : d?.run.hours_above_rating ?? 0;
  const at = cursor != null ? new Date(cursor).toLocaleTimeString("en-GB", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit" }) : "";

  const forecast = tm.data?.events ?? [];
  const underway = (e: { start: string; end: string }) =>
    live && cursor! >= new Date(e.start).getTime() && cursor! <= new Date(e.end).getTime();

  return (
    <main id="main-content" className={PAGE}>
      <PageHeader title="Transformer overview" description="How loaded the distribution transformer is, how fast it is ageing, and what LEO changed.">
        <RunSelect runs={DISCOM_RUNS} value={run} onChange={setRun} />
      </PageHeader>

      {open > 0 && (
        <Link href="/discom/actions"
          className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 rounded-lg bg-[var(--leo-notice-bg)] px-5 py-3 text-sm text-[var(--leo-notice-text)] transition-[filter] duration-150 hover:brightness-[0.97]">
          <span><b className="font-semibold">{open} recommendation{open === 1 ? "" : "s"}</b> from this day need{open === 1 ? "s" : ""} a DISCOM decision.</span>
          <span className="font-semibold underline underline-offset-4">Open the action queue</span>
        </Link>
      )}
      <div className="empty:hidden [&>*]:mt-0"><LoadState error={t.error} loading={t.loading} onRetry={() => { t.reload(); tm.reload(); }} /></div>

      {d && (
        <>
          <Metrics>
            <Tile label={live ? `Peak loading by ${at}` : "Peak loading"} value={`${peak.toFixed(0)}%`} tone={peak > 100 ? "bad" : "ok"}
              sub={d.baseline ? `${(live ? soFar.basePeak : d.baseline.peak_loading_pct).toFixed(0)}% without LEO` : `${d.transformer_kva} kVA transformer`} />
            <Tile label={live ? `Hours above rating by ${at}` : "Hours above rating"} value={hours.toFixed(2)} tone={hours > 0 ? "bad" : "ok"}
              sub={d.baseline ? `${(live ? soFar.baseHours : d.baseline.hours_above_rating).toFixed(2)} without LEO` : undefined} />
            <div className={`transition-opacity duration-200 [&>div]:h-full ${live ? "opacity-45" : ""}`}>
              <Tile label="Ageing, equivalent hours" value={d.run.ageing_equivalent_hours.toFixed(1)}
                sub={live ? "Whole day" : d.avoided ? `${d.avoided.ageing_equivalent_hours.toFixed(1)} h avoided against no LEO` : "24 h of life = 24 at rated temperature"} />
            </div>
            <div className={`transition-opacity duration-200 [&>div]:h-full ${live ? "opacity-45" : ""}`}>
              <Tile label="Hot-spot peak" value={`${d.run.hot_spot_max_c.toFixed(0)} °C`} sub={live ? "Whole day" : `Ambient ${d.ambient_c.toFixed(0)} °C, IEEE C57.91 model`} />
            </div>
          </Metrics>

          <Section title="Loading through the day"
            note={`Worst phase, as a share of the transformer's per-phase rating. Above the red line it is overloaded.${d.baseline ? " The shaded band is the load LEO took off." : ""}`}
            action={<div className="[&>div]:m-0 [&>div]:border-0 [&>div]:bg-transparent [&>div]:p-0"><ReplayBar follow={follow} setFollow={setFollow} replay={replay} /></div>}>
            {!follow && !pb.reduced && (
              <div className="mb-4 flex flex-wrap items-center justify-between gap-x-4 gap-y-3">
                <button type="button" onClick={pb.playing ? pb.pause : pb.play}
                  className="h-9 w-[7.5rem] shrink-0 rounded-md bg-[var(--leo-accent)] text-sm font-semibold text-[var(--leo-on-accent)] transition-[filter] duration-150 hover:brightness-110">
                  {pb.playing ? "Pause" : pb.now != null ? "Resume" : pb.played ? "Play again" : "Play the day"}
                </button>
                <input type="range" aria-label="Time of day" className="order-last min-w-0 basis-full sm:order-none sm:basis-0 sm:flex-1" min={t0} max={t1} step={60_000}
                  value={pb.now ?? (pb.played ? t1 : t0)} onChange={(e) => pb.seek(Number(e.target.value))} />
                <span className="min-w-[7.5rem] shrink-0 text-right text-sm tabular-nums">
                  {pb.now == null ? <span className="text-[var(--leo-text-dim)]">Whole day</span> : <><b className="font-semibold">{at}</b> IST</>}
                  {pb.now != null && !pb.playing && (
                    <> · <button type="button" onClick={pb.reset} className="text-[var(--leo-text-dim)] underline underline-offset-2 hover:text-[var(--leo-text)]">Whole day</button></>
                  )}
                </span>
              </div>
            )}
            <DayChart
              label="Transformer loading with and without LEO"
              series={[
                ...(d.baseline ? [{ key: "base", label: "Without LEO", color: "var(--leo-text-dim)", dash: "5 4", points: pts("baseline_loading_pct") }] : []),
                { key: "leo", label: run === "baseline" ? "Run" : "With LEO", color: "var(--leo-accent)", points: pts("loading_pct") },
              ]}
              t0={t0} t1={t1}
              gap={d.baseline ? { from: "base", to: "leo", color: "var(--leo-accent)" } : undefined}
              yMin={0} yMax={Math.max(150, Math.ceil(Math.max(d.run.peak_loading_pct, d.baseline?.peak_loading_pct ?? 0) / 25) * 25)}
              yStep={25} unit="%" refs={[{ v: 100, label: "rating" }]} nowT={cursor}
            />
          </Section>
        </>
      )}

      <Section title="Day-ahead forecast" note="What the forecast issued the evening before expected for this day." flush>
        {tm.error && !t.error && (
          <p role="alert" className="px-5 py-4 text-sm">
            <span className="text-[var(--leo-bad)]">The forecast could not be loaded.</span>{" "}
            <button type="button" onClick={tm.reload} className="font-medium underline underline-offset-2">Try again</button>
          </p>
        )}
        {tm.error && t.error && <p className="px-5 py-4 text-sm text-[var(--leo-text-dim)]">Waiting for the cloud API.</p>}
        {tm.data && forecast.length === 0 && <p className="px-5 py-4 text-sm text-[var(--leo-text-dim)]">No stress events forecast for this day.</p>}
        {forecast.length > 0 && (
          <ul className="leo-rows">
            {forecast.map((e, i) => (
              <li key={i} className={`grid gap-x-6 gap-y-1 transition-colors duration-200 md:grid-cols-[minmax(0,1fr)_auto] ${underway(e) ? "bg-[var(--leo-bad)]/10" : ""}`}>
                <div className="min-w-0">
                  <p className="font-medium">{e.title}</p>
                  {e.why.length > 0 && <p className="mt-0.5 text-sm leading-relaxed text-[var(--leo-text-dim)]">{e.why.join(". ")}</p>}
                </div>
                <div className="flex items-center gap-3 md:flex-col md:items-end md:gap-1.5">
                  <span className="flex items-center gap-2">
                    {underway(e) && <span className="text-xs font-semibold text-[var(--leo-bad)]">Under way</span>}
                    <Severity level={e.severity} />
                  </span>
                  <span className="whitespace-nowrap text-xs tabular-nums text-[var(--leo-text-dim)]">{ist(e.start)} – {ist(e.end).slice(-5)} IST</span>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Section>
    </main>
  );
}
