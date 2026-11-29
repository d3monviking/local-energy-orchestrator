import { Redirect, Tabs } from 'expo-router';
import { SymbolView, type AndroidSymbol, type SFSymbol } from 'expo-symbols';
import type { ColorValue } from 'react-native';

import { useApp } from '@/state';
import { colors } from '@/theme';

function icon(android: AndroidSymbol, ios: SFSymbol) {
  function TabIcon({ color }: { color: ColorValue }) {
    return <SymbolView name={{ android, ios, web: android }} tintColor={color} size={26} />;
  }
  return TabIcon;
}

export default function TabLayout() {
  const { ready, household, t, fs } = useApp();
  if (!ready) return null;
  if (!household) return <Redirect href="/picker" />;
  return (
    <Tabs
      screenOptions={{
        tabBarActiveTintColor: colors.brand,
        tabBarInactiveTintColor: colors.muted,
        tabBarLabelStyle: { fontSize: fs(12), fontWeight: '600' },
        headerStyle: { backgroundColor: colors.card },
        headerTitleStyle: { fontSize: fs(18) },
        sceneStyle: { backgroundColor: colors.bg },
      }}>
      <Tabs.Screen name="index" options={{ title: t('tabHome'), tabBarIcon: icon('home', 'house') }} />
      <Tabs.Screen name="alerts" options={{ title: t('tabAlerts'), tabBarIcon: icon('notifications', 'bell') }} />
      <Tabs.Screen name="offers" options={{ title: t('tabOffers'), tabBarIcon: icon('bolt', 'bolt') }} />
      <Tabs.Screen name="earnings" options={{ title: t('tabEarnings'), tabBarIcon: icon('payments', 'indianrupeesign') }} />
      <Tabs.Screen name="more" options={{ title: t('tabMore'), tabBarIcon: icon('menu', 'line.3.horizontal') }} />
    </Tabs>
  );
}
