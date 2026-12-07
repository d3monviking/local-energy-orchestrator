// HTTP client for the household API (contracts/api_household.md, C-3).
//
// Reads go through `useApi`, which adds the run and replay moment, sends
// the UI language, and keeps the last good answer on the phone: with no
// connection, the screen shows that answer marked as offline instead of
// going blank.
import AsyncStorage from '@react-native-async-storage/async-storage';
import { useCallback, useEffect, useState } from 'react';

import { useApp } from '../state';
import { applyLocal, READ_ONLY, recordLocal } from './local-writes';
import type { Lang } from './types';

const TIMEOUT_MS = 8000;
const CACHE_PREFIX = 'leo.cache.v1:';

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function request<T>(
  baseUrl: string,
  path: string,
  opts: { method?: 'GET' | 'POST'; params?: Record<string, string | null | undefined>; body?: unknown; lang?: Lang } = {},
): Promise<T> {
  const qs = Object.entries(opts.params ?? {})
    .filter(([, v]) => v !== null && v !== undefined && v !== '')
    .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`)
    .join('&');
  const url = `${baseUrl}${path}${qs ? `?${qs}` : ''}`;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
  try {
    const res = await fetch(url, {
      method: opts.method ?? 'GET',
      headers: {
        Accept: 'application/json',
        ...(opts.lang ? { 'Accept-Language': opts.lang } : {}),
        ...(opts.body !== undefined ? { 'Content-Type': 'application/json' } : {}),
      },
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
      signal: controller.signal,
    });
    if (!res.ok) {
      let detail = res.statusText;
      try {
        const j = (await res.json()) as { detail?: unknown };
        if (j.detail) detail = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail);
      } catch {
        // keep statusText
      }
      throw new ApiError(res.status, detail);
    }
    return (await res.json()) as T;
  } finally {
    clearTimeout(timer);
  }
}

export type ApiState<T> = {
  data: T | null;
  error: string | null;
  loading: boolean;
  /** Showing a saved answer because the server couldn't be reached. */
  offline: boolean;
  refresh: () => void;
};

/**
 * GET `path` for the current household's run and replay moment.
 * `scoped` = false for endpoints that don't take run_id/at (consent, demo).
 */
export function useApi<T>(path: string | null, opts: { scoped?: boolean; params?: Record<string, string> } = {}): ApiState<T> {
  const { apiUrl, runId, at, lang } = useApp();
  const scoped = opts.scoped ?? true;
  const params = { ...(scoped ? { run_id: runId, at } : {}), ...(opts.params ?? {}) };
  const key = path ? `${CACHE_PREFIX}${apiUrl}${path}?${JSON.stringify(params)}&lang=${lang}` : null;
  const [tick, setTick] = useState(0);
  // Each answer remembers which request (key + refresh tick) it belongs to,
  // so "loading" is derived instead of being set inside the effect.
  const [result, setResult] = useState<{ key: string; tick: number; data: T | null; error: string | null; offline: boolean } | null>(null);

  useEffect(() => {
    if (!path || !key) return;
    let cancelled = false;
    request<T>(apiUrl, path, { params, lang })
      .then((raw) => {
        if (cancelled) return;
        const data = applyLocal(path, params, raw);
        setResult({ key, tick, data, error: null, offline: false });
        AsyncStorage.setItem(key, JSON.stringify(raw)).catch(() => {});
      })
      .catch(async (e: unknown) => {
        if (cancelled) return;
        const message = e instanceof Error ? e.message : String(e);
        // Fall back to the saved answer only when the server is unreachable,
        // not when it answered with an error (that answer is real).
        const unreachable = !(e instanceof ApiError);
        const saved = unreachable ? await AsyncStorage.getItem(key).catch(() => null) : null;
        if (cancelled) return;
        setResult({ key, tick, data: saved ? (JSON.parse(saved) as T) : null, error: message, offline: unreachable });
      });
    return () => {
      cancelled = true;
    };
    // `params` and `lang` are part of `key`.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, tick]);

  const refresh = useCallback(() => setTick((n) => n + 1), []);
  const current = result !== null && result.key === key;
  return {
    data: current ? result.data : null,
    error: current ? result.error : null,
    offline: current ? result.offline : false,
    loading: !!key && (!current || result.tick !== tick),
    refresh,
  };
}

/**
 * POST actions (reply, opt out, consent, enrol, mark read). Scoped actions
 * send the run and the replay moment, so the API's time rules (e.g. no
 * reply once the window has started) follow the replay bar.
 * `send` resolves to the answer, or null on failure (then `error` is set).
 */
export function useAction() {
  const { apiUrl, runId, at, lang } = useApp();
  const [state, setState] = useState<{ busy: boolean; error: string | null; offline: boolean }>({ busy: false, error: null, offline: false });

  const send = useCallback(
    async <R,>(path: string, opts: { body?: unknown; params?: Record<string, string>; scoped?: boolean } = {}): Promise<R | null> => {
      setState({ busy: true, error: null, offline: false });
      try {
        const params = { ...((opts.scoped ?? true) ? { run_id: runId, at } : {}), ...(opts.params ?? {}) };
        const r = READ_ONLY
          ? (recordLocal(path, opts.body, params) as R)
          : await request<R>(apiUrl, path, { method: 'POST', body: opts.body, params, lang });
        setState({ busy: false, error: null, offline: false });
        return r;
      } catch (e: unknown) {
        setState({ busy: false, error: e instanceof Error ? e.message : String(e), offline: !(e instanceof ApiError) });
        return null;
      }
    },
    [apiUrl, runId, at, lang],
  );
  return { ...state, send };
}
