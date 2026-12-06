"use client";

import RunSelect, { LoadState, useRunParam } from "@/components/operator/RunSelect";
import { DISCOM_RUNS, Metrics, PAGE, PageHeader, Section, Tile, ist, useApi } from "@/components/discom/bits";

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
    <main id="main-content" className={PAGE}>
      <PageHeader title="Flexibility report (DFPO)" description="Verified reduction at the transformer, and how it was measured.">
        <RunSelect runs={DISCOM_RUNS} value={run} onChange={setRun} />
        <a className="rounded-md border border-[var(--leo-border)] bg-[var(--leo-panel)] px-3 py-1.5 text-sm font-medium hover:bg-[var(--leo-panel-raised)]"
          href={`${API}/api/discom/${run}/flexibility?format=csv`}>Download CSV</a>
      </PageHeader>
      <div className="empty:hidden [&>*]:mt-0"><LoadState error={error} loading={loading} onRetry={reload} /></div>
      {data && (
        <>
          <Metrics>
            <Tile label="Verified at the transformer" value={`${peak.toFixed(1)} kW`} tone={peak > 0 ? "ok" : undefined} sub="Best event, against the same day without LEO" />
            <Tile label="Battery discharged" value={`${data.battery_discharged_kwh.toFixed(0)} kWh`} />
            <Tile label="Demand-response events" value={String(data.events.length)} sub="SMS offers" />
            <Tile label="Automated actions" value={String(data.automated.length)} sub="Smart-plug shifts" />
          </Metrics>
          <Section title="Per event" note="Each SMS offer, and what it took off the transformer peak." flush footer={<><span className="font-medium text-[var(--leo-text)]">How it is measured. </span>{data.baseline_method}</>}>
            {data.events.length === 0 && <p className="px-5 py-4 text-sm text-[var(--leo-text-dim)]">No demand-response events in this recording.</p>}
            {data.events.length > 0 && (
              <div className="overflow-x-auto">
                <table className="leo-table min-w-[700px] [&_th]:!whitespace-normal [&_th]:align-bottom [&_th]:!px-4 [&_td]:!px-4 [&_th:first-child]:!pl-5 [&_td:first-child]:!pl-5 [&_th:last-child]:!pr-5 [&_td:last-child]:!pr-5">
                  <caption className="sr-only">Verified reduction per demand-response event</caption>
                  <thead>
                    <tr><th>Event</th><th>Window (IST)</th><th className="num">Target kW</th><th className="num">Offered / held out</th>
                      <th className="num">Accepted</th><th className="num">SMS verified kW</th><th className="num">Peak kW, without → with</th><th className="num">Cut at transformer</th></tr>
                  </thead>
                  <tbody>{data.events.map((e) => (
                    <tr key={e.event_id}>
                      <td className="whitespace-nowrap font-mono text-sm">{e.event_id}<span className="text-[var(--leo-text-dim)]"> {e.phase}</span></td>
                      <td className="whitespace-nowrap">{ist(e.window_start)}–{ist(e.window_end).slice(-5)}</td>
                      <td className="num">{e.target_kw.toFixed(1)}</td>
                      <td className="num">{e.n_offered} / {e.n_holdout}</td>
                      <td className="num">{e.n_accepted}</td>
                      <td className="num">{e.sms_verified_kw.toFixed(2)}</td>
                      <td className="num whitespace-nowrap">{e.transformer_peak ? `${e.transformer_peak.baseline_kw.toFixed(1)} → ${e.transformer_peak.with_leo_kw.toFixed(1)}` : "—"}</td>
                      <td className="num whitespace-nowrap font-semibold text-[var(--leo-ok)]">{e.transformer_peak ? `−${e.transformer_peak.verified_reduction_kw.toFixed(1)} kW` : "—"}</td>
                    </tr>))}</tbody>
                </table>
              </div>
            )}
          </Section>
          {data.automated.length > 0 && (
            <Section title="Automated demand response" note="Smart plugs moving enrolled homes' pumps, washers and EVs to the midday solar slot, without an SMS offer or payment." flush>
              <ul className="leo-rows text-sm">{data.automated.map((a, i) => (
                <li key={i} className="grid gap-x-6 sm:grid-cols-[9rem_minmax(0,1fr)]">
                  <span className="tabular-nums font-medium">{ist(a.ts)} IST</span>
                  <span>{a.kind === "dr_auto_ac" ? `AC event: ${a.ac_homes?.length ?? 0} homes, ${(a.ac_kw ?? 0).toFixed(1)} kW cut in total` : `Smart-plug shift (pumps, washers, EVs): ${a.pump_homes?.length ?? 0} homes, ${(a.pump_kwh ?? 0).toFixed(1)} kWh moved to midday`}</span>
                </li>))}</ul>
            </Section>
          )}
        </>
      )}
    </main>
  );
}
