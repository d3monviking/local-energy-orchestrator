// App-wide settings: which household, which recorded run, which replay
// moment, language, text size, server address. Saved on the phone so the
// app reopens where it was.
import AsyncStorage from '@react-native-async-storage/async-storage';
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';

import type { DemoHousehold, Lang, SharedReplay } from './api/types';
import { defaultApiUrl } from './config';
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

/** The shared clock as last polled; `reachable` false when the last poll failed. */
export type SharedClock = SharedReplay & { reachable: boolean };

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
  apiUrl: string;
  update: (patch: Partial<Settings>) => void;
  t: (key: StringKey) => string;
  td: (key: string, fallback: string) => string;
  /** Font size scaled for the large-text setting. */
  fs: (size: number) => number;
};

const Ctx = createContext<AppState | null>(null);

export function AppProvider({ children }: { children: ReactNode }) {
  const [settings, setSettings] = useState<Settings>(DEFAULTS);
  const [ready, setReady] = useState(false);
  const [shared, setShared] = useState<SharedClock | null>(null);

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
    const following = settings.follow && !!shared?.run_id && !!shared.sim_time;
    return {
      ...settings,
      // While following, the shared clock decides the day and the moment.
      runId: following ? (shared!.run_id as string) : settings.runId,
      at: following ? floorToMinutes(shared!.sim_time as string, 5) : settings.at,
      shared,
      setShared,
      following,
      ready,
      apiUrl: settings.apiUrlOverride || defaultApiUrl(),
      update,
      t: (key) => translate(settings.lang, key),
      td: (key, fallback) => translateDynamic(settings.lang, key, fallback),
      fs: (size) => Math.round(size * scale),
    };
  }, [settings, ready, update, shared]);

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
