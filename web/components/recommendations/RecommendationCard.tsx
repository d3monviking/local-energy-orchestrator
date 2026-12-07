"use client";

/**
 * components/recommendations/RecommendationCard.tsx — the card + raw
 * JSON view Build Spec v1.0 §8.5 calls for, in the DISCOM action queue.
 * The queue is "the only place LEO's control boundary becomes visible" —
 * advancing status here is a real write (cloud/api.py's /advance
 * endpoint), not decoration. Codes from contracts/schemas/
 * recommendation.schema.json are shown in words; unknown ones fall back
 * to the code with underscores removed.
 */

import { useState } from "react";
import { READ_ONLY } from "@/lib/readOnly";

export type Recommendation = {
  rec_id: string;
  dt_id: string;
  phase: string | null;
  window: [string, string];
  issue: string;
  severity: "low" | "medium" | "high";
  residual_gap_kw: number | null;
  local_actions: string[];
  recommended_action: string;
  evidence: Record<string, unknown>;
  status: "open" | "acknowledged" | "dispatched" | "resolved";
  status_changed_at: string | null;
  raised_at?: string | null;
  updated_at?: string | null;
  /** The push to the DISCOM's own system; null when none is configured. */
  push?: { status: "pending" | "delivered" | "failed"; attempts: number; last_error: string | null; delivered_at: string | null } | null;
};

