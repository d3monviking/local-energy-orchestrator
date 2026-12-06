"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import RunSelect, { LoadState, getJSON, useRunParam } from "@/components/operator/RunSelect";
import { formatRupees } from "@/lib/format";

const wholeRupees = (rs: number) => `₹${Math.round(rs).toLocaleString("en-IN")}`;

const RUNS = ["normal", "load_shedding", "outage", "surplus", "price_day", "night_charge"];

type LedgerRow = {
  household_id: string; date: string; entry_type: string; deficit_kwh: number | null;
  matched_kwh: number | null; amount_paise: number; payout_scaling_factor: number;
  linked_event_id: string | null; running_balance_paise: number;
};
/** The operator's yearly revenue for the demo transformer (peri-urban, 100 kVA),
 *  from web/public/final_design.json (eval/reports/final_summary.py). */
type Revenue = { dfpo_capacity: number; evening_energy: number; energy_settlement: number; backup_fees: number };
const REVENUE_LINES: { key: keyof Revenue; label: string; note: string }[] = [
  { key: "evening_energy", label: "Evening energy fee", note: "Paid by BESCOM for each kWh the batteries deliver in the evening peak." },
  { key: "dfpo_capacity", label: "DFPO capacity", note: "Paid by BESCOM out of the DFPO penalty it avoids: peak demand taken off the transformer, at ₹2,000 per kW-year." },
  { key: "backup_fees", label: "Backup fees", note: "Paid by critical premises for power through outages." },
];

type LedgerResponse = {
  run_id: string;
  by_stream: { entry_type: string; n_entries: number; total_paise: string }[];
  total_paise: number;
  n_households_paid: number;
  rows: LedgerRow[];
};

const STREAMS: { key: string; label: string; note: string }[] = [
  { key: "dr_incentive", label: "Demand response", note: "Per SMS event, to each home that cut its evening use: what the saved units were worth at that hour's IEX price, or the offer if higher. Paid first." },
  { key: "absorption_payment", label: "Solar stored, ₹2/unit", note: "₹2 for each unit of rooftop solar the batteries store, on top of BESCOM net metering." },
  { key: "backup_fee", label: "Backup power", note: "Charged to critical premises for power during an outage." },
];

