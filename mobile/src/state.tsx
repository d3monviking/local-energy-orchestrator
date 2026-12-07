// App-wide settings: which household, which recorded run, which replay
// moment, language, text size, server address. Saved on the phone so the
// app reopens where it was.
import AsyncStorage from '@react-native-async-storage/async-storage';
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';

import type { DemoHousehold, Lang, SharedReplay } from './api/types';
import { defaultApiUrl, SHARED_REPLAY } from './config';
import { translate, translateDynamic, type StringKey } from './i18n';

export type Settings = {
  household: DemoHousehold | null;
  runId: string;
  /** ISO time in the replay, or null for "the whole day" (everything recorded). */
  at: string | null;
  lang: Lang;
  largeText: boolean;
  /** null = use the default (EXPO_PUBLIC_API_URL or the dev-server laptop). */
  apiUrlOverride: string | null;
  /** The intro slides have been seen (or skipped). */
  onboarded: boolean;
  /** Follow the shared replay clock (C-2, GET /api/replay/state) instead of runId/at above. */
  follow: boolean;
};

/** The shared clock as last polled; `reachable` false when the last poll failed.
 *  `polledAt` (Date.now() at the poll) lets the app tick on between polls. */
export type SharedClock = SharedReplay & { reachable: boolean; polledAt?: number };

const DEFAULTS: Settings = {
  household: null,
  runId: 'normal',
  at: null,
  lang: 'en',
  largeText: false,
  apiUrlOverride: null,
  onboarded: false,
  follow: false,
};

const KEY = 'leo.settings.v1';

type AppState = Settings & {
  ready: boolean;
  /** The shared clock, while following. */
  shared: SharedClock | null;
  setShared: (s: SharedClock | null) => void;
  /** Following and the shared clock has a run loaded: runId/at come from it. */
  following: boolean;
  /** While following, the shared clock's moment to the minute, ticking between
   *  polls like the consoles do (`at` is the same moment rounded down to 5 minutes). */
  clockAt: string | null;
  apiUrl: string;
  update: (patch: Partial<Settings>) => void;
  t: (key: StringKey) => string;
  td: (key: string, fallback: string) => string;
  /** Font size scaled for the large-text setting. */
  fs: (size: number) => number;
};

const Ctx = createContext<AppState | null>(null);

export function AppProvider({ children }: { children: ReactNode }) {
  const [stored, setSettings] = useState<Settings>(DEFAULTS);
  // Without the shared clock (a deployed build), a saved `follow` is ignored.
  const settings = useMemo(() => (SHARED_REPLAY ? stored : { ...stored, follow: false }), [stored]);
  const [ready, setReady] = useState(false);
  const [shared, setShared] = useState<SharedClock | null>(null);
  // The shared clock's current minute, advanced locally between polls while
  // it plays (sim_time + speed x time since the poll), as the web consoles do.
  // The timer remembers which poll its minute belongs to.
  const [live, setLive] = useState<{ poll: SharedClock; min: number } | null>(null);
  useEffect(() => {
    if (!settings.follow || !shared?.sim_time || !shared.playing || !shared.reachable || !shared.polledAt) return;
    const poll = shared;
    const end = poll.sim_end ? Date.parse(poll.sim_end) : Infinity;
    const id = setInterval(() => {
      const t = Date.parse(poll.sim_time as string) + poll.speed * (Date.now() - (poll.polledAt as number));
      const min = Math.floor(Math.min(t, end) / 60000);
      setLive((prev) => (prev?.poll === poll && prev.min === min ? prev : { poll, min }));
    }, 250);
    return () => clearInterval(id);
  }, [settings.follow, shared]);
  const clockMin = !settings.follow || !shared?.sim_time ? null
    : live?.poll === shared ? live.min : Math.floor(Date.parse(shared.sim_time) / 60000);

  useEffect(() => {
    AsyncStorage.getItem(KEY)
      .then((raw) => {
        if (!raw) return;
        const saved = JSON.parse(raw) as Partial<Settings>;
        setSettings({ ...DEFAULTS, onboarded: saved.household != null, ...saved });
      })
      .catch(() => {})
      .finally(() => setReady(true));
  }, []);

  const update = useCallback((patch: Partial<Settings>) => {
    setSettings((prev) => {
      const next = { ...prev, ...patch };
      AsyncStorage.setItem(KEY, JSON.stringify(next)).catch(() => {});
      return next;
    });
  }, []);

  const value = useMemo<AppState>(() => {
    const scale = settings.largeText ? 1.3 : 1;
    const following = settings.follow && !!shared?.run_id && clockMin != null;
    const clockAt = following ? new Date(clockMin! * 60000).toISOString().replace('.000Z', 'Z') : null;
    return {
      ...settings,
      // While following, the shared clock decides the day and the moment.
      runId: following ? (shared!.run_id as string) : settings.runId,
      at: following ? floorToMinutes(clockAt!, 5) : settings.at,
      shared,
      setShared,
      following,
      clockAt,
      ready,
      apiUrl: settings.apiUrlOverride || defaultApiUrl(),
      update,
      t: (key) => translate(settings.lang, key),
      td: (key, fallback) => translateDynamic(settings.lang, key, fallback),
      fs: (size) => Math.round(size * scale),
    };
  }, [settings, ready, update, shared, clockMin]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useApp(): AppState {
  const v = useContext(Ctx);
  if (!v) throw new Error('useApp() outside <AppProvider>');
  return v;
}

/** The shared clock moves continuously; screens reload only when this
 *  rounded moment changes (the data is in 15-minute steps anyway). */
function floorToMinutes(iso: string, minutes: number): string {
  const step = minutes * 60000;
  return new Date(Math.floor(new Date(iso).getTime() / step) * step).toISOString().replace('.000Z', 'Z');
}