const words = (code: string) => {
  const s = code.replaceAll("_", " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
};

const ISSUE: Record<string, string> = {
  forecast_overload: "Overload forecast",
  forecast_undervoltage: "Low voltage forecast",
  forecast_overvoltage: "High voltage forecast",
  outage: "Outage",
  recurring_phase_imbalance: "Phases unevenly loaded, repeatedly",
  transformer_near_rating: "Transformer close to its rating",
  dt_energy_loss: "Energy unaccounted for at the transformer",
};

const ACTION: Record<string, string> = {
  rebalance_phase_load: "Move connections between phases",
  tap_change_raise: "Raise the transformer tap",
  tap_change_lower: "Lower the transformer tap",
  switch_capacitors: "Switch in capacitors",
  load_transfer: "Transfer load to a neighbouring transformer",
  upgrade_planning: "Plan a transformer upgrade",
  review_inverter_voltage_settings: "Review rooftop inverter voltage settings",
  crew_dispatch: "Send a crew",
  flisr_scope: "Locate and isolate the fault (FLISR)",
  protect_critical_premises: "Protect critical premises",
  loss_inspection: "Inspect for losses or theft",
};

const LOCAL: Record<string, string> = {
  battery_dispatch: "battery",
  dr_offers: "demand-response offers",
  live_voltage_rule: "live voltage rule",
  backup_circuit_energised: "backup circuit",
};

const SEVERITY: Record<Recommendation["severity"], { label: string; color: string }> = {
  high: { label: "High", color: "var(--leo-bad)" },
  medium: { label: "Medium", color: "var(--leo-warn)" },
  low: { label: "Low", color: "var(--leo-ok)" },
};

const STATUS_LABEL: Record<Recommendation["status"], string> = {
  open: "Open",
  acknowledged: "Acknowledged",
  dispatched: "Crew dispatched",
  resolved: "Resolved",
};

const NEXT_ACTION_LABEL: Record<string, string> = {
  open: "Acknowledge",
  acknowledged: "Mark dispatched",
  dispatched: "Mark resolved",
};

const tz = { timeZone: "Asia/Kolkata", hour12: false } as const;
const day = (iso: string) => new Date(iso).toLocaleDateString("en-IN", { ...tz, day: "numeric", month: "short" });
const time = (iso: string) => new Date(iso).toLocaleTimeString("en-IN", { ...tz, hour: "2-digit", minute: "2-digit" });

/** "27 Apr, 15:15–20:45 IST", or both dates when the window crosses midnight. */
export function windowText([a, b]: [string, string]) {
  return day(a) === day(b) ? `${day(a)}, ${time(a)}–${time(b)} IST` : `${day(a)} ${time(a)} – ${day(b)} ${time(b)} IST`;
}

/** The two or three numbers the DISCOM needs before opening the raw record. */
function facts(rec: Recommendation): string[] {
  const e = rec.evidence as Record<string, number | undefined>;
  const out: string[] = [];
  if (rec.issue === "recurring_phase_imbalance") {
    const ev = rec.evidence as { move_kw?: number; phase?: string; to_phase?: string; days_heaviest?: number; days_usable?: number; evening_mean_kw?: Record<string, number> };
    if (ev.move_kw != null && ev.phase && ev.to_phase) out.push(`Move about ${ev.move_kw.toFixed(1)} kW of evening load from phase ${ev.phase} to phase ${ev.to_phase}`);
    if (ev.days_heaviest != null && ev.days_usable != null) out.push(`Heaviest phase on ${ev.days_heaviest} of ${ev.days_usable} days`);
    const m = ev.evening_mean_kw;
    if (m && ev.phase && ev.to_phase && m[ev.phase] != null && m[ev.to_phase] != null)
      out.push(`Evening mean ${m[ev.phase].toFixed(1)} kW on ${ev.phase}, ${m[ev.to_phase].toFixed(1)} kW on ${ev.to_phase}`);
    return out;
  }
  if (rec.issue === "dt_energy_loss") {
    // The loss percentage is still being checked, so the card names the phase to inspect, not the number.
    const ev = rec.evidence as { worst_phase?: string; source?: string };
    if (ev.worst_phase) out.push(`Inspect phase ${ev.worst_phase} first`);
    if (ev.source) out.push(`Busbar meter checked against billing`);
    return out;
  }
  if (e.worst_voltage_v != null) {
    const nominal = e.nominal_v_ln != null ? ` against ${e.nominal_v_ln} V nominal` : "";
    out.push(`Worst ${e.worst_voltage_v} V${nominal}`);
  }
  if (e.hours_out_of_limits != null) out.push(`${e.hours_out_of_limits} h out of limits`);
  if (e.n_premises_on_backup != null) out.push(`${e.n_premises_on_backup} premises kept on backup`);
  if (e.backup_total_kw != null) out.push(`${e.backup_total_kw} kW on the backup circuit`);
  if (rec.residual_gap_kw != null) out.push(`${rec.residual_gap_kw} kW LEO could not cover`);
  return out;
}

/** Why the DISCOM is being told, and how early. Recorded demo runs carry no basis. */
function provenance(rec: Recommendation): string | null {
  const ev = rec.evidence as { basis?: string; ongoing?: boolean; confirmed_by_measurement?: unknown };
  const basis =
    ev.basis === "predicted"
      ? ev.confirmed_by_measurement ? "Predicted at plan approval, since confirmed by the sensors" : "Predicted at plan approval"
      : ev.basis === "event" ? (ev.ongoing ? "Outage in progress" : "Outage, power restored")
      : ev.basis === "measured" ? "Seen by the sensors" : null;
  if (!rec.raised_at) return basis;
  const ahead = (new Date(rec.window[0]).getTime() - new Date(rec.raised_at).getTime()) / 60000;
  const raised = `raised ${day(rec.raised_at)} ${time(rec.raised_at)} IST`;
  const lead = ahead > 1 ? `${raised}, ${ahead >= 120 ? `${Math.round(ahead / 60)} h` : `${Math.round(ahead)} min`} ahead` : raised;
  return basis ? `${basis}; ${lead}` : lead;
}

function PushStatus({ push }: { push: NonNullable<Recommendation["push"]> }) {
  const text = push.status === "delivered" ? "Sent to your system"
    : push.status === "failed" ? "Could not be sent to your system (gave up)"
    : push.attempts > 0 ? `Sending to your system, retrying (attempt ${push.attempts + 1})` : "Queued to send to your system";
  const colour = push.status === "delivered" ? "var(--leo-ok)" : push.status === "failed" ? "var(--leo-bad)" : "var(--leo-warn)";
  return <span className="text-xs" style={{ color: colour }} title={push.last_error ?? undefined}>{text}</span>;
}

export default function RecommendationCard({
  runId,
  rec,
  onAdvance,
  children,
}: {
  runId: string;
  rec: Recommendation;
  onAdvance?: (recId: string) => void;
  /** Extra detail shown at the foot of the card (the action queue's evidence chart). */
  children?: React.ReactNode;
}) {
  const [showJson, setShowJson] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const CLOUD_API_URL = process.env.NEXT_PUBLIC_CLOUD_API_URL ?? "http://localhost:8030";

  const advance = async () => {
    setBusy(true);
    setFailed(false);
    try {
      if (READ_ONLY) { onAdvance?.(rec.rec_id); return; }   // the page moves it on in this browser only
      const res = await fetch(`${CLOUD_API_URL}/api/recommendations/${runId}/${rec.rec_id}/advance`, { method: "POST" });
      if (res.ok) onAdvance?.(rec.rec_id);
      else setFailed(true);
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  };

  const sev = SEVERITY[rec.severity];
  const how = provenance(rec);
  const known = facts(rec);
  const tried = rec.local_actions.map((a) => LOCAL[a] ?? a.replaceAll("_", " "));

  return (
    <article className="grid gap-x-6 gap-y-3 px-5 py-4 lg:grid-cols-[5.5rem_minmax(0,1fr)_minmax(0,1fr)_9rem]">
      <div>
        <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--leo-border)] px-2 py-0.5 text-xs font-medium" title="Severity">
          <span className="h-2 w-2 rounded-full" style={{ background: sev.color }} aria-hidden />
          {sev.label}
        </span>
      </div>

      <div className="min-w-0">
        <h3 className="font-semibold">
          {ISSUE[rec.issue] ?? words(rec.issue)}
          {rec.phase && <span className="font-normal text-[var(--leo-text-dim)]"> · phase {rec.phase}</span>}
        </h3>
        <p className="mt-0.5 text-xs tabular-nums text-[var(--leo-text-dim)]">{windowText(rec.window)}</p>
        {known.length > 0 && (
          <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-0.5 tabular-nums">
            {known.map((f) => <li key={f}>{f}</li>)}
          </ul>
        )}
      </div>

      <div className="min-w-0">
        <p className="text-xs font-medium text-[var(--leo-text-dim)]">Recommended</p>
        <p className="mt-0.5 font-semibold">{ACTION[rec.recommended_action] ?? words(rec.recommended_action)}</p>
        {tried.length > 0 && <p className="mt-2 text-xs text-[var(--leo-text-dim)]">Already done by LEO: {tried.join(", ")}.</p>}
        {how && <p className="mt-1 text-xs text-[var(--leo-text-dim)]">{how}</p>}
        {rec.push && <p className="mt-1"><PushStatus push={rec.push} /></p>}
      </div>

      <div className="flex flex-wrap items-center gap-3 lg:flex-col lg:items-stretch lg:gap-2">
        {rec.status !== "resolved" && onAdvance ? (
          <button onClick={advance} disabled={busy}
            className="h-9 rounded-md bg-[var(--leo-accent)] px-4 text-sm font-semibold text-[var(--leo-on-accent)] transition-[filter] duration-150 hover:brightness-110 disabled:opacity-50">
            {busy ? "Saving…" : NEXT_ACTION_LABEL[rec.status]}
          </button>
        ) : null}
        {rec.status !== "open" && <span className="text-xs font-medium lg:text-right">{STATUS_LABEL[rec.status]}</span>}
        {failed && <span role="alert" className="text-xs text-[var(--leo-bad)]">Not saved. Check the API and try again.</span>}
      </div>

      <div className="min-w-0 lg:col-start-2 lg:col-end-5">
        <div className="flex flex-wrap items-center gap-x-5 gap-y-1 text-xs text-[var(--leo-text-dim)]">
          <span className="font-mono">{rec.rec_id}</span>
          <button onClick={() => setShowJson((s) => !s)} aria-expanded={showJson}
            className="underline underline-offset-2 hover:text-[var(--leo-text)]">
            {showJson ? "Hide raw record" : "Raw record"}
          </button>
        </div>
        {showJson && (
          <pre className="mt-2 max-h-80 overflow-auto rounded-md bg-[var(--leo-bg)] p-3 text-xs">{JSON.stringify(rec, null, 2)}</pre>
        )}
        {children}
      </div>
    </article>
  );
}
