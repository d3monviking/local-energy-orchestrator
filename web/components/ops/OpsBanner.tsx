"use client";

/**
 * components/ops/OpsBanner.tsx — what the operator must not miss: a gateway that has stopped reporting.
 * Polls /api/ops/alarms every 10 s. Silent when everything is fine.
 */

import { useEffect, useState } from "react";

const API = process.env.NEXT_PUBLIC_CLOUD_API_URL ?? "http://localhost:8030";
type Alarm = { id: number; kind: string; subject: string; raised_at: string; detail: { silent_for_s?: number; last_heartbeat?: string; last_mode?: string; rows_waiting_then?: number; meaning?: string } };

export default function OpsBanner() {
  const [alarms, setAlarms] = useState<Alarm[]>([]);
  useEffect(() => {
    let live = true;
    const poll = async () => {
      try {
        const r = await fetch(`${API}/api/ops/alarms`);
        if (r.ok && live) setAlarms(await r.json());
      } catch { /* the cloud being unreachable is not a gateway alarm */ }
    };
    poll();
    const t = setInterval(poll, 10_000);
    return () => { live = false; clearInterval(t); };
  }, []);
  if (alarms.length === 0) return null;
  return (
    <div role="alert" className="border-b border-[var(--leo-bad)] bg-[color-mix(in_srgb,var(--leo-bad)_18%,transparent)] px-6 py-3 text-sm">
      {alarms.map((a) => (
        <p key={a.id}>
          <strong>Gateway {a.subject} has stopped reporting</strong>
          {a.detail.silent_for_s ? ` (${Math.round(a.detail.silent_for_s / 60)} min when raised)` : ""}. It was last in {a.detail.last_mode ?? "an unknown"} mode
          {a.detail.rows_waiting_then ? ` with ${a.detail.rows_waiting_then} readings waiting to upload` : ""}. {a.detail.meaning}
        </p>
      ))}
    </div>
  );
}
