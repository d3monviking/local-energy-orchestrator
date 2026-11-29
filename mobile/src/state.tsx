// App-wide settings: which household, which recorded run, which replay
// moment, language, text size, server address. Saved on the phone so the
// app reopens where it was.
import AsyncStorage from '@react-native-async-storage/async-storage';
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';

import type { DemoHousehold, Lang } from './api/types';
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
};

const DEFAULTS: Settings = {
  household: null,
  runId: 'normal',
  at: null,
  lang: 'en',
  largeText: false,
  apiUrlOverride: null,
  onboarded: false,
};

const KEY = 'leo.settings.v1';

type AppState = Settings & {
  ready: boolean;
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
    return {
      ...settings,
      ready,
      apiUrl: settings.apiUrlOverride || defaultApiUrl(),
      update,
      t: (key) => translate(settings.lang, key),
      td: (key, fallback) => translateDynamic(settings.lang, key, fallback),
      fs: (size) => Math.round(size * scale),
    };
  }, [settings, ready, update]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useApp(): AppState {
  const v = useContext(Ctx);
  if (!v) throw new Error('useApp() outside <AppProvider>');
  return v;
}
