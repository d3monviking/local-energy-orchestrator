"use client";

import RunSelect, { LoadState, useRunParam } from "@/components/operator/RunSelect";
import { DISCOM_RUNS, Section, Tile, ist, useApi } from "@/components/discom/bits";

type Ev = {
  event_id: string; phase: string; window_start: string; window_end: string; target_kw: number; value_rs_per_kwh: number;
  n_offered: number; n_holdout: number; n_accepted: number; sms_verified_kwh: number; sms_verified_kw: number;
  holdout_comparison: { offered_mean_kwh: number | null; holdout_mean_kwh: number | null; note: string } | null;
  transformer_peak: { ts_end: string; baseline_kw: number; with_leo_kw: number; verified_reduction_kw: number } | null;
};
type Report = { baseline_method: string; events: Ev[]; automated: { ts: string; kind: string; ac_kw?: number; ac_homes?: string[]; pump_kwh?: number; pump_homes?: string[] }[]; battery_discharged_kwh: number };

const API = process.env.NEXT_PUBLIC_CLOUD_API_URL ?? "http://localhost:8030";

export default function Flexibility() {
  const [run, setRun] = useRunParam(DISCOM_RUNS);
  const { data, error, loading, reload } = useApi<Report>(`/api/discom/${run}/flexibility`);
  const peak = Math.max(0, ...(data?.events ?? []).map((e) => e.transformer_peak?.verified_reduction_kw ?? 0));
  return (
    <main id="main-content" className="max-w-5xl p-6">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold">Flexibility report (DFPO)</h1>
          <p className="text-sm text-[var(--leo-text-dim)]">Verified reduction at the transformer, and how it was measured.</p>
        </div>
        <div className="flex items-center gap-3">
          <RunSelect runs={DISCOM_RUNS} value={run} onChange={setRun} />
          <a className="rounded-md border border-[var(--leo-border)] px-3 py-1.5 text-sm hover:bg-[var(--leo-panel-raised)]" href={`${API}/api/discom/${run}/flexibility?format=csv`}>Download CSV</a>
        </div>
      </div>
      <LoadState error={error} loading={loading} onRetry={reload} />
      {data && (
        <>
          <div className="mb-8 grid grid-cols-2 gap-3 md:grid-cols-4">
            <Tile label="Verified at the transformer" value={`${peak.toFixed(1)} kW`} tone={peak > 0 ? "ok" : undefined} sub="best event, against the same day without LEO" />
            <Tile label="Battery discharged" value={`${data.battery_discharged_kwh.toFixed(0)} kWh`} />
            <Tile label="DR events" value={String(data.events.length)} />
            <Tile label="Automated actions" value={String(data.automated.length)} sub="AC and pump events" />
          </div>
          <Section title="Per event" note={data.baseline_method}>
            {data.events.length === 0 && <p className="text-sm text-[var(--leo-text-dim)]">No DR events in this recording.</p>}
            {data.events.length > 0 && (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <caption className="sr-only">Verified reduction per demand-response event</caption>
                  <thead className="text-xs text-[var(--leo-text-dim)]">
                    <tr><th className="py-1">Event</th><th>Window (IST)</th><th className="text-right">Target kW</th><th className="text-right">Offered / held out</th>
                      <th className="text-right">Accepted</th><th className="text-right">SMS verified kW</th><th className="text-right">At the transformer</th></tr>
                  </thead>
                  <tbody>{data.events.map((e) => (
                    <tr key={e.event_id} className="border-t border-[var(--leo-border)] align-top">
                      <td className="py-1.5 font-mono">{e.event_id}<span className="text-[var(--leo-text-dim)]"> {e.phase}</span></td>
                      <td>{ist(e.window_start)} to {ist(e.window_end).slice(-5)}</td>
                      <td className="text-right">{e.target_kw.toFixed(1)}</td>
                      <td className="text-right">{e.n_offered} / {e.n_holdout}</td>
                      <td className="text-right">{e.n_accepted}</td>
                      <td className="text-right">{e.sms_verified_kw.toFixed(2)}</td>
                      <td className="text-right">{e.transformer_peak ? `${e.transformer_peak.baseline_kw} to ${e.transformer_peak.with_leo_kw} kW (−${e.transformer_peak.verified_reduction_kw})` : "-"}</td>
                    </tr>))}</tbody>
                </table>
              </div>
            )}
          </Section>
          {data.automated.length > 0 && (
            <Section title="Automated demand response">
              <ul className="text-sm">{data.automated.map((a, i) => (
                <li key={i} className="border-t border-[var(--leo-border)] py-1">
                  {ist(a.ts)} IST, {a.kind === "dr_auto_ac" ? `AC event: ${a.ac_homes?.length ?? 0} homes, ${(a.ac_kw ?? 0).toFixed(1)} kW cut in total` : `pump shift: ${a.pump_homes?.length ?? 0} homes, ${(a.pump_kwh ?? 0).toFixed(1)} kWh moved in total`}
                </li>))}</ul>
            </Section>
          )}
        </>
      )}
    </main>
  );
}
