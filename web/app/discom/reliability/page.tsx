"use client";

import RunSelect, { LoadState, useRunParam } from "@/components/operator/RunSelect";
import { DISCOM_RUNS, Section, Tile, ist, useApi } from "@/components/discom/bits";
import PlannedCuts from "@/components/discom/PlannedCuts";

type Outage = {
  start: string; end: string | null; duration_min: number | null; cause: string | null; planned: boolean; scope: string;
  detected_by: string[]; premises_on_backup: number; critical_premise_minutes_served: number;
  critical_premises_on_backup: { household_id: string; class: string; minutes_served: number }[];
  restoration: { ts: string; batch: number | null; n_premises: number }[];
};
type Reliability = { n_outages: number; notices: { ts: string; scheduled_start?: string; scheduled_end?: string; reason?: string }[]; outages: Outage[] };

export default function Reliability() {
  const [run, setRun] = useRunParam(DISCOM_RUNS, "outage");
  const { data, error, loading, reload } = useApi<Reliability>(`/api/discom/${run}/reliability`);
  return (
    <main id="main-content" className="max-w-4xl p-6">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold">Reliability</h1>
          <p className="text-sm text-[var(--leo-text-dim)]">Outages, who stayed powered, and the order supply came back.</p>
        </div>
        <RunSelect runs={DISCOM_RUNS} value={run} onChange={setRun} />
      </div>
      <Section title="Planned cuts" note="Tell LEO about a scheduled cut. The gateway raises its batteries' reserve ahead of it, and confirms here that it has the notice.">
        <PlannedCuts />
      </Section>
      <LoadState error={error} loading={loading} onRetry={reload} />
      {data && data.outages.length === 0 && (
        <p className="text-sm text-[var(--leo-text-dim)]">No outages in this recording{data.notices.length ? "" : "."}</p>
      )}
      {data?.notices.map((n, i) => (
        <p key={i} className="mb-4 rounded-md border border-[var(--leo-border)] bg-[var(--leo-panel)] p-3 text-sm">
          Load-shedding notice issued {ist(n.ts)} IST for {ist(n.scheduled_start)} to {ist(n.scheduled_end)}. {n.reason}
        </p>
      ))}
      {data?.outages.map((o, i) => (
        <Section key={i} title={`${o.planned ? "Planned cut" : "Outage"} from ${ist(o.start)} IST`}>
          <div className="mb-3 grid grid-cols-2 gap-3 md:grid-cols-4">
            <Tile label="Duration" value={o.duration_min != null ? `${o.duration_min} min` : "ongoing"} sub={`${o.cause ?? "cause unknown"}, ${o.scope}`} />
            <Tile label="Homes on backup" value={String(o.premises_on_backup)} />
            <Tile label="Critical premise-minutes served" value={String(o.critical_premise_minutes_served)} tone={o.critical_premise_minutes_served > 0 ? "ok" : undefined}
              sub={`${o.critical_premises_on_backup.length} critical premise${o.critical_premises_on_backup.length === 1 ? "" : "s"}`} />
            <Tile label="Detected by" value={`${o.detected_by.length} sensors`} sub={o.detected_by.join(", ") || undefined} />
          </div>
          {o.critical_premises_on_backup.length > 0 && (
            <table className="mb-3 w-full text-left text-sm">
              <caption className="sr-only">Critical premises kept on backup</caption>
              <thead className="text-xs text-[var(--leo-text-dim)]"><tr><th className="py-1">Premise</th><th>Class</th><th className="text-right">Minutes served</th></tr></thead>
              <tbody>{o.critical_premises_on_backup.map((p) => (
                <tr key={p.household_id} className="border-t border-[var(--leo-border)]"><td className="py-1 font-mono">{p.household_id}</td><td>{p.class}</td><td className="text-right">{p.minutes_served}</td></tr>
              ))}</tbody>
            </table>
          )}
          {o.restoration.length > 0 && (
            <ol className="text-sm">
              {o.restoration.map((r, j) => (
                <li key={j} className="border-t border-[var(--leo-border)] py-1">
                  {ist(r.ts)} IST: restoration batch {r.batch ?? j}, {r.n_premises} premise{r.n_premises === 1 ? "" : "s"} back on the grid
                </li>
              ))}
            </ol>
          )}
        </Section>
      ))}
    </main>
  );
}
