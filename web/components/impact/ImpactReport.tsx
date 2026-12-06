"use client";

/**
 * Impact & economics for the final design, against no LEO, in three
 * settings (rural, peri-urban, urban). Every figure comes from
 * /final_design.json (web/public, written by eval/reports/final_summary.py
 * from the year sweeps; docs/results_r5.md J.5–J.9). Nothing is computed
 * from economics.yaml here: the report settings differ from its defaults.
 */

import { useEffect, useState } from "react";
import { PAGE, PageHeader } from "@/components/discom/bits";

type Pair = { no_leo: number; leo: number };
type Region = {
  name: string;
  reliability: {
    dt_failure_pct_per_year: Pair; evening_peak_kw_mean: Pair; evening_peak_kw_max: Pair; overload_kvah_per_year: Pair;
    undervoltage_customer_hours_per_year: Pair; dt_life_years: Pair; upgrade_deferred_years: number;
    critical_premise_availability_pct: number; verified_peak_cut_kw: number; dt_and_lt_losses_kwh_per_year: Pair;
  };
  operator: {
    capex_rs: Record<string, number>; capex_total_rs: number; revenue_per_year_rs: Record<string, number>;
    revenue_total_per_year_rs: number; opex_per_year_rs: number; paid_to_solar_homes_per_year_rs: number;
    net_cash_per_year_rs: number; npv_rs: number; irr_pct: number; payback_years: number; cost_per_household_month_rs: number;
  };
  bescom: {
    power_purchase_saved_per_year_rs: number; of_which_upstream_losses_avoided_per_year_rs: number;
    dfpo_penalty_avoided_per_year_rs: number; dt_failures_avoided_per_year_rs: number; upgrade_deferral_pv_rs: number;
    max_fee_rs_per_evening_kwh: number; keeps_npv_if_operator_needs_12pct_rs: number; fee_for_12pct_rs_per_kwh: number;
    keeps_npv_if_operator_needs_14pct_rs: number; fee_for_14pct_rs_per_kwh: number; kerc_trc_ratio: number;
  };
  households: {
    upfront_cost_rs: number; monthly_charge_rs: number; tariff_change: string; solar_homes_paid_per_year_rs: number;
    critical_premises_backup_fees_per_year_rs: number; plug_homes: string;
  };
  renewables: {
    battery_charge_in_solar_hours_share: number; evening_gap_share_of_daily_draw: Pair;
    rooftop_solar_kept_local_kwh_per_year: number; flexible_load_moved_to_solar_hours_kwh_per_year: number;
  };
  plug_uptake_sensitivity: {
    uptake_pct: number; plugs: number; kwh_moved_per_year: number; dt_failure_pct: number;
    operator_npv_rs: number; operator_irr_pct: number; bescom_keeps_at_12pct_rs: number;
  }[];
};
type Range = [number, number];
type FinalDesign = {
  design: Record<string, string>;
  settings: {
    horizon_years: number; discount_rate: number; dfpo_rs_per_kw_year: number; battery_rs_per_kwh: number; inverter: string;
    battery_life_years: number; operator_figures_at: string; simulated_days: number; note: string;
  };
  regions: Record<string, Region>;
  scale_per_1000_dts: {
    investment_cr: Range; power_purchase_saved_cr_per_year: Range; upstream_losses_avoided_cr_per_year: Range;
    bescom_keeps_10yr_npv_cr_at_12pct: Range; peak_cut_mw: Range; not_counted_avoided_new_capacity_cr_per_year: Range;
    notes: string;
  };
};

const REGION_ORDER = ["rural", "peri", "urban"];
const DESIGN_UPTAKE_PCT = 30;   // the plug uptake the headline figures assume (the matching sensitivity row)

