import { Redirect, Tabs } from 'expo-router';
import { ChartColumn, Gift, House, Users, Wallet, type LucideIcon } from '@/icons';
import type { ColorValue } from 'react-native';
import { View } from 'react-native';

import { useApp } from '@/state';
import { colors, fonts, radius } from '@/theme';

/** Tab icon with the design's pill behind the active one. */
function icon(Icon: LucideIcon) {
  function TabIcon({ color, focused }: { color: ColorValue; focused: boolean }) {
    return (
      <View style={{ width: 48, height: 28, borderRadius: radius.full, alignItems: 'center', justifyContent: 'center',
                     backgroundColor: focused ? colors.secondary : 'transparent' }}>
        <Icon size={20} color={color as string} strokeWidth={focused ? 2.4 : 1.8} />
      </View>
    );
  }
  return TabIcon;
}

export default function TabLayout() {
  const { ready, household, onboarded, t, fs, lang } = useApp();
  if (!ready) return null;
  if (!onboarded) return <Redirect href="/onboarding" />;
  if (!household) return <Redirect href="/picker" />;
  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: colors.primary,
        tabBarInactiveTintColor: colors.sub,
        tabBarLabelStyle: { fontSize: fs(11), fontFamily: lang === 'kn' ? undefined : fonts[600] },
        tabBarStyle: { backgroundColor: colors.card, borderTopColor: colors.border },
        sceneStyle: { backgroundColor: colors.bg },
      }}>
      <Tabs.Screen name="index" options={{ title: t('tabHome'), tabBarIcon: icon(House) }} />
      <Tabs.Screen name="offers" options={{ title: t('tabOffers'), tabBarIcon: icon(Gift) }} />
      <Tabs.Screen name="usage" options={{ title: t('tabUsage'), tabBarIcon: icon(ChartColumn) }} />
      <Tabs.Screen name="wallet" options={{ title: t('tabWallet'), tabBarIcon: icon(Wallet) }} />
      <Tabs.Screen name="community" options={{ title: t('tabCommunity'), tabBarIcon: icon(Users) }} />
    </Tabs>
  );
}
