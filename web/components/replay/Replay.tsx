"use client";

/**
 * The shared replay clock (contracts/api_discom.md, C-2) for the web consoles.
 * `useReplay(runId, follow)` polls the clock and ticks locally between polls;
 * `ReplayBar` is the play / pause / speed / scrub control. A page that follows
 * the clock reads `simMs` (null when not following) and passes it on as its
 * "now": the operator map seeks its timeline to it, charts draw a cursor.
 */

import { useCallback, useEffect, useRef, useState } from "react";

const API = process.env.NEXT_PUBLIC_CLOUD_API_URL ?? "http://localhost:8030";
// The shared clock runs only on the local stack; a deployed build sets NEXT_PUBLIC_SHARED_REPLAY=0 to hide the bar.
const SHARED_REPLAY = process.env.NEXT_PUBLIC_SHARED_REPLAY !== "0";

export type ReplayState = {
  run_id: string | null; sim_time: string | null; speed: number; playing: boolean;
  sim_start: string | null; sim_end: string | null;
};

async function call(path: string, body?: unknown): Promise<ReplayState> {
  const r = await fetch(`${API}/api/replay/${path}`, body === undefined && path === "state" ? undefined : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!r.ok) throw new Error(`replay/${path} returned ${r.status}`);
  return r.json();
}

export function useReplay(runId: string, follow: boolean) {
  const [state, setState] = useState<ReplayState | null>(null);
  const [simMs, setSimMs] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const polled = useRef<{ at: number; state: ReplayState } | null>(null);

  const apply = useCallback((s: ReplayState) => {
    polled.current = { at: performance.now(), state: s };
    setState(s);
    setError(null);
  }, []);

  // Follow this page's run: load it if the shared clock is on another one.
  useEffect(() => {
    if (!follow) return;
    call("state").then((s) => (s.run_id === runId ? apply(s) : call("load", { run_id: runId }).then(apply))).catch((e) => setError(String(e.message)));
  }, [follow, runId, apply]);

  // Poll every 2 s, so a change made on another screen shows up here.
  useEffect(() => {
    if (!follow) return;
    const id = setInterval(() => call("state").then(apply).catch((e) => setError(String(e.message))), 2000);
    return () => clearInterval(id);
  }, [follow, apply]);

  // Between polls, advance locally: sim_time + speed x elapsed while playing.
  useEffect(() => {
    if (!follow) { setSimMs(null); return; }
    const id = setInterval(() => {
      const p = polled.current;
      if (!p?.state.sim_time) return;
      let t = new Date(p.state.sim_time).getTime();
      if (p.state.playing) t += p.state.speed * (performance.now() - p.at);
      const end = p.state.sim_end ? new Date(p.state.sim_end).getTime() : t;
      setSimMs(Math.min(t, end));
    }, 250);
    return () => clearInterval(id);
  }, [follow]);

  const act = (path: string, body?: unknown) => call(path, body).then(apply).catch((e) => setError(String(e.message)));
  return {
    state, simMs, error,
    play: () => act("play"), pause: () => act("pause"),
    seek: (ms: number) => act("seek", { sim_time: new Date(ms).toISOString() }),
    setSpeed: (speed: number) => act("speed", { speed }),
  };
}

const SPEEDS = [{ v: 60, l: "1 min per s" }, { v: 360, l: "1 h per 10 s" }, { v: 1800, l: "30 min per s" }, { v: 3600, l: "1 h per s" }];
const fmtIst = (ms: number) => new Date(ms).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", hour12: false, day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });

export function ReplayBar({ follow, setFollow, replay }: { follow: boolean; setFollow: (v: boolean) => void; replay: ReturnType<typeof useReplay> }) {
  const { state, simMs, error } = replay;
  if (!SHARED_REPLAY) return null;
  const lo = state?.sim_start ? new Date(state.sim_start).getTime() : 0;
  const hi = state?.sim_end ? new Date(state.sim_end).getTime() : 1;
  return (
    <div className="mb-4 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg border border-[var(--leo-border)] bg-[var(--leo-panel)] px-3 py-2 text-sm">
      <label className="flex items-center gap-2">
        <input type="checkbox" checked={follow} onChange={(e) => setFollow(e.target.checked)} />
        Follow the shared replay
      </label>
      {follow && (
        <>
          <button type="button" onClick={state?.playing ? replay.pause : replay.play}
            className="rounded-md border border-[var(--leo-border)] px-3 py-1 hover:bg-[var(--leo-panel-raised)]">
            {state?.playing ? "Pause" : "Play"}
          </button>
          <label className="flex items-center gap-2">
            <span className="text-[var(--leo-text-dim)]">Speed</span>
            <select value={state?.speed ?? 360} onChange={(e) => replay.setSpeed(Number(e.target.value))}
              className="rounded-md border border-[var(--leo-border)] bg-[var(--leo-panel-raised)] px-2 py-1">
              {SPEEDS.map((s) => <option key={s.v} value={s.v}>{s.l}</option>)}
            </select>
          </label>
          <input type="range" aria-label="Replay position" className="min-w-[160px] flex-1" min={lo} max={hi} step={60_000}
            value={simMs ?? lo} onChange={(e) => replay.seek(Number(e.target.value))} />
          <span className="tabular-nums">{simMs != null ? `${fmtIst(simMs)} IST` : "loading"}</span>
          {error && <span role="alert" className="text-[var(--leo-bad)]">{error}</span>}
        </>
      )}
    </div>
  );
}