const rs = (x: number | null | undefined) => {
  if (x == null || Number.isNaN(x)) return "—";
  const sign = x < 0 ? "−" : "";
  const a = Math.abs(x);
  if (a >= 1e7) return `${sign}₹${(a / 1e7).toFixed(2)} Cr`;
  if (a >= 1e5) return `${sign}₹${(a / 1e5).toFixed(2)} L`;
  return `${sign}₹${a.toLocaleString("en-IN", { maximumFractionDigits: 0 })}`;
};
const num = (x: number | null | undefined, digits = 0) =>
  x == null || Number.isNaN(x) ? "—" : x.toLocaleString("en-IN", { maximumFractionDigits: digits, minimumFractionDigits: digits });
const cut = (p: Pair) => (p.no_leo ? Math.round((1 - p.leo / p.no_leo) * 100) : 0);
const range = ([lo, hi]: Range, digits = 0) => (lo === hi ? num(lo, digits) : `${num(lo, digits)}–${num(hi, digits)}`);

const CAPEX: Record<string, string> = {
  battery_packs: "Battery packs", inverters: "Inverter", installation: "Installation",
  sensors_and_gateways: "Sensors, CTs, gateway", backup_circuit: "Backup circuit + meters",
  solar_shift_plugs: "Smart plugs (free to homes)", registration_setup: "Aggregator registration (share)",
};
const REVENUE: Record<string, string> = {
  evening_energy: "Evening energy fee", dfpo_capacity: "DFPO capacity", backup_fees: "Backup fees",
  energy_settlement: "Energy settlement",
};

const rupee = (t: string) => t.replace(/\bRs\.? ?/g, "₹");   // the JSON's text uses "Rs"
const card = "overflow-hidden rounded-lg border border-[var(--leo-border)] bg-[var(--leo-panel)] p-5";
const dim = "text-[var(--leo-text-dim)]";
/** Figures sit in one ruled strip: hairline gaps between white cells. */
const strip = "grid gap-px overflow-hidden rounded-lg border border-[var(--leo-border)] bg-[var(--leo-border)]";
const cell = "bg-[var(--leo-panel)] px-5 py-4";

function Headline({ label, value, sub, tone }: { label: string; value: string; sub: string; tone?: "ok" }) {
  return (
    <div className={`${cell} flex flex-col`}>
      <p className={`text-xs font-medium ${dim}`}>{label}</p>
      <p className={`mt-2 whitespace-nowrap text-[1.75rem] font-semibold leading-none tracking-tight tabular-nums ${tone === "ok" ? "text-[var(--leo-ok)]" : ""}`}>{value}</p>
      <p className={`mt-2 text-xs ${dim}`}>{sub}</p>
    </div>
  );
}

function Kpi({ title, pair, unit, digits = 0, better, note }: {
  title: string; pair: Pair; unit?: string; digits?: number; better?: string; note?: string;
}) {
  return (
    <div className={`${cell} flex flex-col`}>
      <p className={`min-h-[2.25rem] text-xs font-medium ${dim}`}>{title}{unit && <span className="font-normal">, {unit}</span>}</p>
      <p className="mt-2 whitespace-nowrap text-2xl font-semibold leading-none tabular-nums">
        <span className={`text-base font-medium ${dim}`}>{num(pair.no_leo, digits)}</span>
        <span className={`mx-1.5 text-base font-normal ${dim}`} aria-label="to">→</span>
        {num(pair.leo, digits)}
      </p>
      {better && <p className="mt-2 text-xs font-semibold text-[var(--leo-ok)]">{better}</p>}
      {note && <p className={`mt-1 text-xs ${dim}`}>{note}</p>}
    </div>
  );
}

function Single({ title, value, unit, note }: { title: string; value: string; unit?: string; note?: string }) {
  return (
    <div className={`${cell} flex flex-col`}>
      <p className={`min-h-[2.25rem] text-xs font-medium ${dim}`}>{title}{unit && <span className="font-normal">, {unit}</span>}</p>
      <p className="mt-2 text-2xl font-semibold leading-none tabular-nums">{value}</p>
      {note && <p className={`mt-2 text-xs ${dim}`}>{note}</p>}
    </div>
  );
}

