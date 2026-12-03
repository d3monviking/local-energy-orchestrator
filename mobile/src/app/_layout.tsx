import { JetBrainsMono_600SemiBold, JetBrainsMono_700Bold } from '@expo-google-fonts/jetbrains-mono';
import {
  PlusJakartaSans_400Regular, PlusJakartaSans_500Medium, PlusJakartaSans_600SemiBold,
  PlusJakartaSans_700Bold, PlusJakartaSans_800ExtraBold, useFonts,
} from '@expo-google-fonts/plus-jakarta-sans';
import { Stack } from 'expo-router';
import * as SplashScreen from 'expo-splash-screen';
import { StatusBar } from 'expo-status-bar';
import { useEffect } from 'react';

import { ReplayFollower } from '@/replay-clock';
import { AppProvider, useApp } from '@/state';
import { colors, fonts } from '@/theme';

export { ErrorBoundary } from 'expo-router';

export const unstable_settings = { anchor: '(tabs)' };

SplashScreen.preventAutoHideAsync().catch(() => {});

function RootStack() {
  const { t, lang, fs } = useApp();
  return (
    <Stack
      screenOptions={{
        headerStyle: { backgroundColor: colors.bg },
        headerShadowVisible: false,
        headerTintColor: colors.text,
        headerTitleStyle: { fontFamily: lang === 'kn' ? undefined : fonts[700], fontSize: fs(17) },
        contentStyle: { backgroundColor: colors.bg },
      }}>
      <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
      <Stack.Screen name="onboarding" options={{ headerShown: false }} />
      <Stack.Screen name="picker" options={{ headerShown: false }} />
      <Stack.Screen name="profile" options={{ title: t('tabProfile') }} />
      <Stack.Screen name="backup" options={{ title: t('backupTitle') }} />
      <Stack.Screen name="help" options={{ title: t('helpTitle') }} />
      <Stack.Screen name="settings" options={{ title: t('replaySettings') }} />
      <Stack.Screen name="alerts" options={{ title: t('alertsTitle') }} />
      <Stack.Screen name="consents" options={{ title: t('consentTitle') }} />
      <Stack.Screen name="enrol" options={{ title: t('joinProgramme') }} />
      <Stack.Screen name="offer/[id]" options={{ title: t('offerTitle') }} />
      <Stack.Screen name="earning/[id]" options={{ title: t('entryTitle') }} />
    </Stack>
  );
}

export default function RootLayout() {
  const [loaded, error] = useFonts({
    PlusJakartaSans_400Regular, PlusJakartaSans_500Medium, PlusJakartaSans_600SemiBold,
    PlusJakartaSans_700Bold, PlusJakartaSans_800ExtraBold, JetBrainsMono_600SemiBold, JetBrainsMono_700Bold,
  });
  // A font that fails to load falls back to the system font; don't block.
  const ready = loaded || !!error;
  useEffect(() => {
    if (ready) SplashScreen.hideAsync().catch(() => {});
  }, [ready]);
  if (!ready) return null;

  return (
    <AppProvider>
      <ReplayFollower />
      <StatusBar style="dark" />
      <RootStack />
    </AppProvider>
  );
}