export default function SettlementPanel() {
  const [run, setRun] = useRunParam(RUNS);
  const [ledger, setLedger] = useState<LedgerResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showAll, setShowAll] = useState(false);
  const [revenue, setRevenue] = useState<{ lines: Revenue; total: number; paidOut: number } | null>(null);
  useEffect(() => {
    fetch("/final_design.json")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        const op = d?.regions?.peri?.operator;
        if (op) setRevenue({ lines: op.revenue_per_year_rs, total: op.revenue_total_per_year_rs, paidOut: op.paid_to_solar_homes_per_year_rs });
      })
      .catch(() => {});
  }, []);

  const load = useCallback(async () => {
    setError(null);
    setLedger(null);
    try {
      setLedger(await getJSON<LedgerResponse>(`/api/ledger/${run}`));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, [run]);
  useEffect(() => { load(); }, [load]);

  // Only payment types still in use. Old battery-rebate entries (withdrawn) are
  // left out of every total, and the page says how many.
  const rows = useMemo(() => (ledger ? ledger.rows.filter((r) => STREAMS.some((s) => s.key === r.entry_type)) : []), [ledger]);
  const dropped = ledger ? ledger.rows.length - rows.length : 0;

  const streams = useMemo(() => {
    if (!ledger) return [];
    return STREAMS.map((s) => {
      const mine = rows.filter((r) => r.entry_type === s.key);
      const funded = mine.length ? Math.min(...mine.map((r) => r.payout_scaling_factor)) : null;
      return { ...s, n: mine.length, paid: mine.reduce((a, r) => a + r.amount_paise, 0), funded };
    }).filter((s) => s.n > 0);
  }, [ledger, rows]);

  const households = useMemo(() => {
    if (!ledger) return [];
    const by = new Map<string, Record<string, number>>();
    for (const r of rows) {
      const h = by.get(r.household_id) ?? {};
      h[r.entry_type] = (h[r.entry_type] ?? 0) + r.amount_paise;
      by.set(r.household_id, h);
    }
    return [...by.entries()]
      .map(([id, amounts]) => ({ id, amounts, total: Object.values(amounts).reduce((a, b) => a + b, 0) }))
      .sort((a, b) => b.total - a.total || a.id.localeCompare(b.id));
  }, [ledger, rows]);

  const FEE = "backup_fee";
  const payout = rows.filter((r) => r.entry_type !== FEE).reduce((a, r) => a + r.amount_paise, 0);
  const fees = rows.filter((r) => r.entry_type === FEE).reduce((a, r) => a + r.amount_paise, 0);
  const nPaid = households.filter((h) => Object.entries(h.amounts).some(([k, v]) => k !== FEE && v > 0)).length;
  const unfunded = streams.filter((s) => s.funded === 0);
  const cols = streams.map((s) => s.key);
  const shown = showAll ? households : households.slice(0, 20);

  return (
    <main id="main-content" className="mx-auto w-full max-w-[1180px] px-6 pb-16 pt-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[22px] font-semibold leading-tight">Settlement</h1>
          <p className="mt-1 max-w-[72ch] text-sm text-[var(--leo-text-dim)]">
            What each household is paid for the day, worked out the next morning once meter data arrives. Payments are sized from what the
            operator actually earned, so the ledger never promises more than it can pay.
          </p>
        </div>
        <RunSelect runs={RUNS} value={run} onChange={(r) => { setRun(r); setShowAll(false); }} />
      </div>

      <LoadState error={error} loading={!error && !ledger} onRetry={load} />

      {ledger && ledger.rows.length === 0 && (
        <p className="mt-8 text-sm text-[var(--leo-text-dim)]">No payments were recorded for this day.</p>
      )}

      {ledger && ledger.rows.length > 0 && (
        <>
          <section aria-labelledby="totals" className="mt-8">
            <h2 id="totals" className="sr-only">Totals</h2>
            <dl className="flex flex-wrap gap-x-12 gap-y-4">
              <div className="flex flex-col-reverse">
                <dt className="text-[13px] text-[var(--leo-text-dim)]">paid to households</dt>
                <dd className="text-3xl font-semibold">{formatRupees(payout)}</dd>
              </div>
              <div className="flex flex-col-reverse">
                <dt className="text-[13px] text-[var(--leo-text-dim)]">households paid</dt>
                <dd className="text-3xl font-semibold">{nPaid}</dd>
              </div>
              {fees > 0 && (
                <div className="flex flex-col-reverse">
                  <dt className="text-[13px] text-[var(--leo-text-dim)]">backup fees collected</dt>
                  <dd className="text-3xl font-semibold">{formatRupees(fees)}</dd>
                </div>
              )}
            </dl>

            <div className="mt-6 overflow-x-auto">
              <table className="w-full min-w-[640px] text-sm">
                <thead className="text-left text-[13px] text-[var(--leo-text-dim)]">
                  <tr className="border-b border-[var(--leo-border)]">
                    <th className="py-2 pr-4 font-normal">Payment</th>
                    <th className="py-2 pr-4 text-right font-normal">Entries</th>
                    <th className="py-2 pr-4 text-right font-normal">Amount</th>
                    <th className="py-2 pr-4 text-right font-normal">Share of claims paid</th>
                    <th className="py-2 font-normal">What it is for</th>
                  </tr>
                </thead>
                <tbody>
                  {streams.map((s) => (
                    <tr key={s.key} className="border-b border-[var(--leo-border)]">
                      <td className="py-2.5 pr-4 font-medium">{s.label}</td>
                      <td className="py-2.5 pr-4 text-right">{s.n}</td>
                      <td className="py-2.5 pr-4 text-right">{formatRupees(s.paid)}</td>
                      <td className={`py-2.5 pr-4 text-right ${s.funded === 0 ? "text-[var(--leo-warn)]" : ""}`}>
                        {s.funded != null ? `${(s.funded * 100).toFixed(0)}%` : "—"}
                      </td>
                      <td className="py-2.5 text-[var(--leo-text-dim)]">{s.note}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {unfunded.length > 0 && (
              <p className="mt-3 max-w-[72ch] text-sm text-[var(--leo-text-dim)]">
                {unfunded.map((s, i) => (i ? s.label.toLowerCase() : s.label)).join(" and ")} claims are recorded but paid at 0% today. Demand response is paid first from the
                day&apos;s payout budget, and nothing was left for these. The claims stay on record for each household.
              </p>
            )}
            {dropped > 0 && (
              <p className="mt-3 max-w-[72ch] text-sm text-[var(--leo-text-dim)]">
                {dropped} battery-rebate {dropped === 1 ? "entry" : "entries"} from this recording {dropped === 1 ? "is" : "are"} left out: that payment has been withdrawn.
              </p>
            )}
          </section>

          {revenue && (
            <section aria-labelledby="revenue" className="mt-10">
              <h2 id="revenue" className="text-lg font-semibold">Where the operator&apos;s money comes from</h2>
              <p className="mt-1 max-w-[72ch] text-sm text-[var(--leo-text-dim)]">
                Yearly figures for this transformer from the LEO study, at BESCOM&apos;s maximum fee. Households pay nothing; solar homes are paid
                {" "}{wholeRupees(revenue.paidOut)} a year out of this.
              </p>
              <div className="mt-3 overflow-x-auto">
                <table className="w-full min-w-[640px] text-sm">
                  <thead className="text-left text-[13px] text-[var(--leo-text-dim)]">
                    <tr className="border-b border-[var(--leo-border)]">
                      <th className="py-2 pr-4 font-normal">Revenue</th>
                      <th className="py-2 pr-4 text-right font-normal">Per year</th>
                      <th className="py-2 font-normal">Paid by</th>
                    </tr>
                  </thead>
                  <tbody>
                    {REVENUE_LINES.map((l) => (
                      <tr key={l.key} className="border-b border-[var(--leo-border)]">
                        <td className="py-2.5 pr-4 font-medium">{l.label}</td>
                        <td className="py-2.5 pr-4 text-right tabular-nums">{wholeRupees(revenue.lines[l.key])}</td>
                        <td className="py-2.5 text-[var(--leo-text-dim)]">{l.note}</td>
                      </tr>
                    ))}
                    <tr>
                      <td className="py-2.5 pr-4 font-semibold">Total</td>
                      <td className="py-2.5 pr-4 text-right font-semibold tabular-nums">{wholeRupees(revenue.total)}</td>
                      <td />
                    </tr>
                  </tbody>
                </table>
              </div>
            </section>
          )}

          <section aria-labelledby="by-household" className="mt-10">
            <h2 id="by-household" className="text-lg font-semibold">By household</h2>
            <div className="mt-3 overflow-x-auto">
              <table className="w-full min-w-[640px] text-sm">
                <thead className="text-left text-[13px] text-[var(--leo-text-dim)]">
                  <tr className="border-b border-[var(--leo-border)]">
                    <th className="py-2 pr-4 font-normal">Household</th>
                    {cols.map((c) => (
                      <th key={c} className="py-2 pr-4 text-right font-normal">{STREAMS.find((s) => s.key === c)?.label}</th>
                    ))}
                    <th className="py-2 text-right font-normal">Total</th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((h) => (
                    <tr key={h.id} className="border-b border-[var(--leo-border)]">
                      <td className="py-2 pr-4">{h.id}</td>
                      {cols.map((c) => (
                        <td key={c} className="py-2 pr-4 text-right text-[var(--leo-text-dim)]">{h.amounts[c] != null ? formatRupees(h.amounts[c]) : "—"}</td>
                      ))}
                      <td className="py-2 text-right font-medium">{formatRupees(h.total)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {households.length > 20 && (
              <button type="button" onClick={() => setShowAll((v) => !v)}
                className="mt-3 rounded-md border border-[var(--leo-border)] px-3 py-1.5 text-sm hover:bg-[var(--leo-panel-raised)]">
                {showAll ? "Show the top 20" : `Show all ${households.length} households`}
              </button>
            )}
          </section>
        </>
      )}
    </main>
  );
}