function Rows({ rows, total }: { rows: [string, string, boolean?][]; total?: [string, string, "ok" | undefined] }) {
  return (
    <table className="w-full text-sm">
      <tbody>
        {rows.map(([k, v, sub]) => (
          <tr key={k} className="border-b border-[var(--leo-border)]/50">
            <td className={`py-1 ${dim} ${sub ? "pl-4 text-xs" : ""}`}>{k}</td>
            <td className={`py-1 text-right tabular-nums ${sub ? `text-xs ${dim}` : ""}`}>{v}</td>
          </tr>
        ))}
        {total && (
          <tr>
            <td className="py-1.5 font-medium">{total[0]}</td>
            <td className={`py-1.5 text-right font-semibold tabular-nums ${total[2] === "ok" ? "text-[var(--leo-ok)]" : ""}`}>{total[1]}</td>
          </tr>
        )}
      </tbody>
    </table>
  );
}

/** The final design on DTs whose phases BESCOM rebalanced first, after LEO's
 *  imbalance card (docs/results_r5.md J.10, 2026-12-06). Not in final_design.json
 *  yet; "as found" figures there are the main ones. NPV and BESCOM's share in Rs. */
const REBALANCED: Record<string, { failures: { no_leo: number; leo: number }; npv_rs: number; irr_pct: number; bescom_keeps_rs: number }> = {
  rural: { failures: { no_leo: 3.81, leo: 0.85 }, npv_rs: 779_000, irr_pct: 20.3, bescom_keeps_rs: 638_000 },
  peri: { failures: { no_leo: 3.59, leo: 1.40 }, npv_rs: 867_000, irr_pct: 21.3, bescom_keeps_rs: 725_000 },
  urban: { failures: { no_leo: 2.60, leo: 1.48 }, npv_rs: 817_000, irr_pct: 20.7, bescom_keeps_rs: 674_000 },
};

