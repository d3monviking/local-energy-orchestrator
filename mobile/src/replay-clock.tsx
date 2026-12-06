// Following the shared replay clock (contracts/api_discom.md, C-2): while
// `follow` is on, poll GET /api/replay/state and hand it to the app state,
// which then takes the day and moment from it. Paused while the app is in
// the background. Not sim/clock.py's /now: that is the recording's tick clock.
import { useCallback, useEffect, useRef } from 'react';
import { AppState } from 'react-native';

import { request } from './api/client';
import type { SharedReplay } from './api/types';
import { useApp, type SharedClock } from './state';

const POLL_MS = 2000;

export function ReplayFollower() {
  const { follow, apiUrl, setShared } = useApp();
  const last = useRef<SharedClock | null>(null);

  const poll = useCallback(async () => {
    try {
      const s = await request<SharedReplay>(apiUrl, '/api/replay/state');
      last.current = { ...s, reachable: true, polledAt: Date.now() };
      setShared(last.current);
    } catch {
      // keep the last known state, marked as unreachable
      setShared(last.current ? { ...last.current, reachable: false } : null);
    }
  }, [apiUrl, setShared]);

  useEffect(() => {
    if (!follow) {
      last.current = null;
      setShared(null);
      return;
    }
    let timer: ReturnType<typeof setInterval> | null = null;
    const start = () => {
      if (timer) return;
      poll();
      timer = setInterval(poll, POLL_MS);
    };
    const stop = () => {
      if (timer) clearInterval(timer);
      timer = null;
    };
    if (AppState.currentState === 'active') start();
    const sub = AppState.addEventListener('change', (st) => (st === 'active' ? start() : stop()));
    return () => {
      stop();
      sub.remove();
    };
  }, [follow, poll, setShared]);

  return null;
}

/** Controls for the shared clock. They move it for everyone watching. */
export function useReplayControls() {
  const { apiUrl, setShared } = useApp();
  return useCallback(
    async (action: 'load' | 'play' | 'pause' | 'seek' | 'speed', body?: object): Promise<string | null> => {
      try {
        const s = await request<SharedReplay>(apiUrl, `/api/replay/${action}`, { method: 'POST', body: body ?? {} });
        setShared({ ...s, reachable: true, polledAt: Date.now() });
        return null;
      } catch (e: unknown) {
        return e instanceof Error ? e.message : String(e);
      }
    },
    [apiUrl, setShared],
  );
}
