// Where the LEO cloud API is.
//
// 1. EXPO_PUBLIC_API_URL, if set (inlined at bundle time; use it for a
//    deployed API).
// 2. Otherwise the laptop running the dev server: in Expo Go the phone
//    loaded this bundle from it, so the API (port 8030) is on the same host.
// The Settings screen can override both.
import Constants from 'expo-constants';

export const API_PORT = 8030;

// The shared replay clock runs only on the local stack. A deployed build sets
// EXPO_PUBLIC_SHARED_REPLAY=0: the app then never follows it and hides the toggle.
export const SHARED_REPLAY = process.env.EXPO_PUBLIC_SHARED_REPLAY !== '0';

export function defaultApiUrl(): string {
  const fromEnv = process.env.EXPO_PUBLIC_API_URL;
  if (fromEnv) return fromEnv.replace(/\/+$/, '');
  const hostUri = Constants.expoConfig?.hostUri ?? '';
  const host = hostUri.replace(/^[a-z]+:\/\//, '').split('/')[0].split(':')[0];
  return `http://${host || 'localhost'}:${API_PORT}`;
}