export default function ImpactReport() {
  const [data, setData] = useState<FinalDesign | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [regionKey, setRegionKey] = useState("peri");

  useEffect(() => {
    fetch("/final_design.json")
      .then(async (r) => (r.ok ? r.json() : Promise.reject(`${r.status} ${await r.text()}`)))
      .then((d: FinalDesign) => setData(d))
      .catch((e) => setError(String(e)));
  }, []);

  if (error) return <main id="main-content" className="p-6 text-sm text-[var(--leo-bad)]">Could not load the results: {error}</main>;
  if (!data) return <main id="main-content" className={`p-6 text-sm ${dim}`}>Loading results…</main>;

  const regions = REGION_ORDER.filter((k) => data.regions[k]);
  const g = data.regions[regionKey] ?? data.regions[regions[0]];
  const rel = g.reliability, o = g.operator, b = g.bescom, h = g.households, ren = g.renewables;
  const s = data.settings, sc = data.scale_per_1000_dts;
  const years = s.horizon_years;
  // "even at 0% uptake the operator earns X–Y%", across the three settings
  const irrAtZero = regions.map((k) => data.regions[k].plug_uptake_sensitivity.find((r) => r.uptake_pct === 0)?.operator_irr_pct)
    .filter((x): x is number => x != null);

  return (
    <main id="main-content" className={PAGE}>
      <PageHeader title="Impact & economics" description="The final LEO design against the same transformer without LEO, per transformer." />
      <div className="flex flex-wrap items-center gap-3">
        <span className={`text-xs font-medium ${dim}`}>Setting</span>
        <div className="flex flex-wrap gap-1 rounded-lg border border-[var(--leo-border)] bg-[var(--leo-panel)] p-1 text-sm" role="group" aria-label="Setting">
          {regions.map((k) => (
            <button key={k} onClick={() => setRegionKey(k)} aria-pressed={regionKey === k}
              className={`rounded-md px-3 py-1.5 transition-colors duration-150 ${regionKey === k
                ? "bg-[var(--leo-selected-bg)] font-semibold text-[var(--leo-selected-text)]"
                : `${dim} hover:text-[var(--leo-text)]`}`}>
              {data.regions[k].name}
            </button>
          ))}
        </div>
      </div>
      <dl className="grid gap-x-8 gap-y-2 text-xs sm:grid-cols-2">
        {([["Battery", data.design.battery], ["Control", data.design.control], ["Smart plugs", data.design.solar_shift], ["Solar homes", data.design.solar_homes]] as const).map(([k, v]) => (
          <div key={k} className="grid grid-cols-[6rem_minmax(0,1fr)] gap-3">
            <dt className={dim}>{k}</dt><dd>{rupee(v)}</dd>
          </div>
        ))}
      </dl>

      <section aria-label="Headline" className={`${strip} sm:grid-cols-2 lg:grid-cols-4`}>
        <Headline label="Transformer failure risk" value={`${num(rel.dt_failure_pct_per_year.no_leo, 1)}% → ${num(rel.dt_failure_pct_per_year.leo, 1)}%`}
          sub={`a year; ${cut(rel.dt_failure_pct_per_year)}% lower`} tone="ok" />
        <Headline label="Evening peak, average day" value={`−${cut(rel.evening_peak_kw_mean)}%`}
          sub={`${num(rel.evening_peak_kw_mean.no_leo)} → ${num(rel.evening_peak_kw_mean.leo)} kW; ${num(rel.verified_peak_cut_kw, 1)} kW verified cut`} />
        <Headline label={`BESCOM keeps, over ${years} years`} value={rs(b.keeps_npv_if_operator_needs_12pct_rs)}
          sub={`if the operator needs a 12% return (fee ₹${num(b.fee_for_12pct_rs_per_kwh, 2)}/kWh)`} tone="ok" />
        <Headline label="Operator return" value={`${num(o.irr_pct, 1)}%`}
          sub={`IRR; NPV ${rs(o.npv_rs)}, payback ${num(o.payback_years, 1)} years`} />
      </section>

      <section>
        <h2 className="mb-3 text-base font-semibold">Reliability, against the no-LEO baseline</h2>
        <div className={`${strip} sm:grid-cols-2 lg:grid-cols-4`}>
          <Kpi title="Transformer failures, chance per year" pair={rel.dt_failure_pct_per_year} unit="%" digits={2}
            better={`${cut(rel.dt_failure_pct_per_year)}% fewer failures`}
            note="From the transformer's thermal ageing (IEEE C57.91) and the overload share of BESCOM's failures." />
          <Kpi title="Evening peak at the transformer" pair={rel.evening_peak_kw_mean} unit="kW"
            better={`${cut(rel.evening_peak_kw_mean)}% lower on an average day`}
            note={`Worst day ${num(rel.evening_peak_kw_max.no_leo)} → ${num(rel.evening_peak_kw_max.leo)} kW.`} />
          <Kpi title="Energy above the rating" pair={rel.overload_kvah_per_year} unit="kVAh/yr"
            better={`${cut(rel.overload_kvah_per_year)}% less overload`}
            note="How far over its rating the transformer runs, which is what wears it out." />
          <Kpi title="Low-voltage customer-hours" pair={rel.undervoltage_customer_hours_per_year} unit="h/yr"
            better={`${cut(rel.undervoltage_customer_hours_per_year)}% fewer`} />
          <Kpi title="Transformer life at this loading" pair={rel.dt_life_years} unit="years" digits={1}
            note="Thermal life only; other causes still end a transformer's service." />
          <Single title="Upgrade deferred" value={num(rel.upgrade_deferred_years, 1)} unit="years"
            note="Before the transformer has to be replaced with a bigger one." />
          <Single title="Critical premises powered in cuts" value={`${num(rel.critical_premise_availability_pct)}%`}
            note="Clinics, water pumps and shops on the backup circuit, through outages and load-shedding." />
          <Kpi title="Transformer and line losses" pair={rel.dt_and_lt_losses_kwh_per_year} unit="kWh/yr" />
        </div>
      </section>

      {REBALANCED[regionKey] && (() => {
        const rb = REBALANCED[regionKey];
        return (
          <section>
            <h2 className="text-base font-semibold">If BESCOM rebalances the phases first</h2>
            <p className={`mt-1 mb-3 max-w-[80ch] text-sm ${dim}`}>
              LEO&apos;s imbalance card asks BESCOM to move load between phases. Done before the battery goes in,
              {regionKey === "urban" ? " it does not help this setting." : " it halves failures on its own and LEO cuts the rest."} The money hardly moves, so the case does not depend on it.
            </p>
            <div className="overflow-x-auto rounded-lg border border-[var(--leo-border)] bg-[var(--leo-panel)]">
              <table className="leo-table min-w-[520px]">
                <thead>
                  <tr><th>Per transformer</th><th className="text-right">Phases as found</th><th className="text-right">Rebalanced first</th></tr>
                </thead>
                <tbody>
                  <tr>
                    <td>Failure chance a year, without → with LEO</td>
                    <td className="text-right">{num(rel.dt_failure_pct_per_year.no_leo, 2)}% → {num(rel.dt_failure_pct_per_year.leo, 2)}%</td>
                    <td className="text-right font-medium text-[var(--leo-ok)]">{num(rb.failures.no_leo, 2)}% → {num(rb.failures.leo, 2)}%</td>
                  </tr>
                  <tr>
                    <td>Operator NPV and IRR</td>
                    <td className="text-right">{rs(o.npv_rs)}, {num(o.irr_pct, 1)}%</td>
                    <td className="text-right">{rs(rb.npv_rs)}, {num(rb.irr_pct, 1)}%</td>
                  </tr>
                  <tr>
                    <td>BESCOM keeps over {years} years, operator at 12%</td>
                    <td className="text-right">{rs(b.keeps_npv_if_operator_needs_12pct_rs)}</td>
                    <td className="text-right">{rs(rb.bescom_keeps_rs)}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>
        );
      })()}

      <section>
        <h2 className="mb-3 text-base font-semibold">Who gains what, per transformer</h2>
        <div className="grid gap-3 lg:grid-cols-3">
          <div className={`${card} flex flex-col gap-3`}>
            <div>
              <h3 className="text-base font-semibold">Operator</h3>
              <p className={`text-xs ${dim}`}>At BESCOM&apos;s maximum fee (₹{num(b.max_fee_rs_per_evening_kwh, 2)} per evening kWh).</p>
            </div>
            <div>
              <p className={`text-sm font-medium ${dim} mb-1`}>Upfront</p>
              <Rows rows={Object.entries(o.capex_rs).filter(([, v]) => v > 0).map(([k, v]) => [CAPEX[k] ?? k, rs(v)])}
                total={["Total", rs(o.capex_total_rs), undefined]} />
            </div>
            <div>
              <p className={`text-sm font-medium ${dim} mb-1`}>Each year</p>
              <Rows rows={[
                ...Object.entries(o.revenue_per_year_rs).filter(([, v]) => v > 0).map(([k, v]) => [REVENUE[k] ?? k, rs(v)] as [string, string]),
                ["Running cost", rs(-o.opex_per_year_rs)],
                ["Paid to solar homes", rs(-o.paid_to_solar_homes_per_year_rs)],
              ]} total={["Net cash", rs(o.net_cash_per_year_rs), "ok"]} />
            </div>
            <dl className="grid grid-cols-3 gap-2 text-center">
              <div><dt className={`text-xs ${dim}`}>NPV</dt><dd className="text-lg font-semibold text-[var(--leo-ok)]">{rs(o.npv_rs)}</dd></div>
              <div><dt className={`text-xs ${dim}`}>IRR</dt><dd className="text-lg font-semibold">{num(o.irr_pct, 1)}%</dd></div>
              <div><dt className={`text-xs ${dim}`}>Payback</dt><dd className="text-lg font-semibold">{num(o.payback_years, 1)} yr</dd></div>
            </dl>
          </div>

          <div className={`${card} flex flex-col gap-3`}>
            <div>
              <h3 className="text-base font-semibold">BESCOM</h3>
              <p className={`text-xs ${dim}`}>What LEO saves the DISCOM, before it pays the operator.</p>
            </div>
            <Rows rows={[
              ["Power purchase saved, a year", rs(b.power_purchase_saved_per_year_rs)],
              ["of which upstream losses avoided", rs(b.of_which_upstream_losses_avoided_per_year_rs), true],
              ["DFPO penalty avoided, a year", rs(b.dfpo_penalty_avoided_per_year_rs)],
              ["Transformer failures avoided, a year", rs(b.dt_failures_avoided_per_year_rs)],
              ["Upgrade deferral (present value)", rs(b.upgrade_deferral_pv_rs)],
              ["Maximum fee it can pay, per evening kWh", `₹${num(b.max_fee_rs_per_evening_kwh, 2)}`],
            ]} />
            <div className="-mx-5 border-y border-[var(--leo-border)] bg-[var(--leo-selected-bg)] px-5 py-3 text-[var(--leo-selected-text)]">
              <p className="text-sm">
                BESCOM keeps <b className="font-semibold">{rs(b.keeps_npv_if_operator_needs_12pct_rs)}</b> over {years} years
                if the operator needs 12% ({rs(b.keeps_npv_if_operator_needs_14pct_rs)} at 14%).
              </p>
              <p className="mt-1 text-xs opacity-80">
                Fee ₹{num(b.fee_for_12pct_rs_per_kwh, 2)}/kWh at 12%, ₹{num(b.fee_for_14pct_rs_per_kwh, 2)}/kWh at 14%.
              </p>
            </div>
            <p className="text-sm">
              KERC cost-benefit (TRC) ratio <b className={b.kerc_trc_ratio > 1 ? "text-[var(--leo-ok)]" : "text-[var(--leo-bad)]"}>{num(b.kerc_trc_ratio, 2)}</b>
              <span className={`text-xs ${dim}`}> {b.kerc_trc_ratio > 1 ? "above 1: passes KERC's test" : "below 1: fails KERC's test"}</span>
            </p>
          </div>

          <div className={`${card} flex flex-col gap-3`}>
            <div>
              <h3 className="text-base font-semibold">Households</h3>
              <p className={`text-xs ${dim}`}>Every home gets fewer transformer failures and better voltage, at no cost.</p>
            </div>
            <dl className="grid grid-cols-3 gap-2 text-center">
              <div><dt className={`text-xs ${dim}`}>Upfront</dt><dd className="text-lg font-semibold">₹{num(h.upfront_cost_rs)}</dd></div>
              <div><dt className={`text-xs ${dim}`}>A month</dt><dd className="text-lg font-semibold">₹{num(h.monthly_charge_rs)}</dd></div>
              <div><dt className={`text-xs ${dim}`}>Tariff change</dt><dd className="text-lg font-semibold capitalize">{h.tariff_change}</dd></div>
            </dl>
            <Rows rows={[
              ["Solar homes: ₹2 for each unit the battery stores", `${rs(h.solar_homes_paid_per_year_rs)}/yr`],
              ["Plug homes", rupee(h.plug_homes)],
              ["Critical premises: backup fees", `${rs(h.critical_premises_backup_fees_per_year_rs)}/yr`],
            ]} />
            <p className={`text-xs ${dim}`}>
              Solar payments are on top of the BESCOM net-metering credit. The operator&apos;s cost is{" "}
              {rs(o.cost_per_household_month_rs)} per home a month, paid from BESCOM&apos;s fees, not by households.
            </p>
            <div className="border-t border-[var(--leo-border)] pt-3">
              <p className={`text-sm font-medium ${dim} mb-1`}>Renewables</p>
              <Rows rows={[
                ["Battery charged in solar hours", `${num(ren.battery_charge_in_solar_hours_share * 100)}%`],
                ["Evening share of the daily draw", `${num(ren.evening_gap_share_of_daily_draw.no_leo * 100)}% → ${num(ren.evening_gap_share_of_daily_draw.leo * 100)}%`],
                ["Rooftop solar kept local", `${num(ren.rooftop_solar_kept_local_kwh_per_year)} kWh/yr`],
                ["Load moved to solar hours", `${num(ren.flexible_load_moved_to_solar_hours_kwh_per_year)} kWh/yr`],
              ]} />
            </div>
          </div>
        </div>
      </section>

      <section className="grid gap-3 lg:grid-cols-2">
        <div className={card}>
          <h2 className="text-base font-semibold">If fewer homes take a plug</h2>
          <p className={`text-xs ${dim} mb-3`}>
            The case doesn&apos;t depend on plugs: even at 0% uptake the operator earns{" "}
            {irrAtZero.length ? `${num(Math.min(...irrAtZero), 1)}–${num(Math.max(...irrAtZero), 1)}%` : "—"}.
          </p>
          <table className="w-full text-sm">
            <thead className={`text-xs ${dim}`}>
              <tr>
                <th className="text-left font-normal py-1">Homes with a plug</th>
                <th className="text-right font-normal">Load moved</th>
                <th className="text-right font-normal">Failure risk</th>
                <th className="text-right font-normal">Operator IRR</th>
                <th className="text-right font-normal">BESCOM keeps</th>
              </tr>
            </thead>
            <tbody>
              {g.plug_uptake_sensitivity.map((r) => {
                const design = r.uptake_pct === DESIGN_UPTAKE_PCT;
                return (
                  <tr key={r.uptake_pct} className={`border-t border-[var(--leo-border)]/50 ${design ? "bg-[var(--leo-accent)]/10" : ""}`}>
                    <td className="py-1">
                      {r.uptake_pct}% <span className={`text-xs ${dim}`}>({r.plugs})</span>
                      {design && <span className="ml-2 text-xs text-[var(--leo-accent)]">design</span>}
                    </td>
                    <td className="text-right tabular-nums">{num(r.kwh_moved_per_year)} kWh</td>
                    <td className="text-right tabular-nums">{num(r.dt_failure_pct, 2)}%</td>
                    <td className="text-right tabular-nums">{num(r.operator_irr_pct, 1)}%</td>
                    <td className="text-right tabular-nums">{rs(r.bescom_keeps_at_12pct_rs)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        <div className={card}>
          <h2 className="text-base font-semibold">Scaled to 1,000 transformers</h2>
          <p className={`text-xs ${dim} mb-3`}>If deployed on overloaded DTs. Ranges across the three settings.</p>
          <Rows rows={[
            ["Investment", `₹${range(sc.investment_cr)} Cr`],
            ["Power purchase saved", `₹${range(sc.power_purchase_saved_cr_per_year)} Cr/yr`],
            ["of which upstream losses", `₹${range(sc.upstream_losses_avoided_cr_per_year, 1)} Cr/yr`, true],
            [`BESCOM keeps over ${years} years (operator at 12%)`, `₹${range(sc.bescom_keeps_10yr_npv_cr_at_12pct)} Cr`],
            ["Evening peak cut", `${range(sc.peak_cut_mw)} MW`],
          ]} />
          <div className={`-mx-5 -mb-5 mt-4 border-t border-[var(--leo-border)] bg-[var(--leo-bg)] px-5 py-3.5 ${dim}`}>
            <p className="text-sm">
              <span className="font-medium text-[var(--leo-text)]">Not counted:</span> avoided new capacity, ₹{range(sc.not_counted_avoided_new_capacity_cr_per_year)} Cr/yr
            </p>
            <p className="text-xs mt-1 leading-relaxed">{rupee(sc.notes)}</p>
          </div>
        </div>
      </section>

      <footer className={`text-xs ${dim} leading-relaxed`}>
        {s.simulated_days} simulated days ({s.note}). {years}-year horizon at a {num(s.discount_rate * 100)}% discount rate.
        Battery ₹{num(s.battery_rs_per_kwh)}/kWh with a {s.battery_life_years}-year life; inverter {rupee(s.inverter)}; DFPO
        ₹{num(s.dfpo_rs_per_kw_year)}/kW-yr. Operator figures at {s.operator_figures_at}. Source: <code>docs/results_r5.md</code> J.5–J.9.
      </footer>
    </main>
  );
}
