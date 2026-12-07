"use client";

import RunSelect, { LoadState, useRunParam } from "@/components/operator/RunSelect";
import { DISCOM_RUNS, Metrics, PAGE, PageHeader, Section, Tile, ist, useApi } from "@/components/discom/bits";
import PlannedCuts from "@/components/discom/PlannedCuts";
import LineClear from "@/components/discom/LineClear";

type Outage = {
  start: string; end: string | null; duration_min: number | null; cause: string | null; planned: boolean; scope: string;
  detected_by: string[]; premises_on_backup: number; critical_premise_minutes_served: number;
  critical_premises_on_backup: { household_id: string; class: string; minutes_served: number }[];
  restoration: { ts: string; batch: number | null; n_premises: number }[];
  /** Community islanding: every other home on an essential supply, its smart meter held to cap_w. */
  essential_supply: {
    islanded: boolean; blocked_by_line_clear: boolean; homes: number | null; cap_w: number | null; start: string | null;
    end: string | null; end_reason: string | null; customer_hours: number | null; energy_kwh: number | null;
    limit_w_by_phase?: Record<string, number> | null;
  } | null;
};
type Reliability = { n_outages: number; notices: { ts: string; scheduled_start?: string; scheduled_end?: string; reason?: string }[]; outages: Outage[] };

const CAUSE: Record<string, string> = { upstream_fault: "Fault upstream", load_shedding: "Load-shedding" };
const words = (c: string) => { const t = c.replaceAll("_", " "); return t.charAt(0).toUpperCase() + t.slice(1); };
const scopeText = (s: string) => (s === "upstream" ? "all phases" : s.startsWith("phase:") ? `phase ${s.slice(6)}` : s.replaceAll("_", " "));
/** "SEN-BUSBAR-R" -> "busbar R", "SEN-FAREND-Y" -> "far end Y", "INV-B" -> "inverter B". */
const detector = (id: string) => {
  const m = id.match(/^SEN-(BUSBAR|FAREND)-([RYB])$/);
  if (m) return `${m[1] === "BUSBAR" ? "busbar" : "far end"} ${m[2]}`;
  const inv = id.match(/^INV-([RYB])$/);
  return inv ? `inverter ${inv[1]}` : id;
};
const detectorsSummary = (ids: string[]) => {
  const inverters = ids.filter((i) => i.startsWith("INV-")).length;
  const sensors = ids.length - inverters;
  return [sensors && `${sensors} sensor${sensors === 1 ? "" : "s"}`, inverters && `${inverters} inverter${inverters === 1 ? "" : "s"}`].filter(Boolean).join(" + ") || "—";
};

export default function Reliability() {
  const [run, setRun] = useRunParam(DISCOM_RUNS, "load_shedding");
  const { data, error, loading, reload } = useApi<Reliability>(`/api/discom/${run}/reliability`);
  return (
    <main id="main-content" className={PAGE}>
      <PageHeader title="Reliability" description="Outages, who stayed powered, and the order supply came back.">
        <RunSelect runs={DISCOM_RUNS} value={run} onChange={setRun} />
      </PageHeader>
      <div className="empty:hidden [&>*]:mt-0"><LoadState error={error} loading={loading} onRetry={reload} /></div>
      {data && data.outages.length === 0 && data.notices.length === 0 && (
        <p className="rounded-lg border border-dashed border-[var(--leo-border)] px-5 py-6 text-sm text-[var(--leo-text-dim)]">
          No outages in this recording. Pick the unplanned-outage or load-shedding day to see how LEO kept premises powered.
        </p>
      )}
      {data && data.notices.length > 0 && (
        <Section title="Load-shedding notices" flush>
          <ul className="leo-rows text-sm">
            {data.notices.map((n, i) => (
              <li key={i}>
                <span className="font-medium tabular-nums">{ist(n.scheduled_start)} – {ist(n.scheduled_end).slice(-5)} IST</span>
                <span className="text-[var(--leo-text-dim)]">, issued {ist(n.ts)} IST.</span> {n.reason}
              </li>
            ))}
          </ul>
        </Section>
      )}
      {data?.outages.map((o, i) => (
        <Section key={i} title={`${o.planned ? "Planned cut" : "Outage"} from ${ist(o.start)} IST`} flush>
          <Metrics flush>
            <Tile label="Duration" value={o.duration_min != null ? `${o.duration_min} min` : "Ongoing"}
              sub={`${o.cause ? CAUSE[o.cause] ?? words(o.cause) : "Cause unknown"}, ${scopeText(o.scope)}`} />
            <Tile label="Homes on backup" value={String(o.premises_on_backup)} />
            <Tile label="Critical premise-minutes served" value={String(o.critical_premise_minutes_served)} tone={o.critical_premise_minutes_served > 0 ? "ok" : undefined}
              sub={`${o.critical_premises_on_backup.length} critical premise${o.critical_premises_on_backup.length === 1 ? "" : "s"}`} />
            {o.essential_supply && (
              <Tile label="Homes on essential supply"
                value={o.essential_supply.islanded ? String(o.essential_supply.homes ?? 0) : "None"}
                tone={o.essential_supply.islanded ? "ok" : "warn"}
                sub={o.essential_supply.islanded
                  ? (o.essential_supply.limit_w_by_phase && Object.keys(o.essential_supply.limit_w_by_phase).length
                      ? `${Math.round(Math.min(...Object.values(o.essential_supply.limit_w_by_phase)))}–${Math.round(Math.max(...Object.values(o.essential_supply.limit_w_by_phase)))} W each (cap ${o.essential_supply.cap_w ?? 150} W)`
                      : `${o.essential_supply.cap_w ?? 150} W each (lights, fans, phones)`) +
                    (o.essential_supply.customer_hours != null ? ` · ${o.essential_supply.customer_hours.toFixed(0)} home-hours` : "") +
                    (o.essential_supply.end_reason === "battery at its backup floor" ? " · until the batteries ran low" : "")
                  : "Not islanded: a line clearance was in force"} />
            )}
            <Tile label="Detected by" value={detectorsSummary(o.detected_by)} sub={o.detected_by.map(detector).join(", ") || undefined} />
          </Metrics>
          <div className="grid lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
            {o.critical_premises_on_backup.length > 0 && (
              <table className="leo-table">
                <caption className="sr-only">Critical premises kept on backup</caption>
                <thead><tr><th>Critical premise</th><th>Class</th><th className="num">Minutes served</th></tr></thead>
                <tbody>{o.critical_premises_on_backup.map((p) => (
                  <tr key={p.household_id}><td className="font-mono text-sm">{p.household_id}</td><td>{words(p.class)}</td><td className="num">{p.minutes_served}</td></tr>
                ))}</tbody>
              </table>
            )}
            {o.restoration.length > 0 && (
              <div className="border-t border-[var(--leo-border)] lg:border-l lg:border-t-0">
                <h3 className="border-b border-[var(--leo-border)] bg-[var(--leo-bg)] px-5 py-2 text-xs font-medium text-[var(--leo-text-dim)]">Restoration order</h3>
                <ol className="leo-rows text-sm">
                  {o.restoration.map((r, j) => (
                    <li key={j}>
                      <span className="tabular-nums font-medium">{ist(r.ts).slice(-5)} IST</span>
                      <span className="text-[var(--leo-text-dim)]"> · batch {r.batch ?? j}</span>
                      <span className="block text-sm">{r.n_premises} premise{r.n_premises === 1 ? "" : "s"} back on the grid</span>
                    </li>
                  ))}
                </ol>
              </div>
            )}
          </div>
        </Section>
      ))}
      <Section title="Line clearance"
        note="When your linemen work on this DT's LT lines, take the line clearance here. LEO then never runs the network from its batteries in an outage until you return it. Critical premises keep their own backup circuit.">
        <LineClear />
      </Section>
      <Section title="Announce a planned cut"
        note="Tell LEO about a scheduled cut. The gateway raises its batteries' reserve ahead of it and confirms here that it has the notice. Households are told by SMS and in the app.">
        <PlannedCuts />
      </Section>
    </main>
  );
}
